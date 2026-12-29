"""Transport-only tests. Never connect to a server or write a bundle."""
from hashlib import sha256
import json
import unittest
from unittest.mock import patch

from expanded import remote as batches
from live import remote


class LiveTransport(unittest.TestCase):
    def test_exact_domains_and_sources(self):
        catalog = json.loads((remote.HISTORY / "business/catalog/catalog.json").read_bytes())
        wiki, financial = (set(remote._names(h, catalog)) for h in remote.HOSTS)
        scripts = {x for x in wiki | financial if x.endswith(".sql")}
        self.assertEqual(len(scripts), 65)
        self.assertEqual(len(scripts & wiki), 57)
        self.assertEqual(len(scripts & financial), 8)
        self.assertFalse(scripts & wiki & financial)
        self.assertIn("results/live_sources/tokens.json.gz", wiki)
        self.assertIn("rolling_inputs/adapter.py", wiki)
        self.assertIn("live/finance.py", financial)
        self.assertIn("results/live_sources/finance.json", financial)
        self.assertFalse(any(name.startswith("rolling_inputs/") for name in financial))
        self.assertFalse(any(name.endswith(("_pull.py", "_extract.py")) for name in wiki | financial))
        self.assertFalse(any("finance" in name for name in wiki))
        self.assertFalse(any("tokens" in name for name in financial))
        self.assertFalse(any("/test_" in name or "private/" in name for name in wiki | financial))
        with self.assertRaises(ValueError):
            remote._names("gpu03", catalog)

    def test_receipts(self):
        data = json.loads((remote.HISTORY / "results/rolling_inputs_jan31/pairs.json").read_bytes())
        pins = data["inputs"]
        self.assertEqual(set(pins["receipts"]), {"bizpairs420", "febdays540", "febversions540"})
        for key, digest in pins["receipts"].items():
            source = remote.HISTORY / "results" / (key + ".json")
            self.assertIn("results/" + key + ".json", remote.WIKI)
            self.assertEqual(sha256(source.read_bytes()).hexdigest(), digest)
        self.assertEqual(sha256((remote.HISTORY / "rolling_inputs/build.py").read_bytes()).hexdigest(),
                         pins["builder"])

    def test_multi_step_calls_are_not_deduplicated(self):
        pair = remote.Pair()
        pair.manifest = {"gpu04": {"sql_hashes": {"growth_top": "wiki", "rank_then_check": "evidence"}},
                         "gpu05": {"sql_hashes": {"filings/working_capital": "financial"}}}
        pair._procs = {h: h for h in remote.HOSTS}
        outstanding, observed = {}, []

        def send(host, group):
            self.assertNotIn(host, outstanding)
            outstanding[host] = json.loads(json.dumps(group))

        def receive(conn, host):
            self.assertEqual(conn, host)
            group = outstanding.pop(host)
            ids = [t[0] for t in group]
            self.assertEqual(ids, sorted(set(ids)))
            observed.extend(ids)
            return {"ids": ids, "host": host, "results": [{"call": row[1:]} for row in group]}

        at = "2025-02-12T08:09:12Z"
        first = ("growth_top", {"k": 5, "width_days": 3}, at, "beta", "football")
        second = ("rank_then_check", {"k": 5, "width_days": 3, "min_edits": 2}, at, "beta", "football")
        third = ("filings/working_capital", {"k": 5, "report_day": "2024-12-31"}, at, "gamma", "all")
        calls = [first, first, second, third, first] * 26
        with patch.object(batches, "_send", send), patch.object(batches, "_receive", receive):
            responses = pair.batch(calls)
            self.assertEqual([r["call"] for r in responses], [list(c) for c in calls])
            self.assertEqual([r["host"] for r in responses],
                             ["gpu05" if c == third else "gpu04" for c in calls])
            self.assertEqual(sorted(observed), list(range(1, len(calls) + 1)))
            self.assertEqual(pair.batch([]), [])
            self.assertFalse(outstanding)
