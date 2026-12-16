import unittest
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory

from sim.audit_v5_ch1_consistency import AuditError, verify_manifest
from sim.audit_v5_gdsf import verify_links
from sim.gdsf import GDSF
from sim.unified_byte_scheduler import ByteCacheItem, QRepByteItem, load_cost_profile


def item(kind, key, size=10, chunks=""):
    return ByteCacheItem((kind, key), kind, key, size, "s", rag_chunks=frozenset(chunks))


def cache(fixed=False, budget=100):
    return GDSF(policy="fixed_gdsf_avoided" if fixed else "unified_gdsf_avoided",
                budget_bytes=budget, cost=load_cost_profile(),
                fixed_pool_quotas=dict(resp=20, plan=10, act=20, rag=50),
                chunk_byte_map=dict(x=10, y=10, z=10))


class TestBaselineEvidence(unittest.TestCase):
    def test_manifest_rejects_modified_or_duplicate_entries(self):
        with TemporaryDirectory() as d:
            base = Path(d)
            record = base / "row.csv"
            manifest = base / "SHA256SUMS"
            record.write_bytes(b"1")
            line = hashlib.sha256(b"1").hexdigest() + "  row.csv\n"
            manifest.write_text(line, encoding="utf8")
            self.assertIn("row.csv", verify_manifest(base, manifest))
            record.write_bytes(b"2")
            with self.assertRaises(AuditError):
                verify_manifest(base, manifest)
            record.write_bytes(b"1")
            manifest.write_text(line + line, encoding="utf8")
            with self.assertRaises(AuditError):
                verify_manifest(base, manifest)

    def test_document_links_and_footnotes(self):
        with TemporaryDirectory() as d:
            doc = Path(d) / "doc.md"
            doc.write_text("# 1.2 Test\n[section](#12-test) [source](doc.md#L1) [^a]\n[^a]: text", encoding="utf8")
            verify_links(doc)
            for bad in ("[a](missing.csv)", "[a](#wrong)", "[a](doc.md#L7)", "[^missing]"):
                doc.write_text(bad, encoding="utf8")
                with self.assertRaises(ValueError):
                    verify_links(doc)


class TestGDSF(unittest.TestCase):
    def test_fixed_isolation_ties_and_aging(self):
        c = cache(True)
        a, b = item("plan", "a"), item("plan", "b")
        tool = item("act", "t")
        for obj in (a, tool, b):
            self.assertTrue(c.admit_or_replace(obj, 1))
        self.assertEqual(set(c.items), {tool.uid, b.uid})
        self.assertEqual(c.clocks["act"], 0)
        self.assertGreater(c.clocks["plan"], 0)
        self.assertFalse(c.admit_or_replace(item("plan", "xx", 11), 2))
        self.assertLess(c.total_bytes, c.budget_bytes)
        c.audit()

    def test_rollback_when_second_victim_too_expensive(self):
        c = cache(budget=20)
        c._gain = lambda it: {"a": 1., "b": 10., "c": 6.}[it.key]
        for k in "ab":
            c.admit_or_replace(item("plan", k), 1)
        self.assertFalse(c.admit_or_replace(item("plan", "c", 20), 2))
        self.assertEqual(c.counts["reject_after_selection"], 1)
        self.assertEqual(c.clocks["all"], 0)
        self.assertEqual(c.total_bytes, 20)
        self.assertEqual(len(c.heaps["all"]), 2)
        c.audit()

    def test_shared_bytes_and_cover_frequency(self):
        c = cache(True)
        for k in ("xy", "yz"):
            c.admit_or_replace(item("rag", k, 10, k), 1)
        self.assertEqual(c.pool_bytes["rag"], 50)
        c.record_rag_chunk_hit(frozenset("yz"), "yz", 2)
        self.assertEqual(c.freq[("rag", "xy")], 1)
        c.record_rag_chunk_hit(frozenset("xyz"), "xyz", 3)
        self.assertEqual(c.freq, {("rag", "xy"): 2, ("rag", "yz"): 3})
        c.on_update_event("e", "doc", {"x"}, 4)
        self.assertEqual(c.pool_bytes["rag"], 30)
        self.assertEqual(c.chunk_ref_count["y"], 1)
        c.audit()

    def test_oversize_shared_candidate_preserves_residents(self):
        c = cache(True)
        c._gain = lambda it: 1. if it.key == "xy" else 100.
        c.admit_or_replace(item("rag", "xy", 10, "xy"), 1)
        self.assertFalse(c.admit_or_replace(item("rag", "xyz", 30, "xyz"), 2))
        self.assertEqual(c.pool_bytes["rag"], 30)
        self.assertEqual(set(c.items), {("rag", "xy")})
        c.audit()

    def test_residual_cost_and_fallback(self):
        c = cache(budget=1000)
        cost = c.cost
        r, t, p = item("resp", "r"), item("act", "t"), item("plan", "p")
        self.assertAlmostEqual(c._gain(t), c.means["all"] - cost.act_reuse_hit_ms)
        self.assertEqual(c._gain(r), c._independent_gain("resp"))
        q = QRepByteItem("q", "s", "nested_agg", frozenset({"act","plan","rag","resp"}),
                         r.uid, p.uid, ("rag", "xy"), frozenset("xy"), t.uid,
                         has_plan=True, has_rag=True, has_act=True, act_exec_ms=380.)
        c.record_q_rep(q)
        base = cost.resp_gen_ms - cost.resp_exact_hit_ms
        self.assertAlmostEqual(c._gain(t), c.means["nested_agg"] - cost.act_reuse_hit_ms)
        self.assertAlmostEqual(c._gain(r), base + cost.plan_gen_ms + cost.rag_retrieve_ms + c.means["nested_agg"])
        for obj in (t, p, item("rag", "x", 10, "x")):
            c.admit_or_replace(obj, 1)
        base += cost.plan_slot_bind_hit_ms + cost.act_reuse_hit_ms
        self.assertAlmostEqual(c._gain(r), base + cost.rag_retrieve_ms)
        c.admit_or_replace(item("rag", "y", 10, "y"), 2)
        self.assertAlmostEqual(c._gain(r), base + cost.rag_reuse_hit_ms)
