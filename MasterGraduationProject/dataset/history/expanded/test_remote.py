"""Local transport tests. No SSH, reference executions or dataset writes."""
import json
import unittest
from unittest.mock import patch

from expanded import remote


class BatchOrder(unittest.TestCase):
    def setUp(self):
        self.pair = remote.Pair()
        self.pair.manifest = {
            "gpu04": {"sql_hashes": {"growth_top": "wiki"}},
            "gpu05": {"sql_hashes": {"filings/latest_report": "financial"}},
        }
        self.pair._procs = {host: host for host in remote.HOSTS}
        self.transfers = []
        self.pending = {}
        for name, fn in (("_send", self._send), ("_receive", self._receive)):
            worker = patch.object(remote, name, fn)
            worker.start()
            self.addCleanup(worker.stop)

    def _send(self, host, group):
        self.assertNotIn(host, self.pending)
        self.assertLessEqual(len(group), remote.MAX_BATCH)
        self.transfers.append(("write", host, [x[0] for x in group]))
        self.pending[host] = json.loads(json.dumps(group))

    def _receive(self, conn, host):
        self.assertEqual(host, conn)
        self.transfers.append(("read", host))
        group = self.pending.pop(host)
        return {"host": host, "ids": [row[0] for row in group],
                "results": [{"seq": row[0], "call": row[1:]} for row in group]}

    @staticmethod
    def _calls(n):
        return [("growth_top" if i % 3 else "filings/latest_report", {}, "2025-02-01T12:00:00Z",
                 "alpha", "people" if i % 3 else "december") for i in range(n)]

    def test_two_hosts_preserve_order_without_altering_scope_or_params(self):
        calls = self._calls(remote.MAX_BATCH * 2 + 1)
        result = self.pair.batch(calls)
        self.assertEqual([item["call"] for item in result], [list(c) for c in calls])
        self.assertEqual([item["seq"] for item in result], list(range(1, len(calls) + 1)))
        self.assertEqual([item["host"] for item in result],
                         ["gpu04" if i % 3 else "gpu05" for i in range(len(calls))])
        self.assertEqual([op[0] for op in self.transfers[:4]], ["write", "write", "read", "read"])
        for host in remote.HOSTS:
            ids = [i for op in self.transfers if op[:2] == ("write", host) for i in op[2]]
            self.assertEqual(ids, sorted(set(ids)))
        self.assertEqual(self.pair.execute(*calls[0])["seq"], len(calls) + 1)
        self.assertFalse(self.pending)

    def test_empty_and_unknown(self):
        self.assertEqual(self.pair.batch([]), [])
        with self.assertRaises(ValueError):
            self.pair.batch(self._calls(65) + [("other", {}, "2025-02-01T12:00:00Z", "alpha", "all")])
        with self.assertRaises(ValueError):
            self.pair.batch([("filings/latest_report", {"portfolio": "all"}, "2025-02-01T12:00:00Z",
                              "alpha", "off_cycle")])
        self.assertFalse(self.transfers)

    def test_disordered_response_fails(self):
        response = {"host": "gpu05", "ids": [1, 1], "results": [{}, {}]}
        with patch.object(remote, "_receive", return_value=response):
            with self.assertRaises(RuntimeError):
                self.pair.batch(self._calls(1))

    def test_domain_payloads(self):
        for host, count in [("gpu04", 57), ("gpu05", 8)]:
            files = remote._payload(host)
            self.assertEqual(sum(p.endswith(".sql") for p in files), count)
            self.assertFalse(any(p.endswith((".whl", ".parquet")) for p in files))
            self.assertIn("expanded/remote_worker.py", files)
            self.assertIn("business/catalog/contract.py", files)
