"""Fractional frequency updates, with all other GDSF logic inherited unchanged."""
import math
import time
from collections import defaultdict
from gdsf import GDSF, UnifiedByteCache


class SharedCredit(GDSF):
    def weights(self, req_chunks):
        parts = defaultdict(list)
        for c in req_chunks:
            providers = self._inv_chunk[c]
            assert len(providers) == self.chunk_ref_count[c] > 0
            share = 1.0 / (len(req_chunks) * len(providers))
            for key in providers:
                parts[("rag", key)].append(share)
        return {uid: math.fsum(values) for uid, values in parts.items()}

    def record_rag_chunk_hit(self, req_chunks, bundle_key, ts_s):
        # Preserve the common simulator's last-access updates, bypass all-credit _touch.
        UnifiedByteCache.record_rag_chunk_hit(self, req_chunks, bundle_key, ts_s)
        t = time.perf_counter()
        weights = self.weights(req_chunks)
        for uid, w in weights.items():
            it = self.items[uid]
            assert 0 < w <= 1 + 1e-12 and not (it.suspended or it.known_stale)
            self.freq[uid] += w
            self._push(it, self._score(it, self.freq[uid]))
        self._charge_hit(t)
        # Verification counters are not part of policy execution or charged time.
        total = math.fsum(weights.values())
        error = abs(total - 1)
        assert error <= 1e-12
        self.counts["max_sum_error"] = max(error, self.counts["max_sum_error"])
        self.counts["rag_hits"] += 1
        self.counts["hits_rag"] += len(weights)
        self.counts["rag_credit"] += total
        self.counts["multi_provider_hits"] += len(weights)>1
        self.counts["largest_credit_sum"] += max(weights.values())


class EqualCredit(SharedCredit):
    """Diagnostic ablation: one unit divided equally among distinct related bundles."""
    def weights(self, req_chunks):
        ids = {("rag", k) for c in req_chunks for k in self._inv_chunk[c]}
        return dict.fromkeys(ids, 1.0/len(ids))
