"""Unit tests for Stage 1B 3090 heterogeneous repair measurement script."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

COSTS_DIR = Path(__file__).resolve().parents[1]
if str(COSTS_DIR) not in sys.path:
    sys.path.insert(0, str(COSTS_DIR))

import measure_repair_v2_hetero_3090 as h3090  # noqa: E402
import measure_repair_v2_sql_injected as rv2  # noqa: E402


class _FakeHTTPResponse:
    def __init__(self, body: dict) -> None:
        self._raw = json.dumps(body, ensure_ascii=False).encode("utf-8")

    def read(self) -> bytes:
        return self._raw

    def __enter__(self) -> _FakeHTTPResponse:
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None


class TestMeasureRepairV2Hetero3090(unittest.TestCase):
    def test_chat_call_nothink_payload_and_reasoning_zero(self) -> None:
        captured: dict = {}

        def _fake_open(req, timeout=300):
            captured["url"] = req.full_url
            captured["payload"] = json.loads(req.data.decode("utf-8"))
            return _FakeHTTPResponse(
                {
                    "choices": [
                        {
                            "finish_reason": "stop",
                            "message": {
                                "content": '{"faithful": true, "complete": true, "reason": "ok"}',
                            },
                        }
                    ],
                    "usage": {"prompt_tokens": 100, "completion_tokens": 20},
                }
            )

        with mock.patch.object(h3090._NO_PROXY_OPENER, "open", side_effect=_fake_open):
            res = h3090.chat_call_nothink(
                "http://127.0.0.1:8001/v1",
                "dummy",
                "qwen3.8-27b",
                [{"role": "user", "content": "hi"}],
                max_tokens=512,
                enable_thinking=False,
            )

        self.assertEqual(captured["url"], "http://127.0.0.1:8001/v1/chat/completions")
        self.assertEqual(captured["payload"]["chat_template_kwargs"], {"enable_thinking": False})
        self.assertEqual(res["reasoning_chars"], 0)
        self.assertFalse(res["truncated"])

    def test_summarize_hetero_false_accept_precheck_and_hw_weights(self) -> None:
        rows = [
            {
                "pair_id": "p1",
                "main_slot": "qwen3.8-27b-gpu02",
                "repair_model": "qwen3.8-27b",
                "repair_tag": "qwen3.8-27b-int4-nothink",
                "stratum": "local_change",
                "change_type": "metric_change",
                "event_id": "e1",
                "hetero_local_repair": {"elapsed_ms": 6000.0, "reasoning_chars": 0},
                "hetero_local_verify": {"elapsed_ms": 2000.0, "dual_pass": True, "reasoning_chars": 0},
                "hetero_local_gold_eval": {"gold_num_pass": False},
                "fallback_triggered_pure": False,
                "fallback_triggered_precheck": True,
                "false_accept_pure": True,
                "homo_local_repair": {"elapsed_ms": 130000.0},
                "homo_local_verify": {"elapsed_ms": 50000.0},
                "homo_fallback_triggered": True,
                "full_regen": {"elapsed_ms": 75000.0},
                "full_gold_eval": {"gold_num_pass": True},
            },
            {
                "pair_id": "p2",
                "main_slot": "qwen3.8-27b-gpu02",
                "repair_model": "qwen3.8-27b",
                "repair_tag": "qwen3.8-27b-int4-nothink",
                "stratum": "local_change",
                "change_type": "metric_change",
                "event_id": "e2",
                "hetero_local_repair": {"elapsed_ms": 5000.0, "reasoning_chars": 0},
                "hetero_local_verify": {"elapsed_ms": 2000.0, "dual_pass": True, "reasoning_chars": 0},
                "hetero_local_gold_eval": {"gold_num_pass": True},
                "fallback_triggered_pure": False,
                "fallback_triggered_precheck": False,
                "false_accept_pure": False,
                "homo_local_repair": {"elapsed_ms": 120000.0},
                "homo_local_verify": {"elapsed_ms": 40000.0},
                "homo_fallback_triggered": False,
                "full_regen": {"elapsed_ms": 75000.0},
                "full_gold_eval": {"gold_num_pass": True},
            },
        ]
        s = h3090.summarize_hetero_records("qwen3.8-27b-gpu02", "qwen3.8-27b-int4-nothink", rows)
        st = s["strata"]["local_change_rho_lt_05"]
        self.assertEqual(st["false_accept_rate_pct"], 50.0)
        self.assertEqual(st["false_accept_rate_precheck_pct"], 0.0)
        self.assertAlmostEqual(st["local_dual_pass_pct_ci"]["point"], 100.0)
        self.assertAlmostEqual(st["local_precheck_pass_pct_ci"]["point"], 50.0)
        self.assertAlmostEqual(st["local_with_fallback_e2e_gold_pass_pct_ci"]["point"], 50.0)
        self.assertAlmostEqual(st["local_precheck_with_fallback_e2e_gold_pass_pct_ci"]["point"], 100.0)
        dep = st["deployment_e2e"]["prod_rag_gpu_act_c1"]
        self.assertGreater(dep["net_saving_pct_clustered_ci"]["point"], 80.0)
        self.assertGreater(dep["net_saving_precheck_pct_clustered_ci"]["point"], 30.0)
        self.assertGreater(
            dep["hardware_normalized_saving_ci"]["w_0.25"]["point"],
            dep["hardware_normalized_saving_ci"]["w_1.0"]["point"],
        )

    def test_existing_repair_v2_baselines_readable_without_mutation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            for slot in h3090.MAIN_SLOTS:
                recs = h3090.load_main_baseline_records(slot)
                self.assertEqual(len(recs), 40)
            self.assertTrue((rv2.OUT_DIR / "repair_v2_summary.json").is_file())
            self.assertTrue(Path(td).exists())


if __name__ == "__main__":
    unittest.main()
