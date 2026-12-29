"""Small in-memory tests. From dataset/history: python -B -m unittest cachebench.test_core.

Use the real per-day cache and node adapter with a recording backend. No
deployment, production traces, external SQL connections or replay outputs.
"""
from datetime import datetime
from hashlib import sha256
import json
import os
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cachebench import core

# Only the Linux deployment handshake needs pwd. Never call node.main here.
if os.name == "nt":
    with patch.dict(sys.modules, {"pwd": SimpleNamespace()}):
        from cachebench.node import Provider
else:
    from cachebench.node import Provider


DAY = "2025-02-21"
RANK = "growth_top"
CAPITAL = "filings/working_capital"
RULES = [(tenant, domain, "2025-02-01", "2025-02-22" if (tenant, domain) == ("beta", "filings")
          else "2025-03-01") for tenant in ("alpha", "beta") for domain in ("wiki", "filings")]
REVISION = datetime(2025, 2, 21, 10, 0, 3)
WINDOW = dict(start="2025-02-14", split="2025-02-17", stop="2025-02-20")


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf8")


def request(seq, second=None, *, root=RANK, child=None, tenant="alpha", obj="all",
            params=None, day=DAY, mode="daily"):
    if root.startswith("filings/"):
        mode = "filings"
    p = params if params is not None else dict(k=10, width_days=3)
    # A child has no prefilled input. The only possible source is a real rank.
    return dict(id=str(seq), at=f"{day}T10:00:{seq if second is None else second:02d}Z",
                scope="filings" if mode == "filings" else "wiki", tenant=tenant, object=obj,
                mode=mode, intent=child or root, params=p, args=[p],
                steps=[root, child] if child else [root], chain=bool(child))


class RecordingDB:
    """Minimal backend. Capture exactly what Provider sends on a miss."""
    def __init__(self, wiki=True):
        self.base = SimpleNamespace(rules=RULES, change_times=[REVISION, REVISION])
        self.rules = RULES
        self.data = ([], {}, {}, {})
        self.calls = []
        self.provider = Provider(self, wiki)

    def execute(self, name, args, at, tenant, scope=None, prior=None):
        self.calls.append((name, args, at, tenant, scope, prior))
        snap = f"daily/{scope}/{at[:10]}"
        proof = {}
        if name == RANK:
            rows = [] if scope == "empty" else [[42, 2, 8, 6], [7, 3, 4, 1]]
            proof = dict(origin_tenant=tenant, scope=scope, scope_sha256="scope-hash", scope_size=20,
                         bindings=dict(WINDOW, k=args["k"]), input_snapshot="verified input",
                         sql_sha256="statement-hash", as_of=at[:10]+"T00:00:00Z",
                         reference_sha256=sha256(encode(rows)).hexdigest())
        elif name.startswith("wiki_"):
            rows = [[i, row[0]] for i, row in enumerate(prior["rows"], 1)]
        elif name == CAPITAL:
            # Two issuers, same short list for k=5,10. Accession changes by year.
            rows = [[issuer, issuer+"-"+args["report_day"], 8, 3, 5] for issuer in ("B", "A")]
        elif name.startswith("filings/"):
            rows = args["reports"]
        else:
            rows = [[2 if datetime.fromisoformat(at[:-1]) >= REVISION else 0]]
        return dict(verified=True, status="ok" if rows else "empty", rows=rows, columns=["列"],
                    snapshot=snap, sql_calls=1, sql_ms=1.25, **proof)


def run(rows, arm="joint", limit=core.LIMIT):
    db = RecordingDB(rows[0]["scope"] == "wiki")
    report = core.run_day(rows, db.provider, arm, limit)
    return report, db.calls


class ByteBudget(unittest.TestCase):
    def test_two_namespaces_compete_for_one_budget_including_rank_proof(self):
        r = request(1)
        s = RecordingDB().execute(RANK, r["params"], r["at"], "alpha", "all")
        context = ["alpha", "wiki", "all", "daily", DAY]
        table = dict(tool=RANK, rows=s["rows"], columns=["列"], status="ok", snapshot=s["snapshot"])
        answer = dict(status="ok", derived={}, tables=[table])
        proof = {k: v for k, v in s.items() if k not in ("sql_calls", "sql_ms")}
        answer_n = len(encode(["answer", context, RANK, r["params"], [RANK]])) + len(encode(answer))
        tool_n = len(encode(["tool", context, RANK, r["params"]])) + len(encode(dict(proof, tool=RANK)))
        total = answer_n + tool_n
        for arm, cap, resident, evicted in (("final", total, answer_n, 0), ("joint", total, total, 0),
                                            ("joint", total-1, answer_n, 1)):
            with self.subTest(arm=arm, cap=cap):
                out, _ = run([r], arm, cap)
                self.assertEqual(len(out["pools"]), 1)
                stats = out["pools"][0]
                self.assertLessEqual(stats["peak"], cap)
                self.assertEqual(stats["end"], resident)
                self.assertEqual(stats["written_bytes"], answer_n if arm == "final" else total)
                self.assertEqual(stats.get("evicted", 0), evicted)
                self.assertEqual(out["events"][0]["sha"], sha256(encode(answer)).hexdigest())

    def test_oversize_is_bypassed_before_eviction_and_lru_refreshes_on_read(self):
        pool = core.Pool(8)
        pool.put(b"a", b"[1]", "A", True)
        pool.put(b"b", b"[2]", "B", False)
        pool.put(b"long-key", b"[0]", "never", False)
        self.assertEqual((pool.size, pool.stats["oversize"], pool.stats["evicted"]), (8, 1, 0))
        value, _ = pool.get(b"a")
        value[0] = 9
        pool.put(b"c", b"[3]", "C", False)
        self.assertEqual(pool.get(b"b"), (None, None))
        self.assertEqual(pool.get(b"a"), ([1], "A"))
        with self.assertRaises(ValueError):
            pool.put(b"a", b"[9]", "tampered", True)
        pool.advance("new")
        self.assertEqual((pool.size, pool.stats["expired"]), (4, 1))
        self.assertEqual(pool.get(b"c"), ([3], "C"))

    def test_zero_budget_forces_actual_calls(self):
        for arm, count in (("final", 2), ("joint", 4)):
            out, calls = run([request(1), request(2)], arm, 0)
            self.assertEqual(len(calls), 2)
            self.assertEqual(out["pools"][0]["peak"], 0)
            self.assertEqual(out["pools"][0]["oversize"], count)


class PublicationAndPermissions(unittest.TestCase):
    def test_equal_arrivals_do_not_see_pending_answers_or_tools(self):
        for arm in ("final", "joint"):
            out, calls = run([request(1), request(2, 1), request(3)], arm)
            self.assertEqual([e["final"] for e in out["events"]], [None, None, "2"])
            self.assertEqual([e["tools"] for e in out["events"]], [[None], [None], []])
            self.assertEqual(len(calls), 2)
        out, calls = run([request(1), request(2, 1, child="wiki_calendar")])
        self.assertEqual([c[0] for c in calls], [RANK, RANK, "wiki_calendar"])
        self.assertEqual(out["events"][1]["tools"], [None, None])

    def test_new_revision_inclusive_both_caches_drop_only_arrival_keys(self):
        def live(i):
            return request(i, root="ref_distribution", mode="arrival", params={"threshold": 5})
        rows = [live(0), request(1), live(2), live(3), request(4), live(5)]
        for arm, expired in (("final", 1), ("joint", 2)):
            out, calls = run(rows, arm)
            self.assertEqual(len(calls), 3)
            self.assertEqual(out["pools"][0]["expired"], expired)
            events = out["events"]
            self.assertEqual([e["final"] for e in events], [None, None, "0", None, "1", "3"])
            self.assertNotEqual(events[0]["sha"], events[3]["sha"])
        self.assertEqual(RecordingDB().provider.state(live(3)), (True, (DAY, 2)))

    def test_refuse_cross_day_or_out_of_order_input_and_non_midnight_finance(self):
        for rows in ([request(2), request(1)], [request(1), request(2, day="2025-02-22")]):
            with self.assertRaises(ValueError):
                run(rows)
        db = RecordingDB(False)
        for docs, corrections in (([("acc", "A", "A", None, REVISION)], {}), ([], {"acc": [REVISION]})):
            db.data = (docs, corrections, {}, {})
            with self.assertRaises(ValueError):
                Provider(db, False)

    def test_every_lookup_checks_grant_even_if_same_key_remains_resident(self):
        db = RecordingDB(False)
        db.provider.rules = [("beta", "filings", DAY, DAY+"T10:00:02")]
        rows = [request(i, root=CAPITAL, child="filings/citations_for_reports", tenant="beta",
                        params=dict(report_day="2023-12-31", k=5)) for i in (1, 2, 3)]
        out = core.run_day(rows, db.provider, "joint")
        self.assertEqual(len(db.calls), 2)
        denied = sha256(encode(dict(status="denied", derived={"follow_up": "denied"}, tables=[]))).hexdigest()
        for event in out["events"][1:]:
            self.assertEqual((event["sha"], event["final"], event["tools"]), (denied, None, []))
        self.assertEqual(out["pools"][0]["written"], 3)
        # Also check the real day boundary and a fully cold denied request.
        out, calls = run([dict(rows[0], at="2025-02-22T00:00:00Z")])
        self.assertFalse(calls)
        self.assertEqual(out["pools"][0]["end"], 0)

    def test_tenant_and_scope_partition_both_namespaces(self):
        rows = [request(0), request(1, tenant="beta"), request(2, obj="people"),
                request(3, tenant="beta", child="wiki_edits"), request(4, obj="people", child="wiki_edits")]
        out, calls = run(rows)
        self.assertEqual([e["tools"] for e in out["events"]],
                         [[None], [None], [None], ["1", None], ["2", None]])
        self.assertEqual(calls[-2][-1]["origin_tenant"], "beta")
        self.assertEqual(calls[-1][-1]["scope"], "people")


class ActualDependencies(unittest.TestCase):
    def test_unverified_or_mixed_results_cannot_be_published(self):
        # Successful execution alone is insufficient. A second table must
        # also be verified and belong to the same input snapshot.
        for alteration, message in (({"verified": False}, "uncertified"),
                                    ({"sql_calls": 0}, "uncertified"),
                                    ({"status": "unknown"}, "uncertified"),
                                    ({"snapshot": "different"}, "mixed result")):
            with self.subTest(alteration=alteration):
                db = RecordingDB()
                backend = db.provider
                call = backend.call

                def changed(row, index, args, prior):
                    raw = call(row, index, args, prior)
                    return dict(raw, **alteration) if index else raw

                backend.call = changed
                with self.assertRaisesRegex(ValueError, message):
                    core.run_day([request(1, child="wiki_streak")], backend, "joint")

    def test_actual_child_key_depends_on_order_and_both_periods(self):
        r = request(1, child="wiki_edit_overlap")
        root = dict(rows=[[42, 2, 8, 6], [7, 3, 4, 1]], bindings=dict(WINDOW, k=10))
        key = core.tool_args(r, 1, [root])
        self.assertEqual(key, dict(WINDOW, page_ids=[42, 7]))
        self.assertNotEqual(key, core.tool_args(r, 1, [dict(root, rows=root["rows"][::-1])]))
        for field in WINDOW:
            moved = dict(root, bindings={**root["bindings"], field: "2025-02-15"})
            self.assertNotEqual(key, core.tool_args(r, 1, [moved]))
        # The actual page list and periods are identical even if a short
        # ranking originally came from a request with a different k.
        shorter = dict(root, bindings=dict(WINDOW, k=5))
        self.assertEqual(key, core.tool_args(r, 1, [shorter]))

    def test_prior_cache_hit_supplies_proof_and_order_without_golden_rows(self):
        rows = [request(1), request(2, child="wiki_calendar"), request(3, child="wiki_edits"),
                request(4, child="wiki_calendar")]
        # The child has no supplied list. Unrelated offline fields must not
        # affect the lookup, payload or which rows the backend receives.
        rows[3].update(rows=[[999]], bindings={"page_ids": [999]}, result_sha256="poison", user="someone else")
        final, uncached = run(rows, "final")
        joint, calls = run(rows)
        self.assertEqual([e["sha"] for e in final["events"]], [e["sha"] for e in joint["events"]])
        self.assertEqual((len(uncached), len(calls)), (5, 3))
        self.assertEqual([c[0] for c in calls], [RANK, "wiki_calendar", "wiki_edits"])
        self.assertEqual(joint["events"][3]["final"], "2")
        for i in (1, 2):
            prior = calls[i][-1]
            self.assertEqual(core.tool_args(rows[i], 1, [prior]), dict(WINDOW, page_ids=[42, 7]))
            self.assertEqual(prior["reference_sha256"], sha256(encode(prior["rows"])).hexdigest())
            self.assertEqual(prior["origin_tenant"], "alpha")
            self.assertNotIn("sql_ms", prior)
            self.assertEqual(joint["events"][i]["tools"], ["1", None])

    def test_empty_rank_is_cacheable_but_never_dispatches_a_child(self):
        rows = [request(1, obj="empty", child="wiki_calendar"), request(2, obj="empty", child="wiki_edits"),
                request(3, obj="empty", child="wiki_calendar")]
        out, calls = run(rows)
        self.assertEqual([c[0] for c in calls], [RANK])
        self.assertEqual(out["events"][1]["tools"], ["1"])
        self.assertEqual(out["events"][2]["final"], "1")
        self.assertEqual(len({e["sha"] for e in out["events"]}), 1)
        self.assertEqual(out["events"][0]["sha"], run(rows, "final")[0]["events"][0]["sha"])
        with self.assertRaises(ValueError):
            core.tool_args(rows[0], 1, [{"rows": []}])

    def test_report_key_uses_ordered_pairs_not_rank_limit_or_issuer_alone(self):
        rows = [request(i, root=CAPITAL, child="filings/balance_for_reports",
                        params=dict(report_day=day, k=k))
                for i, day, k in ((1, "2023-12-31", 5), (2, "2023-12-31", 10), (3, "2024-12-31", 5))]
        out, calls = run(rows)
        self.assertEqual([e["tools"] for e in out["events"]], [[None, None], [None, "1"], [None, None]])
        self.assertEqual(len(calls), 5)
        self.assertEqual(calls[1][1], dict(portfolio="all", reports=[["B", "B-2023-12-31"], ["A", "A-2023-12-31"]]))
        self.assertNotEqual(calls[-1][1], calls[1][1])

    def test_empty_sibling_retained_and_derived_ids_follow_primary_order(self):
        r = request(1)
        r.update(intent="traffic_brief", steps=[RANK, "rolling/rank_turnover"])
        left = dict(tool=RANK, columns=["id"], rows=[[42], [7]], status="ok", snapshot="d")
        right = dict(left, tool=r["steps"][1], rows=[], status="empty")
        answer = core.assemble(r, [left, right])
        self.assertEqual(answer["status"], "ok")
        self.assertEqual(answer["tables"][1]["rows"], [])
        right.update(rows=[[7, 11, 10], [42, 12, 1]], status="ok")
        self.assertEqual(core.assemble(r, [left, right])["derived"]["newly_popular_growth_leaders"], [42, 7])
        r["intent"] = "screen_comparison"
        right["rows"] = [[13], [42], [3]]
        self.assertEqual(core.assemble(r, [left, right])["derived"], {"new_page_ids": [13, 3]})


if __name__ == "__main__":
    unittest.main()
