"""Small offline tests. All sidecars, receipts and compressed inputs live in a sandbox."""
import json
import os
import gzip
import io
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from base import db
from revision_ledger import RevisionLedger, enabled


class LedgerTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.c = db(threads=1, limit="120MB")
        self.addCleanup(self.c.close)
        self.c.execute("create temp table xml(rev bigint); create temp table old_revs(rev bigint)")
        self.c.execute("insert into old_revs values (1),(1001)")
        self.entries = [dict(job=f"p{i:02}", file=f"{i}.7z", sha256=str(i), proof_sha256=f"p{i}",
                             _opening_sha256=f"h{i}", counts={"opening_rows": 1+(i==1)})
                        for i in range(1, 98)]
        self.add_batch(25)
        self.seed = self.ledger(25)
        self.assertFalse(self.seed.parts)
        self.save(self.seed)
        self.add_batch(49)

    def add_batch(self, end):
        self.c.execute("delete from xml")
        self.c.execute("insert into xml select i from range(?,?) q(i)", [end-23, end+1])

    def catalog(self, n):
        return {"routes":[{"file":r["file"]} for r in self.entries[:n]]}

    def report(self, n):
        return dict(archive_count=n, months=18, opening_sha256=str(n), counts=dict(opening_rows=n+1))

    def ledger(self, n):
        return RevisionLedger(self.home, self.entries[:n], self.catalog(n-24), self.report(n-24))

    def save(self, ledger):
        ledger.stage(self.c)
        self.assertIsNotNone(ledger.draft)
        ledger.commit(self.catalog(ledger.end), self.report(ledger.end))

    def test_chain_and_nonrepresentative_cross_batch_collision(self):
        step = self.ledger(49)
        self.assertEqual(len(step.parts), 1)
        step.check_new(self.c, 50)
        self.save(step)
        self.add_batch(73)
        following = self.ledger(73)
        self.assertEqual(len(following.parts), 2)
        following.check_new(self.c, 74)
        for duplicate in [1001, 44, 52]:
            self.c.execute("update xml set rev=? where rev=51", [duplicate])
            with self.assertRaisesRegex(AssertionError, "duplicate|already present"):
                following.check_new(self.c, 74)
            self.add_batch(73)
        self.c.execute("update xml set rev=null where rev=51")
        with self.assertRaisesRegex(AssertionError, "missing"):
            following.check_new(self.c, 74)
        self.assertFalse(following.current.exists())

    def test_changed_evidence_rejected(self):
        with patch.dict(self.entries[0], _opening_sha256="changed"):
            with self.assertRaisesRegex(AssertionError, "routing changed"):
                self.ledger(49)
        with self.assertRaisesRegex(AssertionError, "routing changed"):
            RevisionLedger(self.home, self.entries[:49], self.catalog(24), self.report(25))
        prev = dict(self.report(25), opening_sha256="different")
        with self.assertRaisesRegex(AssertionError, "routing changed"):
            RevisionLedger(self.home, self.entries[:49], self.catalog(25), prev)

    def test_missing_or_corrupt_sidecar_requires_full_scan(self):
        step = self.ledger(49)
        step.check_new(self.c, 50)
        self.save(step)
        with (self.seed.current / "all_opening_ids.parquet").open("ab") as f:
            f.write(b"corrupt fixture")
        self.assertFalse(self.ledger(73).parts)
        self.assertFalse(self.ledger(97).parts)
        marker = step.current / "ledger.json"
        old = marker.read_bytes()
        step = self.ledger(49)
        step.stage(self.c)
        self.assertIsNone(step.draft)
        self.assertEqual(old, marker.read_bytes())
        self.assertEqual(json.loads(old)["part_rows"], 24)

    def test_incomplete_stage_never_reused(self):
        step = self.ledger(49)
        step.check_new(self.c, 50)
        step.stage(self.c)
        self.assertFalse(self.ledger(73).parts)

    def test_switch(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(enabled(self.home))
            (self.home/"enable_revision_ledger_v1").write_bytes(b"v1\r\n")
            self.assertTrue(enabled(self.home))
            os.environ["WM_REVISION_LEDGER"] = "0"
            self.assertFalse(enabled(self.home))
            os.environ["WM_REVISION_LEDGER"] = "1"
            self.assertTrue(enabled(self.home))


class CheckpointIntegration(unittest.TestCase):
    def test_bad_tsv_fails_even_before_ledger_lookup(self):
        import body_checkpoint as b
        with TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p/"logs").mkdir()
            entry = dict(job="p01", host="gpu04", file="a", counts={}, sha256="x",
                         shard_bytes=12, receipt="a.txt")
            ack = dict(host="gpu04", bytes=12, manifest="a.txt",
                       hashes={"phase2_20261225/shards/p01/opening.tsv.gz":"bad"})
            b.js(p/"p01.proof", entry)
            b.js(p/"p01.done", dict(summary={}, ack=ack))
            b.js(p/"logs/gpu04_source_p01.json", dict(hashes={"phase2_20261225/inputs/a":"x"}))
            (p/"p01.tsv.gz").write_bytes(b"corrupt")
            with patch.multiple(b, P=p, home=p), self.assertRaisesRegex(AssertionError, "changed opening"):
                b.verify(1)

    def test_seed_delta_equal_full_and_hidden_tie_rejected(self):
        import body_checkpoint as b
        with TemporaryDirectory() as tmp, patch.dict(os.environ, WM_REVISION_LEDGER="1"):
            p = Path(tmp)
            with patch.multiple(b, R=p, S=p, home=p):
                c = db(threads=1, limit="120MB")
                c.execute("""copy (select i page_id,i rev,timestamp '2025-01-01' ts,'candidate' flag
                         from range(1,637) t(i)) to ? (format parquet)""", [str(p/"prefix_018.parquet")])
                c.close()
                b.js(p/"prefix_018.json", dict(frame_sha256=b.sha(p/"prefix_018.parquet")))
                entries, routes = [], []
                def add(i, rev):
                    f = p / f"p{i:02}.tsv.gz"
                    line = f"{i}\t{rev}\t2025-01-01 00:00:00\t0\t8\tok\td\tno_directive\n"
                    if i == 1:
                        line += line.replace("1\t1\t", "1\t8000\t", 1)
                    f.write_bytes(gzip.compress(line.encode()))
                    return dict(job=f"p{i:02}", file=str(i), sha256=str(i), proof_sha256=str(i),
                                _opening_sha256=b.sha(f), counts=dict(opening_rows=1+(i==1)))
                for i in range(1,637):
                    entries.append(add(i,i))
                    routes.append(dict(file=str(i)))
                def merge(end, length, name):
                    log = io.StringIO()
                    with redirect_stdout(log):
                        b.merge_projection(end,18,name,entries[:length],dict(routes=routes[:length]),
                                           dict(opening_rows=length+1))
                    return log.getvalue()
                merge(588,588,"xml588_months18")
                self.assertNotIn("via ledger", merge(612,612,"xml612_months18"))
                entries[-1] = add(636,8000)
                with self.assertRaisesRegex(AssertionError, "already present"):
                    merge(636,636,"repeated")
                self.assertFalse((p/"repeated.parquet").exists())
                entries[-1] = add(636,636)
                self.assertIn("via ledger", merge(636,636,"fast"))
                with patch.dict(os.environ, WM_REVISION_LEDGER="0"):
                    self.assertNotIn("via ledger", merge(636,636,"slow"))
                c = db(threads=1, limit="120MB")
                def result(name):
                    return c.execute("from read_parquet(?) order by page_id", [str(p/f"{name}.parquet")]).fetchall()
                self.assertEqual(result("fast"),result("slow"))
                c.close()


if __name__ == "__main__":
    unittest.main()
