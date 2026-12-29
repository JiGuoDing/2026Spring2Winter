"""Small, offline contracts. Run python -B -m unittest linked30.test_finance."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from linked30.finance import Engine, PARENTS, affinity, continuity, verify


def request(tool, group="all", tenant="alpha", at="2025-02-20T00:00:00Z"):
    params = {affinity.RANK: {"k": 5, "report_day": "2024-12-31"},
              continuity.NOTICES: {"days": 7}}.get(tool, {})
    return dict(id="child", source_request="first", at=at, scope="filings",
                user=tenant+"-001", language="zh", mode="filings",
                intent=tool, object=group, params=params, tenant=tenant,
                steps=[PARENTS[tool], tool])


class TestFinance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = cls.enterClassContext(Engine())

    def checked(self, r, status, outcome, calls):
        t = self.engine.run(r)
        self.assertEqual(t["status"], status)
        self.assertEqual(t["derived"], dict(source_request="first", follow_up=outcome))
        self.assertEqual(sum(s["sql_calls"] for s in t["steps"]), calls)
        self.assertTrue(all(s["host"] == "local" for s in t["steps"]))
        with patch.object(affinity.Backend, "execute", side_effect=AssertionError("SQL rerun")):
            self.assertTrue(verify(r, json.loads(json.dumps(t))))
        return t

    def test_five_pairs(self):
        for tool in PARENTS:
            with self.subTest(tool=tool):
                r = request(tool)
                t = self.checked(r, "ok", "executed", 2)
                first, second = t["steps"]
                self.assertEqual(second["source_rows_sha256"], first["reference_sha256"])
                self.assertGreater(len(second["rows"]), 1)
                self.assertEqual(first["snapshot"], second["snapshot"])
                second["rows"].reverse()
                with self.assertRaises(ValueError):
                    verify(r, t)

    def test_no_detail_or_empty(self):
        for tool in (continuity.GAPS, continuity.QUESTIONS):
            self.checked(request(tool, "company_bax"), "ok", "no_detail", 1)
        self.checked(request(continuity.NOTICES, "company_bax"), "empty", "empty_parent", 1)

    def test_lease_boundary(self):
        first = request(continuity.NOTICES, "december", "beta", "2025-02-21T23:59:59Z")
        t = self.checked(first, "ok", "executed", 2)
        self.assertTrue(t["steps"][0]["scope_bindings"]["members"])
        denied = dict(first, at="2025-02-22T00:00:00Z")
        with patch.object(self.engine.backend, "execute", side_effect=AssertionError("denied SQL")):
            self.checked(denied, "denied", "denied", 0)
        with self.assertRaises(ValueError):
            verify(denied, t)

    def test_repeated_request_executes_twice_and_tampering_fails(self):
        r = request(affinity.RANK)
        backend = self.engine.backend
        with patch.object(backend, "execute", wraps=backend.execute) as execute:
            self.engine.run(r)
            t = self.engine.run(r)
            self.assertEqual(execute.call_count, 4)
        for step, field, value in ((0, "verified", 1), (1, "source_rows_sha256", "0"*64),
                                   (0, "sql_ms", float("nan")), (1, "sql_ms", 0),
                                   (0, "snapshot", "stale"), (1, "bindings", {})):
            with self.subTest(step=step, field=field):
                altered = deepcopy(t)
                altered["steps"][step][field] = value
                with self.assertRaises(ValueError):
                    verify(r, altered)
        with self.assertRaises(ValueError):
            verify(dict(r, source_request="wrong"), t)
        with self.assertRaises(ValueError):
            self.engine.run(dict(r, params={**r["params"], "reports": []}))


if __name__ == "__main__":
    unittest.main()
