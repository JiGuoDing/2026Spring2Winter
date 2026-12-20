"""Exercise the CLI only in disposable projects. Run with python -B."""
import hashlib
import json
from pathlib import Path
import shutil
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


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class JournalTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.root = self.tmp / "子项目"
        self.root.mkdir()
        self.source = self.root / "依据 (1).md"
        self.source.write_text("test", encoding="utf8")
        self.index = self.root / "handoffs/README.md"
        self.legacy = self.root / "SESSION_HANDOFF.md"
        self.legacy.write_text("legacy", encoding="utf8")

    def command(self, op, data=None, extra_args=()):
        cmd = [sys.executable, "-B", str(CLI), op, "--root", str(self.root), *extra_args]
        if data is not None:
            path = self.tmp / ("draft" + str(len(list(self.tmp.glob("draft*")))))
            path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
            cmd.extend(["--input", str(path)])
        return cmd

    def call(self, op, data=None, success=True, extra_args=()):
        r = subprocess.run(self.command(op, data, extra_args), capture_output=True, text=True,
                           encoding="utf8", errors="replace", timeout=40)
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
        self.assertEqual(self.legacy.read_text(encoding="utf8"), "legacy")
        for path, info in snapshot.items():
            self.assertEqual((path.read_bytes(), path.stat().st_mtime_ns), info)

    def test_split_and_correct(self):
        self.call("add", [item(), item("db", task="数据库"), item("gpu", task="推理")])
        prev = {p: p.read_bytes() for p in self.files()}
        self.call("add", item("revised", kind="revision", parents=["decision"], title="修订结论"))
        self.assertEqual(len(self.files()), 4)
        self.call("check")
        for p in prev:
            self.assertEqual(prev[p], p.read_bytes())

    def test_conflicting_id_and_batch(self):
        self.call("add", [item(), item()], False)
        self.assertFalse(self.files())
        self.call("add", item())
        self.call("add", item(state="内容变化"), False)
        self.call("check")

    def test_bad_graph(self):
        for data in [[item(parents=["missing"])],
                     [item(parents=["b"]), item("b", parents=["decision"])],
                     [item(), item("b", task="其他", parents=["decision"])]]:
            self.call("add", data, False)
            self.assertFalse(self.files())

    def test_parallel(self):
        self.call("add", item())
        jobs = [item("a", parents=["decision"]), item("b", parents=["decision"]),
                item("other", task="推理"), item("other", task="推理")]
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
        self.call("add", item())
        old = self.index.read_bytes()
        self.index.unlink()
        self.call("check", success=False)
        self.call("rebuild")
        self.assertEqual(old, self.index.read_bytes())
        self.index.write_bytes(old + b"manual")
        self.call("add", item("other"), False)
        self.call("rebuild")
        self.assertEqual(next(self.index.parent.glob("*.bak")).read_bytes(), old + b"manual")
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
            self.call("add", data, False)
        self.assertFalse(self.files())

    def test_bad_local_link(self):
        self.call("add", item())
        p = self.files()[0]
        p.write_bytes(p.read_bytes() + b"[lost](missing.md)\n")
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
        self.source.write_text("restored", encoding="utf8")
        self.call("check")

    # --- New v2 feature tests ---

    def test_open_items_inheritance_and_index(self):
        oi = [
            {"id": "OPEN-1", "summary": "待盘点存量系统", "status": "open", "blocking": True, "owner": "架构组"},
            {"id": "OPEN-2", "summary": "待选型密钥服务", "status": "deferred", "blocking": False, "trigger": "二期启动"},
        ]
        # Same-record conflict between open_items and resolved_items is rejected
        self.call("add", item("bad", open_items=oi[:1],
                              resolved_items=[{"id": "OPEN-1", "resolution": "done", "evidence": "依据 (1).md"}]),
                  False)
        self.call("add", item("r1", open_items=oi))
        idx_text = self.index.read_text("utf8")
        self.assertIn("未决事项汇总", idx_text)
        self.assertIn("2（阻塞 1）", idx_text)
        self.call("check")

        # Silent drop must fail without --allow-drop
        self.call("add", item("r2-bad", parents=["r1"]), False)
        # Carry OPEN-1, resolve OPEN-2 -> succeeds
        self.call("add", item(
            "r2", parents=["r1"],
            open_items=[oi[0]],
            resolved_items=[{"id": "OPEN-2", "resolution": "已确定 KMS 方案", "evidence": "依据 (1).md"}],
        ))
        idx_text2 = self.index.read_text("utf8")
        self.assertIn("1（阻塞 1）", idx_text2)
        self.assertNotIn("OPEN-2", idx_text2.split("## 未决事项汇总")[1])
        # Dropping with --allow-drop warns and succeeds; index drops open section when empty
        r_drop = self.call("add", item("r3", parents=["r2"]), extra_args=["--allow-drop"])
        self.assertIn("OPEN-1", r_drop.stderr)
        idx_text3 = self.index.read_text("utf8")
        self.assertNotIn("未决事项汇总", idx_text3)
        self.call("check")

    def test_artifacts_fill_hashes_and_evidence_check(self):
        doc = self.root / "主方案.md"
        doc.write_text("v1", encoding="utf8")
        snap = self.root / "快照.md"
        snap.write_text("snap-v1", encoding="utf8")
        arts = [
            {"path": "主方案.md", "role": "deliverable", "mutability": "mutable"},
            {"path": "快照.md", "role": "snapshot", "mutability": "immutable"},
        ]
        self.call("add", item("r1", artifacts=arts, roles={"author": "codex", "reviewer": "claude"}),
                  extra_args=["--fill-hashes"])
        self.call("check", extra_args=["--evidence"])
        rec_text = self.files()[0].read_text("utf8")
        self.assertIn("## 产出与快照", rec_text)
        self.assertIn("角色　author: codex · reviewer: claude", rec_text)

        # Mutate tip mutable deliverable -> --evidence MUST fail
        doc.write_text("v2", encoding="utf8")
        self.call("check", success=False, extra_args=["--evidence"])

        # Add r2 as new tip capturing v2 -> r1 mutable is now historical, so --evidence MUST pass!
        self.call("add", item("r2", parents=["r1"], artifacts=[arts[0]]), extra_args=["--fill-hashes"])
        self.call("check", extra_args=["--evidence"])

        # Mutate immutable snapshot -> --evidence MUST fail forever
        snap.write_text("corrupted", encoding="utf8")
        self.call("check", success=False, extra_args=["--evidence"])

    def test_migrations_json_archive_flow(self):
        bak = self.root / "备份-旧.md"
        bak.write_text("immutable backup", encoding="utf8")
        sha = sha256_of(bak)
        self.call("add", item("r1", sources=["备份-旧.md"],
                              artifacts=[{"path": "备份-旧.md", "role": "snapshot", "mutability": "immutable"}]),
                  extra_args=["--fill-hashes"])
        # Archive file to archive/ subdir
        arch_dir = self.root / "archive"
        arch_dir.mkdir()
        moved = arch_dir / "备份-旧.md"
        shutil.move(str(bak), str(moved))
        # Without migrations.json check fails
        self.call("check", success=False)
        # With migrations.json both check and check --evidence pass
        mig = self.root / "handoffs/migrations.json"
        mig.write_text(json.dumps([
            {"from": "备份-旧.md", "to": "archive/备份-旧.md", "sha256": sha,
             "moved_at": "2026-12-20", "by_record": "r1"}
        ], ensure_ascii=False), encoding="utf8")
        self.call("check")
        self.call("check", extra_args=["--evidence"])
        # Corrupting moved file fails --evidence
        moved.write_text("tampered", encoding="utf8")
        self.call("check", success=False, extra_args=["--evidence"])

    def test_rebuild_with_self_readme_source(self):
        self.call("add", item("r1"))
        self.call("add", item("r2", parents=["r1"], sources=["handoffs/README.md"]))
        self.index.unlink()
        res = self.call("rebuild")
        self.assertNotIn("缺少依据 handoffs/README.md", res.stderr)
        self.call("check")

    def test_portable_check_with_git(self):
        if shutil.which("git") is None:
            self.skipTest("git not installed")
        subprocess.run(["git", "init", "-b", "main"], cwd=self.root, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=self.root, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Tester"], cwd=self.root, check=True, capture_output=True)
        (self.root / ".gitignore").write_text(".tmp/\n", encoding="utf8")
        tmp_ref = self.root / ".tmp"
        tmp_ref.mkdir()
        (tmp_ref / "layout.json").write_text("{}", encoding="utf8")
        self.call("add", item("r1", state=r"详见 C:\Users\demo\scratch\x.txt"))
        # Untracked file must fail --portable
        r_fail = self.call("check", success=False, extra_args=["--portable"])
        self.assertIn("未入 Git 索引", r_fail.stderr)
        self.assertIn("本机绝对路径", r_fail.stderr)
        # Commit all tracked items -> --portable passes (still warns on machine path)
        subprocess.run(["git", "add", "."], cwd=self.root, check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=self.root, check=True, capture_output=True)
        r_ok = self.call("check", extra_args=["--portable"])
        self.assertIn("portable 警告", r_ok.stderr)
        # Dirty tracked source -> fails --portable
        self.source.write_text("dirty edit", encoding="utf8")
        r_dirty = self.call("check", success=False, extra_args=["--portable"])
        self.assertIn("未提交修改", r_dirty.stderr)


if __name__ == "__main__":
    unittest.main()
