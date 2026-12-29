"""Recompute the whole register and reject a mismatched source receipt."""
from collections import Counter
import gzip
import json
import unittest

from relations import catalog as c


class Register(unittest.TestCase):
    def test_release(self):
        actual = c.build()
        self.assertEqual(actual,json.loads(c.OUTPUT.read_bytes()))
        counts = Counter()
        for key,path in actual["paths"].items():
            self.assertEqual(path["child"],key)
            self.assertEqual(sum(path["actions"].values()),sum(path["contract_checks"].values()))
            self.assertEqual(path["authorized"],sum(path["actions"].values())-path["contract_checks"]["denied"])
            counts.update(path["contract_checks"])
        self.assertEqual({**counts,"parent_contexts":sum(counts.values())},actual["summary"])
        self.assertFalse(actual["cache_measured"])
        self.assertEqual(actual["new_requests"],0)

    def test_page_context_cannot_be_replaced(self):
        proof = json.loads(c.OUTPUT.read_bytes())["wiki_resend_checks"][0]
        n = proof["v5_row"]
        def row(name):
            with gzip.open(c.FROZEN/name) as f:
                return next(json.loads(v) for i,v in enumerate(f,1) if i==n)
        args = [row(name) for name in ("requests.jsonl.gz","bindings.jsonl.gz","dual/trace.jsonl.gz")]+[n]
        self.assertIn(c.match(*args,("resend_pages",proof)),{"executed","empty_parent","no_selected_keys"})
        for key in ("parent_sha256","id","scope_sha256","bounds","snapshot","parent","action"):
            with self.subTest(key=key),self.assertRaises(ValueError):
                c.match(*args,("resend_pages",dict(proof,**{key:"changed"})))


if __name__=="__main__":
    unittest.main()
