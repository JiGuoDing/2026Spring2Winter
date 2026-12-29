"""Run python -B -m unittest test_deliver_seasonal. No real files or hosts are changed."""
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import deliver_seasonal as delivery
from unified.distribute import BASE


class MemoryPath(type(Path())):
    """Use the platform's path rules but keep all test bytes in memory."""
    files = {}

    def is_file(self):
        return self in self.files

    def is_dir(self):
        return any(self in path.parents for path in self.files)

    def exists(self):
        return self.is_file() or self.is_dir()

    def resolve(self):
        return self

    def read_bytes(self):
        return self.files[self]

    def stat(self):
        return SimpleNamespace(st_size=len(self.read_bytes()))

    def rglob(self, pattern):
        assert pattern == "*"
        return (p for p in self.files if self in p.parents)


def receipt(host, encoded, check):
    key = sha256(encoded.encode()).hexdigest()
    group = json.loads(encoded)["files"][host]
    return dict(host=host, path=BASE + "/" + key, index_sha256=key,
                files=len(group), bytes=sum(size for size, _ in group.values()))


class SeasonalRelease(unittest.TestCase):
    def put(self, path, obj):
        self.files[path] = delivery.canon(obj).encode()

    def save_once(self, path, obj):
        self.assertEqual(path, delivery.TARGET)
        self.assertNotIn(path, self.files)
        self.put(path, obj)

    def pin(self, path):
        return [path.stat().st_size, delivery.digest(path)]

    def setUp(self):
        self.files = {}
        self.enterContext(patch.object(MemoryPath, "files", self.files))
        self.output = self.enterContext(redirect_stdout(StringIO()))
        self.send = self.enterContext(patch.object(delivery, "send", side_effect=receipt))
        self.save = self.enterContext(patch.object(delivery, "save", side_effect=self.save_once))
        root = MemoryPath(delivery.HISTORY)
        results = root / "results"
        self.web, self.edits = results / "seasonal_web", results / "seasonal_edits"
        self.weekdays = results / "seasonal_weekdays"
        audits = {h: tuple(MemoryPath(p) for p in paths) for h, paths in delivery.AUDITS.items()}
        link = results / "relations_distribution.json"
        self.enterContext(patch.multiple(delivery.previous, HISTORY=root, UPSTREAM=link,
                                         _upstream=lambda: ()))
        self.enterContext(patch.multiple(delivery, HISTORY=root, SOURCE=root / "seasonal",
                                         UPSTREAM=results / "longscan_distribution.json",
                                         CATALOG=results / "seasonal_catalog.json",
                                         TARGET=results / "seasonal_distribution.json",
                                         AUDITS=audits))
        for name in ("deliver_seasonal.py", "test_deliver_seasonal.py", "seasonal/README.md",
                     "seasonal/web.py", "seasonal/sql/detail.sql", "seasonal/notes.md",
                     "seasonal/__pycache__/test.py", "private/input.bin"):
            self.files[root / name] = name.encode()
        self.files[link] = b"previous relation receipt"
        self.old = results / "longscan_catalog.json"
        self.files[self.old] = b"sealed catalog"
        group = {p.relative_to(root).as_posix(): self.pin(p) for p in (link, self.old)}
        parent = dict(version=9, files={h: group for h in delivery.HOSTS})
        self.put(delivery.UPSTREAM, dict(index=parent, receipts=[
            receipt(h, delivery.canon(parent), True) for h in delivery.HOSTS]))
        self.catalog = dict(count=50101, paths={f"path{i}": {} for i in range(24)},
                            inputs={"results/longscan_catalog.json": delivery.digest(self.old)})
        self.put(delivery.CATALOG, self.catalog)
        for folder in (self.web, self.weekdays, self.edits):
            part = folder / "nested/observations.bin"
            self.files[part] = folder.name.encode()
            self.put(folder / "manifest.json", dict(
                inputs={"private/input.bin": delivery.digest(root / "private/input.bin")},
                files={"nested/observations.bin": delivery.digest(part)}))

    def test_dry_run_exact_inventories(self):
        delivery.main(["--dry-run"])
        index = json.loads(self.output.getvalue())
        self.assertEqual(index["version"], 10)
        common = {"seasonal/README.md", "seasonal/web.py", "seasonal/sql/detail.sql",
                  "deliver_seasonal.py", "test_deliver_seasonal.py",
                  "results/longscan_distribution.json", "results/seasonal_catalog.json"}
        expected_folders = {"gpu04": (self.web, self.weekdays), "gpu05": (self.edits,)}
        for host, folders in expected_folders.items():
            expected = common | {f"results/{folder.name}/{name}" for folder in folders for name in
                                 ("manifest.json", "nested/observations.bin")}
            self.assertEqual(index["files"][host], {n: self.pin(delivery.HISTORY / n) for n in expected})
        self.send.assert_not_called()
        self.save.assert_not_called()

    def test_old_catalog_and_missing_weekday_manifest_are_rejected(self):
        old = self.catalog["paths"].copy()
        old.popitem()
        self.put(delivery.CATALOG, self.catalog | {"paths": old})
        with self.assertRaisesRegex(ValueError, "24 named paths"):
            delivery.publish(True)
        self.put(delivery.CATALOG, self.catalog)
        self.files.pop(self.weekdays / "manifest.json")
        with self.assertRaises(FileNotFoundError):
            delivery.publish(True)
        self.send.assert_not_called()
        self.save.assert_not_called()

    def test_bad_catalog_or_parent(self):
        for changes in (dict(count=50100), dict(paths={"one": {}}), dict(inputs={"../file": "x"})):
            self.put(delivery.CATALOG, self.catalog | changes)
            with self.assertRaises(ValueError):
                delivery.publish(True)
        self.put(delivery.CATALOG, self.catalog)
        parent = delivery._read(delivery.UPSTREAM)
        parent["receipts"][0]["bytes"] += 1
        self.put(delivery.UPSTREAM, parent)
        with self.assertRaises(ValueError):
            delivery.publish(True)
        self.send.assert_not_called()

    def test_rehashed_input_still_disagrees_with_parent(self):
        self.files[self.old] = b"changed"
        self.catalog["inputs"]["results/longscan_catalog.json"] = delivery.digest(self.old)
        self.put(delivery.CATALOG, self.catalog)
        with self.assertRaisesRegex(ValueError, "previous receipt"):
            delivery.publish(True)
        self.send.assert_not_called()

    def test_missing_extra_and_modified_files_block_dispatch(self):
        for folder in (self.web, self.weekdays, self.edits):
            path = folder / "nested/observations.bin"
            original = self.files.pop(path)
            with self.assertRaises(FileNotFoundError):
                delivery.publish(True)
            self.files[path] = b"new"
            with self.assertRaises(ValueError):
                delivery.publish(True)
            self.files[path] = original
            self.files[folder / "unlisted.log"] = b"unlisted evidence"
            with self.assertRaises(ValueError):
                delivery.publish(True)
            self.files.pop(folder / "unlisted.log")
        self.files[delivery.HISTORY / "private/input.bin"] = b"changed"
        with self.assertRaises(ValueError):
            delivery.publish(True)
        self.send.assert_not_called()

    def test_first_publish_then_verify_only(self):
        with self.assertRaises(FileNotFoundError):
            delivery.main([])
        self.send.assert_not_called()
        delivery.main(["--publish"])
        original = self.files[delivery.TARGET]
        delivery.main([])
        delivery.main(["--publish"])
        self.assertEqual([call.args[2] for call in self.send.call_args_list], [False, False] + [True] * 6)
        self.assertEqual(self.files[delivery.TARGET], original)
        self.save.assert_called_once()
        self.files[delivery.SOURCE / "README.md"] = b"changed"
        with self.assertRaises(ValueError):
            delivery.publish(True)
        self.assertEqual(self.send.call_count, 8)

    def test_bad_readback_cannot_sign(self):
        def wrong(host, encoded, check):
            result = receipt(host, encoded, check)
            if check and host == "gpu05":
                result["files"] -= 1
            return result
        self.send.side_effect = wrong
        with self.assertRaises(ValueError):
            delivery.publish(True)
        self.save.assert_not_called()

    def test_changed_source_during_transfer_cannot_sign(self):
        def change(host, encoded, check):
            self.files[delivery.SOURCE / "web.py"] = b"changed"
            return receipt(host, encoded, check)
        self.send.side_effect = change
        with self.assertRaisesRegex(ValueError, "changed during transfer"):
            delivery.publish(True)
        self.save.assert_not_called()


if __name__ == "__main__":
    unittest.main()
