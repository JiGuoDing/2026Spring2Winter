"""Boundary checks for the read-only Wikimedia attribution."""
from collections import Counter
from unittest import TestCase
from unittest.mock import Mock

from policies.lru_diagnosis import TracedPool, measure, pack, pin, step_times, summarize


class Attribution(TestCase):
    def test_common_jitter_and_missing_sql_are_separate(self):
        c = Counter(requests=3, tool_hits=1, lost_whole_steps=1,
                    final_batch_1_ns=100, final_batch_2_ns=110,
                    joint_batch_1_ns=90, joint_batch_2_ns=100)
        for sql, f, j in [(0.000012, (30, 40), (20, 22)),
                          (0.000020, (24, 26), ()), (None, (), (16, 18))]:
            c.update(measure({"sql_ms": sql}, {"final": f, "joint": j}, 50))
        report = summarize(c)
        self.assertEqual(report["timed_reference_saving_ns"], 20)
        self.assertEqual(report["untimed_added_backend_ns"], 17)
        self.assertEqual(report["fixed_backend_saving_ns"], 8)
        self.assertEqual(report["common_saving_ns"], 14)
        self.assertEqual(report["outside_backend_saving_ns"], -12)
        self.assertEqual(report["batch_saving_ns"], 10)
        self.assertEqual(report["joint_backend_ns_per_written_tool_byte"], 0.38)

    def test_tool_recovers_lost_whole_step(self):
        c = measure({"sql_ms": None}, {"final": (), "joint": ()}, 30)
        c.update(lost_whole_steps=1, recovered_after_loss=1, tool_hits=1)
        self.assertEqual(summarize(c)["saved_calls"], 0)
        self.assertEqual(c["neither"], 1)
        self.assertEqual(c["joint_untimed"], 0)

    def test_eviction_and_expiry_have_different_causes(self):
        answer = pack(["answer", [], "request"])
        tool = pack(["tool", [], "query"])
        pool = TracedPool(len(answer) + 2)
        pool.put(answer, b"{}", "a", False)
        pool.put(tool, b"{}", "b", False)
        self.assertEqual(pool.displaced[answer]["triggering_insert"]["id"], "b")
        self.assertEqual(pool.displaced[answer]["previous"], "a")
        pool.put(answer, b"{}", "c", True)
        pool.advance("later")
        self.assertFalse(pool.displaced)
        self.assertEqual(pool.stats["expired"], 1)

    def test_events_require_consistent_timing(self):
        event = dict(final=None, tools=[None], ns=[1], sql=[None])
        bad = dict(event, sql=[0.000001])
        with self.assertRaises(ValueError):
            step_times([event, bad], 0, "joint", {"sql_ms": None})
        hit = dict(event, tools=["source"])
        with self.assertRaises(ValueError):
            step_times([hit, hit], 0, "joint", {"sql_ms": None})

    def test_seal_refuses_replacement(self):
        path = Mock()
        path.name = "sealed"
        path.exists.return_value = True
        path.read_bytes.return_value = b"original"
        with self.assertRaises(ValueError):
            pin(path, b"different", True)
        path.open.assert_not_called()
