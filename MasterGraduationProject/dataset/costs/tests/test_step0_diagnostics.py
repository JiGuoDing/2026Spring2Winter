"""Unit tests for Stage 1A Step 0 zero-leakage diagnostics."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np

COSTS_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(COSTS_DIR))

import step0_diagnostics as s0  # noqa: E402


class TestStep0Diagnostics(unittest.TestCase):
    def test_online_guard_blocks_eval_only(self) -> None:
        wl = s0.load_online_whitelist()["request_stream"]
        raw = {
            "req_id": "r000001",
            "timestamp": "2024-05-15T00:00:00Z",
            "query_text": "q",
            "query_emb": None,
            "plan_id": "plan_01",
            "act_key": "act_01",
            "domain": "sales",
            "permission": "staff",
            "snapshot": {"index": "v0"},
            "obj_types": ["rag", "resp"],
            "cluster_id": "cls_secret",
            "gold_doc_ids": ["d1"],
            "gold_fact_spans": [{"chunk_id": "d1#p01"}],
        }
        guard = s0.OnlineRecordGuard("request_stream", raw, wl)
        self.assertEqual(guard["domain"], "sales")
        for forbidden in ("cluster_id", "gold_doc_ids", "gold_fact_spans"):
            with self.assertRaises(s0.LeakageError):
                _ = guard[forbidden]
            with self.assertRaises(s0.LeakageError):
                guard.get(forbidden)

    def test_cluster_metrics_perfect_and_online_grouping(self) -> None:
        wl = s0.load_online_whitelist()["request_stream"]
        v1 = np.array([1.0, 0.0, 0.0], dtype=np.float32)
        v2 = np.array([0.99, 0.141, 0.0], dtype=np.float32)
        v2 /= np.linalg.norm(v2)
        v3 = np.array([0.0, 1.0, 0.0], dtype=np.float32)
        reqs = [
            s0.OnlineRecordGuard("request_stream", {"domain": "sales"}, wl, {"query_emb": v1}),
            s0.OnlineRecordGuard("request_stream", {"domain": "sales"}, wl, {"query_emb": v2}),
            s0.OnlineRecordGuard("request_stream", {"domain": "sales"}, wl, {"query_emb": v3}),
            s0.OnlineRecordGuard("request_stream", {"domain": "ops"}, wl, {"query_emb": v1}),
        ]
        preds = s0.online_incremental_cluster(reqs, tau_cls=0.90)
        self.assertEqual(preds[0], preds[1])
        self.assertNotEqual(preds[0], preds[2])
        # Same embedding in different domain must NOT merge
        self.assertNotEqual(preds[0], preds[3])
        m = s0.cluster_metrics(["a", "a", "b", "c"], preds)
        self.assertAlmostEqual(m["ari"], 1.0, places=4)
        self.assertAlmostEqual(m["purity"], 1.0, places=4)


if __name__ == "__main__":
    unittest.main()
