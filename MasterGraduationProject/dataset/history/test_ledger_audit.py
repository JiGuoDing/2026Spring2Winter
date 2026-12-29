"""Offline checks on simulated 24-pack boundaries and a damaged ledger chain."""
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import base  # Supplies the local dependency path.
import duckdb
from revision_ledger import RevisionLedger


class SourceChecks(unittest.TestCase):
    def test_optimized_interpreter_stops_before_checkpoint(self):
        for flag in ("-O", "-OO"):
            with self.subTest(flag=flag):
                run = subprocess.run([sys.executable, "-B", flag, "-c", "import body_checkpoint"],
                                     cwd=Path(__file__).resolve().parent, capture_output=True, timeout=15)
                self.assertNotEqual(run.returncode, 0)
                self.assertIn(b"body_checkpoint requires assertions enabled", run.stderr)

    def test_receipt_proof_independent_of_opening_file(self):
        import body_checkpoint as b
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)
            (p/"logs").mkdir()
            tsv=p/"p01.tsv.gz"
            tsv.write_bytes(b"original")
            path="phase2_20261225/shards/p01/"
            names=["body.zst","index.sqlite","opening.tsv.gz","stats.json"]
            hashes={path+k:sha256(k.encode()).hexdigest() for k in reversed(names)}
            hashes[path+"opening.tsv.gz"]=b.sha(tsv)
            # The remote receipt is sorted, whereas the JSON map need not be.
            raw=b"".join((hashes[path+k]+"  "+path+k+"\n").encode() for k in names)
            counts=dict(total=1,future=0,ok=1)
            ack=dict(host="gpu04",bytes=8,manifest="test.txt",hashes=hashes)
            proof=dict(job="p01",host="gpu04",file="archive",receipt="test.txt",shard_bytes=8,
                       sha256="source",counts=counts,probe=dict(page=4),lo=1,hi=10,
                       proof_sha256=sha256(raw).hexdigest())
            b.js(p/"p01.proof",proof)
            b.js(p/"p01.done",dict(ack=ack,summary=counts))
            b.js(p/"logs/gpu04_source_p01.json",dict(hashes={"phase2_20261225/inputs/archive":"source"}))
            with patch.multiple(b,P=p,home=p):
                self.assertEqual(b.verify(1),proof)
                tsv.write_bytes(b"changed")
                with self.assertRaisesRegex(AssertionError,"changed opening rows"):
                    b.verify(1)
                hashes[path+"opening.tsv.gz"]=b.sha(tsv)
                b.js(p/"p01.done",dict(ack=ack,summary=counts))
                with self.assertRaisesRegex(AssertionError,"changed shard manifest"):
                    b.verify(1)
                tsv.write_bytes(b"original")
                hashes[path+"opening.tsv.gz"]=b.sha(tsv)
                hashes[path+"index.sqlite"]="0"*64
                b.js(p/"p01.done",dict(ack=ack,summary=counts))
                with self.assertRaisesRegex(AssertionError,"changed shard manifest"):
                    b.verify(1)


class LedgerBoundaries(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        self.c = duckdb.connect(":memory:", config={
            "threads": 1, "memory_limit": "240MB",
            "temp_directory": directory.name, "preserve_insertion_order": False})
        self.addCleanup(self.c.close)
        self.entries = [dict(job=f"p{i:02}", file=f"{i}.7z", sha256=f"input-{i}",
                             _opening_sha256=f"rows-{i}", proof_sha256=f"proof-{i}",
                             counts={"opening_rows": 1}) for i in range(1, 1046)]
        self.c.execute("create temp table old_revs as select i rev from range(1,973) r(i)")
        self.c.execute("create temp table xml as select i rev from range(973,997) r(i)")
        with redirect_stdout(StringIO()):
            self.seed = self.reader(996)
        self.seed.stage(self.c)
        self.seed.commit({}, self.snapshot(996))

    @staticmethod
    def snapshot(end):
        return dict(archive_count=end, months=18, counts={"opening_rows": end})

    def reader(self, end):
        return RevisionLedger(self.home, self.entries[:end], {}, self.snapshot(end-24))

    def test_wrong_number_of_inputs(self):
        for length in (1019,1021,1044):
            with self.assertRaisesRegex(AssertionError,"unexpected revision checkpoint"):
                RevisionLedger(self.home,self.entries[:length],{},self.snapshot(996))

    def test_two_buckets_and_nonadjacent_history(self):
        self.c.execute("delete from xml")
        self.c.execute("insert into xml select i from range(997,600998) r(i)")
        self.entries[1019]["counts"]["opening_rows"] += 600001-24
        current = self.reader(1020)
        current.check_new(self.c,600997)
        for revision in (1,996,1000,600996):
            with self.subTest(revision=revision):
                self.c.execute("update xml set rev=? where rev=600997", [revision])
                with self.assertRaisesRegex(AssertionError, "already present|duplicate"):
                    current.check_new(self.c,600997)
                self.c.execute("delete from xml")
                self.c.execute("insert into xml select i from range(997,600998) r(i)")

    def test_broken_parent_does_not_leave_usable_prefix(self):
        self.c.execute("update xml set rev=rev+24")
        second = self.reader(1020)
        second.check_new(self.c,1020)
        second.stage(self.c)
        second.commit({},self.snapshot(1020))
        self.c.execute("update xml set rev=rev+24")
        self.reader(1044).check_new(self.c,1044)
        manifest = self.seed.current / "ledger.json"
        saved = json.loads(manifest.read_bytes())
        saved["part_rows"] -= 1
        manifest.write_text(json.dumps(saved), encoding="utf8")
        with redirect_stdout(StringIO()):
            miss = self.reader(1044)
        self.assertEqual(miss.parts,[])
        self.assertIsNone(miss.parent)
        with self.assertRaisesRegex(AssertionError,"row count"):
            miss.check_new(self.c,1044)

    def test_total_is_independent_of_declared_delta(self):
        self.c.execute("update xml set rev=rev+24")
        current = self.reader(1020)
        for n in (1019,1021):
            with self.assertRaisesRegex(AssertionError,"row count"):
                current.check_new(self.c,n)
        self.c.execute("delete from xml where rev=1000")
        with self.assertRaisesRegex(AssertionError,"missing"):
            current.check_new(self.c,1020)


if __name__=="__main__":
    unittest.main()
