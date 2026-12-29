"""Run python -B -m unittest test_deliver_duties with memory-only files and transport."""
from contextlib import redirect_stdout
from io import StringIO
import json
import unittest
from unittest.mock import patch

import deliver_duties as delivery
import deliver_longscan
from test_deliver_seasonal import MemoryPath, receipt


class DutiesRelease(unittest.TestCase):
    def put(self, path, obj):
        self.files[path] = delivery.canon(obj).encode()

    def save_once(self, path, obj):
        self.assertEqual(path, delivery.TARGET)
        self.assertNotIn(path, self.files)
        self.put(path, obj)

    def pin(self, path):
        return [path.stat().st_size, delivery.digest(path)]

    def sign_parent(self, index):
        receipts = [receipt(h, delivery.canon(index), True) for h in delivery.HOSTS]
        self.put(delivery.UPSTREAM, dict(index=index, receipts=receipts))

    def catalog(self, n=1):
        goals = [f"new_{i}" for i in range(n)]
        paths = self.old | {g: {"steps": [g]} for g in goals}
        return dict(count=50101, new_goals=goals, paths=paths,
                    inputs={"results/followup_catalog.json": delivery.digest(delivery.previous.CATALOG),
                            "results/duties_observations.json": delivery.digest(delivery.OBSERVATIONS),
                            "results/duties_wiki/manifest.json": delivery.digest(delivery.WIKI / "manifest.json"),
                            "results/followup_distribution.json": delivery.digest(delivery.UPSTREAM)})

    def setUp(self):
        self.files = {}
        self.enterContext(patch.object(MemoryPath, "files", self.files))
        self.output = self.enterContext(redirect_stdout(StringIO()))
        self.send = self.enterContext(patch.object(delivery, "send", side_effect=receipt))
        self.save = self.enterContext(patch.object(delivery, "save", side_effect=self.save_once))
        root = MemoryPath(delivery.HISTORY)
        results = root / "results"
        self.enterContext(patch.object(deliver_longscan, "HISTORY", root))
        self.enterContext(patch.multiple(delivery.previous, CATALOG=results / "followup_catalog.json",
                                         UPSTREAM=results / "revisit_distribution.json", _upstream=lambda: ()))
        self.enterContext(patch.multiple(delivery, HISTORY=root, SOURCE=root / "duties",
                                         UPSTREAM=results / "followup_distribution.json",
                                         CATALOG=results / "duties_catalog.json",
                                         TARGET=results / "duties_distribution.json",
                                         OBSERVATIONS=results / "duties_observations.json",
                                         WIKI=results / "duties_wiki"))
        self.common = {"duties/README.md", "duties/observations.py", "duties/wiki/sql/peak_peer_context.sql",
                       "duties/wiki/README.md", "duties/wiki/worker.py", "duties/workflows.py", "duties/catalog.py",
                       "deliver_duties.py", "test_deliver_duties.py",
                       "results/followup_distribution.json", "results/duties_catalog.json"}
        for name in self.common | {"duties/notes.md", "duties/ignored.env",
                                  "duties/__pycache__/stale.py", "private/raw.bin",
                                  "results/followup_observations.json"}:
            self.files[root / name] = name.encode()
        self.old = {f"old_{i}": {"steps": [f"query_{i}"]} for i in range(34)}
        self.put(delivery.previous.CATALOG, dict(count=50101, paths=self.old))
        self.files[delivery.previous.UPSTREAM] = b"revisit receipt"
        parent = {p.relative_to(root).as_posix(): self.pin(p)
                  for p in (delivery.previous.UPSTREAM, delivery.previous.CATALOG)}
        self.sign_parent(dict(version=13, files={h: parent for h in delivery.HOSTS}))
        self.put(delivery.OBSERVATIONS, dict(
            requests=50101,
            code_sha256={"duties/observations.py": delivery.digest(root / "duties/observations.py")},
            inputs_sha256={"private/raw.bin": delivery.digest(root / "private/raw.bin")}))
        self.folders = [delivery.WIKI]
        for folder in self.folders:
            path = folder / "nested/evidence.dat"
            self.files[path] = folder.name.encode()
            self.put(folder / "manifest.json", dict(
                inputs={"private/raw.bin": delivery.digest(root / "private/raw.bin")},
                files={"nested/evidence.dat": delivery.digest(path)}))
        self.put(delivery.CATALOG, self.catalog())

    def test_local_cli_and_exact_host_split(self):
        delivery.main(["--dry-run"])
        index = json.loads(self.output.getvalue())
        self.assertEqual(index["version"], 14)
        expected = {"gpu04": {"results/duties_observations.json"},
                    "gpu05": {"results/duties_wiki/manifest.json", "results/duties_wiki/nested/evidence.dat"}}
        for host, files in expected.items():
            names = self.common | files
            self.assertEqual(index["files"][host], {n: self.pin(delivery.HISTORY / n) for n in names})
        self.send.assert_not_called()
        self.save.assert_not_called()

    def test_exactly_one_new_path(self):
        for n in (0, 2, 3, 4):
            with self.subTest(new_goals=n):
                self.put(delivery.CATALOG, self.catalog(n))
                with self.assertRaises(ValueError):
                    delivery.publish(True)
        self.send.assert_not_called()

    def test_exactly_one_new_sql(self):
        extra = delivery.SOURCE / "wiki/sql/extra.sql"
        self.files[extra] = b"extra"
        with self.assertRaisesRegex(ValueError, "one new duties SQL"):
            delivery.publish(True)
        del self.files[extra]
        del self.files[delivery.SOURCE / "wiki/sql/peak_peer_context.sql"]
        with self.assertRaisesRegex(ValueError, "one new duties SQL"):
            delivery.publish(True)
        self.send.assert_not_called()

    def test_observations_must_match_workload_code_and_sources(self):
        path = delivery.OBSERVATIONS
        metrics = delivery._read(path)
        for update in (dict(requests=50100), dict(code_sha256={"duties/observations.py": "0" * 64}),
                       dict(inputs_sha256={"private/raw.bin": "0" * 64})):
            with self.subTest(field=next(iter(update))):
                self.put(path, metrics | update)
                self.put(delivery.CATALOG, self.catalog())
                with self.assertRaises(ValueError):
                    delivery.publish(True)
        del self.files[path]
        with self.assertRaises(FileNotFoundError):
            delivery.publish(True)
        self.send.assert_not_called()
        self.save.assert_not_called()

    def test_catalog_must_pin_both_evidence_sets(self):
        for name in ("results/duties_observations.json", "results/duties_wiki/manifest.json"):
            with self.subTest(name=name):
                catalog = self.catalog()
                del catalog["inputs"][name]
                self.put(delivery.CATALOG, catalog)
                with self.assertRaisesRegex(ValueError, "Missing catalog input"):
                    delivery.publish(True)
        self.send.assert_not_called()
        self.save.assert_not_called()

    def test_root_readme_is_required_even_with_nested_docs(self):
        del self.files[delivery.SOURCE / "README.md"]
        with self.assertRaises(FileNotFoundError):
            delivery.publish(True)
        self.send.assert_not_called()
        self.save.assert_not_called()

    def test_declared_sql_cannot_change_without_refreshing_catalog(self):
        source = "duties/wiki/sql/peak_peer_context.sql"
        catalog = self.catalog()
        catalog["inputs"][source] = delivery.digest(delivery.HISTORY / source)
        self.put(delivery.CATALOG, catalog)
        self.files[delivery.HISTORY / source] = b"changed"
        with self.assertRaisesRegex(ValueError, "Digest mismatch"):
            delivery.publish(True)
        self.send.assert_not_called()
        self.save.assert_not_called()

    def test_bad_names_count_and_inherited_definitions(self):
        c = self.catalog()
        replaced = c["paths"].copy()
        replaced["replacement"] = replaced.pop("old_0")
        for change in (dict(count=50100), dict(paths=replaced),
                       dict(paths=c["paths"] | {"old_0": {"steps": ["edited"]}}),
                       dict(new_goals=c["new_goals"][:-1]),
                       dict(new_goals=["old_0"]), dict(new_goals=["alien"])):
            with self.subTest(change=next(iter(change))):
                self.put(delivery.CATALOG, c | change)
                with self.assertRaises(ValueError):
                    delivery.publish(True)
        self.send.assert_not_called()

    def test_parent_must_pin_exact_catalog_on_both_hosts(self):
        parent = delivery._read(delivery.UPSTREAM)
        parent["receipts"][0]["bytes"] += 1
        self.put(delivery.UPSTREAM, parent)
        with self.assertRaisesRegex(ValueError, "receipts"):
            delivery.publish(True)
        index = parent["index"]
        index["files"]["gpu05"]["results/followup_catalog.json"][1] = "0" * 64
        self.sign_parent(index)
        with self.assertRaisesRegex(ValueError, "Changed followup input"):
            delivery.publish(True)
        self.send.assert_not_called()

    def test_rehashing_changed_followup_catalog_cannot_replace_it(self):
        self.put(delivery.previous.CATALOG, dict(count=50101, paths=self.old, changed=True))
        self.put(delivery.CATALOG, self.catalog())
        with self.assertRaisesRegex(ValueError, "Changed followup input"):
            delivery.publish(True)
        self.send.assert_not_called()

    def test_parent_must_link_previous_receipt_on_each_host(self):
        index = delivery._read(delivery.UPSTREAM)["index"]
        del index["files"]["gpu04"]["results/revisit_distribution.json"]
        self.sign_parent(index)
        self.put(delivery.CATALOG, self.catalog())
        with self.assertRaisesRegex(ValueError, "Changed followup input"):
            delivery.publish(True)
        self.send.assert_not_called()
        self.save.assert_not_called()

    def test_prior_release_must_define_all_34_paths(self):
        self.old.pop("old_33")
        self.put(delivery.previous.CATALOG, dict(count=50101, paths=self.old))
        index = delivery._read(delivery.UPSTREAM)["index"]
        for group in index["files"].values():
            group["results/followup_catalog.json"] = self.pin(delivery.previous.CATALOG)
        self.sign_parent(index)
        self.put(delivery.CATALOG, self.catalog(2))
        with self.assertRaisesRegex(ValueError, "Unexpected followup baseline"):
            delivery.publish(True)
        self.send.assert_not_called()

    def test_wiki_must_respect_an_input_signed_on_other_host(self):
        index = delivery._read(delivery.UPSTREAM)["index"]
        name = "results/followup_decline/evidence.dat"
        pinned = delivery.HISTORY / name
        self.files[pinned] = b"original"
        index["files"]["gpu04"][name] = self.pin(pinned)
        self.sign_parent(index)
        self.put(delivery.CATALOG, self.catalog())
        self.files[pinned] = b"modified"
        for folder in self.folders:
            with self.subTest(folder=folder.name):
                manifest = folder / "manifest.json"
                original = delivery._read(manifest)
                self.put(manifest, original | {"inputs": {name: delivery.digest(pinned)}})
                self.put(delivery.CATALOG, self.catalog())
                with self.assertRaisesRegex(ValueError, "disagrees with a previous receipt"):
                    delivery.publish(True)
                self.put(manifest, original)
        self.send.assert_not_called()

    def test_each_audit_requires_all_and_only_declared_files(self):
        for folder in self.folders:
            for name in ("manifest.json", "nested/evidence.dat"):
                path = folder / name
                blob = self.files.pop(path)
                with self.assertRaises(FileNotFoundError):
                    delivery.publish(True)
                self.files[path] = blob
            self.files[folder / "extra.log"] = b"undeclared"
            with self.assertRaises(ValueError):
                delivery.publish(True)
            self.files.pop(folder / "extra.log")
            member = folder / "nested/evidence.dat"
            original = self.files[member]
            self.files[member] += b"changed"
            with self.assertRaises(ValueError):
                delivery.publish(True)
            self.files[member] = original
        self.files[delivery.HISTORY / "private/raw.bin"] = b"changed"
        with self.assertRaises(ValueError):
            delivery.publish(True)
        self.send.assert_not_called()

    def test_unsafe_member_name_blocks_all_transfers(self):
        path = self.folders[-1] / "manifest.json"
        manifest = delivery._read(path)
        manifest["files"]["../other.bin"] = "0" * 64
        self.put(path, manifest)
        self.put(delivery.CATALOG, self.catalog())
        with self.assertRaisesRegex(ValueError, "Bad relative name"):
            delivery.publish(True)
        self.send.assert_not_called()

    def test_first_publish_then_existing_receipt_is_read_only(self):
        with self.assertRaises(FileNotFoundError):
            delivery.main([])
        self.send.assert_not_called()
        delivery.main(["--publish"])
        original = self.files[delivery.TARGET]
        delivery.main([])
        delivery.main(["--publish"])
        self.assertEqual([c.args[2] for c in self.send.call_args_list], [False, False] + [True] * 6)
        self.assertEqual(original, self.files[delivery.TARGET])
        self.save.assert_called_once()
        self.files[delivery.SOURCE / "README.md"] = b"changed"
        with self.assertRaises(ValueError):
            delivery.publish(True)
        self.assertEqual(self.send.call_count, 8)

    def test_invalid_readback_prevents_signature(self):
        def wrong(host, encoded, check):
            result = receipt(host, encoded, check)
            if host == "gpu05" and check:
                result["bytes"] -= 1
            return result
        self.send.side_effect = wrong
        with self.assertRaises(ValueError):
            delivery.publish(True)
        self.save.assert_not_called()

    def test_corrupt_existing_receipt_blocks_even_explicit_publish(self):
        signed = delivery.plan()
        receipts = [receipt(h, delivery.canon(signed), True) for h in delivery.HOSTS]
        receipts[1]["files"] -= 1
        self.put(delivery.TARGET, dict(index=signed, receipts=receipts))
        with self.assertRaisesRegex(ValueError, "receipts"):
            delivery.main(["--publish"])
        self.send.assert_not_called()
        self.save.assert_not_called()

    def test_transport_failure_prevents_signature(self):
        self.send.side_effect = ConnectionError("test disconnect")
        with self.assertRaises(ConnectionError):
            delivery.publish(True)
        self.save.assert_not_called()

    def test_changes_during_transfer_prevent_signature(self):
        def change(host, encoded, check):
            self.files[delivery.SOURCE / "README.md"] = b"changed"
            return receipt(host, encoded, check)
        self.send.side_effect = change
        with self.assertRaisesRegex(ValueError, "changed during transfer"):
            delivery.publish(True)
        self.save.assert_not_called()


if __name__ == "__main__":
    unittest.main()
