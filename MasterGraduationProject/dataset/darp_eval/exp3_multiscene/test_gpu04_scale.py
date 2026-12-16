"""Transport and backend isolation checks, without SSH, data or inference."""
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import gpu04_client as client
import run_exp3_multiscene as runner


class TestScale(unittest.TestCase):
    def test_joined_service_records(self):
        raw = [b"ready", b'{"id":1}{"id":2}   {"id":3}', b"", b'{"id":4}']
        self.assertEqual([r["id"] for r in client.service_records(raw)], [1, 2, 3, 4])

    def test_timings(self):
        for mode, label in [(True, "gpu04"), ("scale", "gpu04-scale")]:
            record = dict(local_sql_ms=3, target_local_rag_ms=500, wall_ms=600)
            runner._remote_timings(record, mode)
            self.assertEqual(record, dict(remote_sql_ms=3, target_remote_rag_ms=500,
                                          wall_ms=600, tool_backend=label))

    def invoke(self, folder, *options):
        args = ["runner", "--mode", "controlled", "--out", folder, *options]
        with patch.object(sys, "argv", args), patch.object(sys, "stderr", io.StringIO()), \
                patch.object(runner, "run_controlled") as controlled:
            runner.main()
            return controlled.call_args.kwargs["gpu04"]

    def test_backend_selection(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertFalse(self.invoke(folder))
            self.assertIs(self.invoke(folder, "--gpu04"), True)
            self.assertEqual(self.invoke(folder, "--gpu04-scale"), "scale")
            for flag in ["--gpu04", "--no-onnx"]:
                with self.assertRaises(SystemExit) as err:
                    self.invoke(folder, "--gpu04-scale", flag)
                self.assertEqual(err.exception.code, 2)

    def test_do_not_reuse_other_backend_logs(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "gpu04_calls.jsonl").touch()
            for flags in [[], ["--gpu04-scale", "--resume"], ["--gpu04"]]:
                with self.assertRaises(SystemExit) as err:
                    self.invoke(folder, *flags)
                self.assertEqual(err.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
