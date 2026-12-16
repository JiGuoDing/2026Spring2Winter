"""Exercise the CLI only in disposable projects. Run with python -B."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).with_name("handoff_index.py")


def item(key="decision", **changes):
    return dict(dict(id=key, task="检索方案", title="检索·验证", summary="单请求通过",
                     status="完成", kind="live", event="2026-12-16T16:00:00+08:00",
                     parents=[], sources=["依据 (1).md"], delta="完成联调", state="保留旧版本",
                     next="复核证据，确认验收范围"), **changes)


class JournalTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.root = self.tmp / "子项目"
        self.root.mkdir()
        self.source = self.root / "依据 (1).md"
        self.source.write_text("test")
        self.index = self.root / "handoffs/README.md"
        self.legacy = self.root / "SESSION_HANDOFF.md"
        self.legacy.write_text("legacy")

    def command(self, op, data=None):
        cmd = [sys.executable, "-B", str(CLI), op, "--root", str(self.root)]
        if data is not None:
            path = self.tmp / ("draft" + str(len(list(self.tmp.glob("draft*")))))
            path.write_text(json.dumps(data), encoding="utf8")
            cmd.extend(["--input", str(path)])
        return cmd

    def call(self, op, data=None, success=True):
        r = subprocess.run(self.command(op, data), capture_output=True, timeout=40)
        self.assertEqual(r.returncode == 0, success, r.stderr)
        return r

    def files(self):
        return list(self.index.parent.glob("records/**/*.md"))

    def test_preview_and_repeat(self):
        self.call("preview", item())
        self.assertFalse(self.index.parent.exists())
        self.call("add", item())
        snapshot = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in [*self.files(), self.index]}
        self.call("add", item())
        self.call("check")
        self.assertEqual(len(self.files()), 1)
        self.assertEqual(self.legacy.read_text(), "legacy")
        for path, info in snapshot.items():
            self.assertEqual((path.read_bytes(), path.stat().st_mtime_ns), info)

    def test_split_and_correct(self):
        self.call("add", [item(), item("db", task="数据库"), item("gpu", task="推理")])
        prev = {p:p.read_bytes() for p in self.files()}
        self.call("add", item("revised", kind="revision", parents=["decision"], title="修订结论"))
        self.assertEqual(len(self.files()), 4)
        self.call("check")
        for p in prev:
            self.assertEqual(prev[p], p.read_bytes())

    def test_conflicting_id_and_batch(self):
        self.call("add", [item(),item()], False)
        self.assertFalse(self.files())
        self.call("add", item())
        self.call("add", item(state="内容变化"), False)
        self.call("check")

    def test_bad_graph(self):
        for data in [[item(parents=["missing"])],
                     [item(parents=["b"]),item("b",parents=["decision"])],
                     [item(),item("b",task="其他",parents=["decision"])]]:
            self.call("add", data, False)
            self.assertFalse(self.files())

    def test_parallel(self):
        self.call("add", item())
        jobs = [item("a", parents=["decision"]), item("b",parents=["decision"]),
                item("other",task="推理"),item("other",task="推理")]
        ps = [subprocess.Popen(self.command("add", d), stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE) for d in jobs]
        for p in ps:
            _, err = p.communicate(timeout=40)
            self.assertEqual(p.returncode, 0, err)
        self.call("check")
        self.assertEqual(len(self.files()), 4)
        self.assertEqual(self.index.read_text("utf8").count("分叉待核对"), 2)

    def test_late_backfill(self):
        self.call("add", item())
        self.call("add", item("early", kind="backfill", event="2026-01-01",
                              historical=True, title="早期方案"))
        self.call("add", item("unknown", kind="backfill", event="unknown", historical=True))
        overview = self.index.read_text("utf8").split("## 时间线")[0]
        self.assertNotIn("早期方案", overview)
        self.assertNotIn("分叉", overview.split("|---")[-1])
        self.call("check")

    def test_mixed_precision_and_old_index(self):
        self.call("add", item())
        stale = self.index.read_bytes()
        self.call("add", item("after", title="分支复查", parents=["decision"], event="2026-12-16"))
        timeline = self.index.read_text("utf8").split("## 时间线")[1].split("## 按任务")[0]
        self.assertLess(timeline.index("分支复查"), timeline.index("检索·验证"))
        self.index.write_bytes(stale)
        self.call("check", success=False)
        self.call("rebuild")
        self.call("check")

    def test_rebuild(self):
        self.call("add",item())
        old = self.index.read_bytes()
        self.index.unlink()
        self.call("check", success=False)
        self.call("rebuild")
        self.assertEqual(old, self.index.read_bytes())
        self.index.write_bytes(old + b"manual")
        self.call("add", item("other"), False)
        self.call("rebuild")
        self.assertEqual(next(self.index.parent.glob("*.bak")).read_bytes(), old+b"manual")
        self.assertEqual(old, self.index.read_bytes())
        self.call("rebuild")
        self.call("check")

    def test_do_not_take_over_manual_index(self):
        self.index.parent.mkdir()
        self.index.write_bytes(b"manual")
        self.call("add", item(), False)
        self.call("rebuild", success=False)
        self.assertEqual(self.index.read_bytes(), b"manual")
        self.assertFalse(self.files())

    def test_invalid_input(self):
        for data in [item(id="../x"), item(task="a/b"), item(state=""),
                     item(event="2026-12-01T00:00"), item(sources=["../x"]),
                     item(sources=["not-found"]), item(kind="revision")]:
            self.call("add",data,False)
        self.assertFalse(self.files())

    def test_bad_local_link(self):
        self.call("add", item())
        p = self.files()[0]
        p.write_bytes(p.read_bytes()+b"[lost](missing.md)\n")
        self.call("check", success=False)

    def test_moved_evidence(self):
        self.call("add", item())
        self.source.unlink()
        self.call("check", success=False)
        unrelated = item("gpu", task="推理", sources=["SESSION_HANDOFF.md"])
        self.assertTrue(self.call("preview", unrelated).stderr)
        self.assertTrue(self.call("add", unrelated).stderr)
        self.assertEqual(len(self.files()), 2)
        self.call("check", success=False)
        self.source.write_text("restored")
        self.call("check")


if __name__ == "__main__":
    unittest.main()
