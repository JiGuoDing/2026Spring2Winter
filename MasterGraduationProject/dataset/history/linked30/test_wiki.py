"""Small, local, single-threaded checks over the released Wikimedia observations."""
from copy import deepcopy
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from linked30 import wiki
from stability29_steps import signatures


def request(name="rolling/edit_clusters", **overrides):
    params = {"width_days": 3}
    if name != wiki.affinity.EDIT:
        params["k"] = 10
    if name in ("repeat_leaders", wiki.affinity.GAP):
        params["min_days"] = 2
    child = wiki.FOLLOW[name]
    return dict(id="linked-test", source_request="source", tenant="alpha",
                at="2025-02-04T00:00:00Z", scope="wiki", object="villages",
                intent=child, params=params, steps=[name, child]) | overrides


class WikiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = wiki.Engine()
        cls.addClassCleanup(cls.engine.close)

    def checked(self, r):
        trace = json.loads(json.dumps(self.engine.run(r)))
        self.assertTrue(wiki.verify(r, trace))
        x = SimpleNamespace(at=r["at"], domain="wiki", status=trace["status"],
                            action="independent", tenant=r["tenant"])
        grants = [] if x.status == "denied" else [[r["tenant"], "wiki"]]
        items = signatures(x, trace["steps"], grants)
        self.assertEqual(len(items), sum(s["sql_calls"] for s in trace["steps"]))
        return trace

    def test_authorization_precedes_sql(self):
        with wiki.Engine() as fresh, patch.object(wiki.affinity, "Backend", side_effect=AssertionError):
            r = request(tenant="gamma")
            t = fresh.run(r)
            self.assertEqual(t["derived"]["follow_up"], "denied")
            self.assertTrue(fresh.verify(r, t))
            self.assertEqual([s["sql_calls"] for s in t["steps"]], [0])
            with self.assertRaises(ValueError):
                fresh.verify(r, dict(t, status="ok"))

    def test_bad_arguments_fail_closed(self):
        for r in (request(wiki.affinity.GAP, object="cohort"),
                  request(params=dict(width_days=3, k=10, page_ids=[23])),
                  request(params=dict(width_days=7, k=11)), request(at="2025-03-01T00:00:00Z"),
                  request(intent="pages_leader_review"), request(source_request="linked-test")):
            with self.subTest(request=r), self.assertRaises(ValueError):
                self.engine.run(r)

    def test_empty_parent_stops(self):
        t = self.checked(request())
        self.assertEqual((t["status"], t["derived"]["follow_up"], len(t["steps"])),
                         ("empty", "empty_parent", 1))

    def test_four_analysis_contracts(self):
        for family in wiki.FAMILIES:
            examples = json.loads((family.OUT / "report.json").read_bytes())["examples"]
            for parent, example in examples.items():
                with self.subTest(parent=parent):
                    r = request(parent, tenant=example["id"].split("_")[1].split("-")[0],
                                at=example["at"], object=example["scope"], params=example["parameters"])
                    t = self.checked(r)
                    self.assertEqual(t["derived"]["follow_up"], "executed")
                    first, detail = t["steps"]
                    self.assertEqual(first["reference_sha256"], detail["source_rows_sha256"])
                    for key, step in (("parent_rows", first), ("detail_rows", detail)):
                        if key in example:
                            self.assertEqual(step["rows"], example[key])
                        else:
                            self.assertEqual(len(step["rows"]), example["row_count"])
                            self.assertEqual(step["rows"][:5], example["first_" + key])

    def test_verifier_checks_bindings_clock_and_order(self):
        r = request("repeat_leaders")
        trace = self.checked(r)
        for change in (
            lambda s: s[1]["bindings"]["page_ids"].reverse(),
            lambda s: s[0]["rows"].reverse(),
            lambda s: s[1].update(as_of="2025-02-05T00:00:00Z"),
            lambda s: s[0].update(sql_ms=0),
            lambda s: s[1].update(source_rows_sha256="f" * 64),
        ):
            t = deepcopy(trace)
            change(t["steps"])
            with self.assertRaises(ValueError):
                wiki.verify(r, t)


if __name__ == "__main__":
    unittest.main()
