"""Offline tests. Both SSH calls run against a disposable local receiver."""
import ast
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import jan_repair_store as store


class BatchStore(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.base = Path(temp).resolve()
        self.root = self.base / "phase2_20261225"
        self.area = self.root / "jan_repair29"
        self.area.mkdir(parents=True)
        self.host, self.key = "gpu05", "j29_0001"
        self.target = self.area / self.key
        self.blobs = {"blocks.bin": b"\x00\xffpayload\n" * 512, "records.json": b"[]", "index.json": b"{}"}
        self.files = {name: self.base / name for name in self.blobs}
        for name, path in self.files.items():
            path.write_bytes(self.blobs[name])
        self.labels, self.calls = [], []
        self.fault = None
        self.audit = SimpleNamespace(record=self.record)
        self.ssh = self.enterContext(patch.object(store.subprocess, "run", side_effect=self.transport))

    def put(self):
        return store.store_batch(self.host, self.key, self.files)

    def record(self, label, files, origin, reason):
        self.labels.append(label)
        self.assertTrue(origin and reason)
        self.assertEqual(set(files), {self.target / name for name in self.files})
        data = b"".join(sha256(p.read_bytes()).hexdigest().encode() + b"  " +
                        p.relative_to(self.base).as_posix().encode() + b"\n" for p in sorted(files))
        path = self.root / f"UPLOAD_SHA256_20261229_{label}.txt"
        name = path.relative_to(self.base).as_posix()
        with path.open("xb") as out:
            out.write(data[:17] if self.fault == "short_manifest" else data)
        if self.fault == "short_manifest":
            raise ConnectionError("interrupted audit")
        with (self.base / "AUDIT_LOG.md").open("ab") as writer:
            writer.write(("回查清单为 " + name + "。\n").encode())
        if self.fault == "no_index":
            raise ConnectionError("interrupted index")
        with (self.base / "INDEX.md").open("ab") as writer:
            writer.write(("[" + label + "](" + name + ")\n").encode())
        return dict(manifest=name, bytes=sum(p.stat().st_size for p in files))

    def transport(self, args, *, input, stdout, timeout, check):
        self.assertEqual(args[0], "ssh")
        self.assertEqual(args[-2], self.host)
        self.assertIn("BatchMode=yes", args)
        self.assertIn("ConnectTimeout=10", args)
        self.assertIn("ControlPath=none", args)
        self.assertTrue(check and stdout == subprocess.PIPE and 0 < timeout <= 150)
        self.assertIn("cd /data1/jgd/workplace/agent_trace_dataset/phase2_20261225/control", args[-1])
        count = int(re.search(r"buffer.read\(([0-9]+)\)", args[-1])[1])
        source = BytesIO(input)
        script = source.read(count)
        self.assertTrue(script.endswith(b"\n_remote()\n"))
        ast.parse(script, feature_version=(3, 8))
        info = json.loads(source.readline())
        self.assertEqual(info["audit"], sha256(Path(store.__file__).with_name("node_audit.py").read_bytes()).hexdigest())
        self.calls.append(info["check"])
        if self.fault == "disconnect" and not info["check"]:
            raise subprocess.CalledProcessError(255, args)
        if self.fault == "bad_packet":
            source = BytesIO(source.read()[:-1] + b"!")
        if self.fault == "short_packet":
            source = BytesIO(source.read()[:-1])
        if self.fault == "trailing":
            source = BytesIO(source.read() + b"!")
        packet = store._packet(info, source)
        self.assertEqual(packet, {} if info["check"] else self.blobs)
        ack = store._process(self.root, info, packet, self.audit)
        if self.fault == "lost_reply" and not info["check"]:
            raise subprocess.CalledProcessError(255, args)
        if self.fault == "lost_timeout" and not info["check"]:
            raise subprocess.TimeoutExpired(args, timeout)
        if self.fault == "invalid_ack" and info["check"]:
            ack["hashes"]["index.json"] = "0" * 64
        if self.fault == "other_manifest" and info["check"]:
            ack["manifest"] = ack["manifest"].replace("20261229", "20261230")
        if self.fault == "extra_file" and not info["check"]:
            (self.target / "extra").write_bytes(b"unexpected")
        if self.fault == "local_change" and not info["check"]:
            with self.files["index.json"].open("ab") as out:
                out.write(b"modified")
        return SimpleNamespace(stdout=json.dumps(ack).encode())

    def snapshot(self):
        return {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in self.base.rglob("*") if p.is_file()}

    def test_receipt_and_retry_never_rewrite(self):
        ack = self.put()
        self.assertEqual(self.calls, [False, True])
        self.assertEqual(self.labels, ["jan_repair29_j29_0001"])
        path = "phase2_20261225/UPLOAD_SHA256_20261229_jan_repair29_j29_0001.txt"
        self.assertEqual(ack, dict(host=self.host, key=self.key, manifest=path,
                                  hashes={n: sha256(b).hexdigest() for n, b in self.blobs.items()},
                                  manifest_sha256=sha256((self.base / path).read_bytes()).hexdigest(),
                                  bytes=sum(map(len, self.blobs.values()))))
        self.assertEqual({x.name: x.read_bytes() for x in self.target.iterdir()}, self.blobs)
        self.assertEqual(list(self.area.iterdir()), [self.target])
        before = self.snapshot()
        self.assertEqual(self.put(), ack)
        self.assertEqual(self.labels, ["jan_repair29_j29_0001"])
        self.assertEqual(self.snapshot(), before)

    def test_second_host_and_key(self):
        self.host, self.key = "gpu04", "j29_9999"
        self.target = self.area / self.key
        self.assertEqual(self.put()["key"], self.key)

    def test_bad_routes_and_sources_never_connect(self):
        for host, key in [("gpu02", self.key), ("gpu04", "j29_001"), ("gpu05", "j29_0001/.."),
                          ("gpu04", "j29_０００１"), ("gpu05", "j29_0001\n")]:
            with self.assertRaises(ValueError):
                store.store_batch(host, key, self.files)
        for files in ({}, self.files | {"../extra": self.base}, self.files | {"index.json": self.base}):
            with self.assertRaises(ValueError):
                store.store_batch(self.host, self.key, files)
        with self.assertRaises(FileNotFoundError):
            store.store_batch(self.host, self.key, self.files | {"index.json": self.base / "absent"})
        with patch.object(store, "MAX_PACKET", 100):
            with self.assertRaises(ValueError):
                self.put()
        self.ssh.assert_not_called()

    def test_invalid_packet_leaves_no_staging_files(self):
        for self.fault in ("short_packet", "bad_packet", "trailing"):
            with self.assertRaises(ValueError):
                self.put()
            self.assertEqual(list(self.area.iterdir()), [])
            self.assertEqual(self.labels, [])

    def test_empty_existing_directory_is_not_replaced(self):
        self.target.mkdir()
        with self.assertRaises(ValueError):
            self.put()
        self.assertFalse(list(self.target.iterdir()))
        stage = self.area / ".staged"
        stage.mkdir()
        with self.assertRaises(FileExistsError):
            store._rename_new(stage, self.target)
        self.assertTrue(stage.is_dir() and self.target.is_dir())

    def test_wrong_same_length_content_never_changes_originals(self):
        self.put()
        self.blobs["index.json"] = b"[]"
        self.files["index.json"] = self.base / "different.json"
        self.files["index.json"].write_bytes(self.blobs["index.json"])
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "Stored file mismatch"):
            self.put()
        self.assertEqual(before, self.snapshot())

    def test_verified_prefix_resumes_after_interrupted_disk_write(self):
        def interrupted(stage, target):
            self.assertFalse(target.exists())
            raise ConnectionError("before atomic rename")
        with patch.object(store, "_rename_new", side_effect=interrupted):
            with self.assertRaises(ConnectionError):
                self.put()
        self.assertFalse(self.target.exists())
        self.assertFalse(self.labels)
        self.put()
        self.assertEqual(list(self.area.iterdir()), [self.target])

    def staged_prefix(self, prefix):
        spec = {name: store._pin(path) for name, path in self.files.items()}
        tag = sha256(store._manifest_bytes(self.key, spec)).hexdigest()
        stage = self.area / f".pending_{self.key}_{tag}"
        stage.mkdir()
        (stage / "blocks.bin").write_bytes(prefix)
        return stage

    def test_unfinished_prefix_is_extended(self):
        self.staged_prefix(self.blobs["blocks.bin"][:135])
        self.put()
        self.assertEqual((self.target / "blocks.bin").read_bytes(), self.blobs["blocks.bin"])

    def test_unfinished_conflicting_prefix_is_untouched(self):
        self.staged_prefix(b"wrong")
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "staged prefix"):
            self.put()
        self.assertEqual(before, self.snapshot())
        self.assertFalse(self.target.exists())

    def test_disconnect_before_transfer_does_not_issue_second_write(self):
        self.fault = "disconnect"
        with self.assertRaisesRegex(ValueError, "No published"):
            self.put()
        self.assertEqual(self.calls, [False, True])
        self.assertEqual(list(self.area.iterdir()), [])
        self.fault = None
        self.put()

    def test_lost_commit_reply_and_timeout_use_readback(self):
        for self.fault in ("lost_reply", "lost_timeout"):
            self.assertEqual(self.put()["host"], self.host)
        self.assertEqual(self.calls, [False, True, False, True])
        self.assertEqual(len(self.labels), 1)

    def test_interruption_before_record_can_resume(self):
        with patch.object(self.audit, "record", side_effect=ConnectionError("no record")):
            with self.assertRaises(ConnectionError):
                self.put()
        self.assertTrue(self.target.is_dir())
        self.put()
        self.assertEqual(len(self.labels), 1)

    def test_interrupted_manifest_and_index_are_never_replaced(self):
        for self.fault in ("short_manifest", "no_index"):
            with self.assertRaises(ConnectionError):
                self.put()
        old = {p: p.read_bytes() for p in self.root.glob("UPLOAD*")}
        self.fault = None
        receipt = self.put()
        self.assertTrue(receipt["manifest"].endswith("_r2.txt"))
        self.assertEqual(receipt, self.put())
        self.assertEqual(len(self.labels), 3)
        self.assertEqual(len(old), 2)
        self.assertEqual(old, {p: p.read_bytes() for p in old})

    def test_conflicting_manifest_never_triggers_duplicate_record(self):
        with patch.object(self.audit, "record", side_effect=ConnectionError("no record")):
            with self.assertRaises(ConnectionError):
                self.put()
        conflict = self.root / "UPLOAD_SHA256_20261229_jan_repair29_j29_0001.txt"
        conflict.write_bytes(b"wrong")
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "Conflicting audit manifest"):
            self.put()
        self.assertEqual(before, self.snapshot())

    def test_independent_read_rejects_changed_receipts_and_files(self):
        for self.fault in ("invalid_ack", "other_manifest", "extra_file"):
            with self.subTest(fault=self.fault), self.assertRaises(ValueError):
                self.put()

    def test_changed_local_source_rejects_receipt(self):
        self.fault = "local_change"
        with self.assertRaisesRegex(ValueError, "Local file changed"):
            self.put()


if __name__ == "__main__":
    unittest.main()
