"""GDSF section 5 (HPL-98-69R1), with application cache invalidation and dedup."""
import heapq
import time
from collections import Counter
from sim.unified_byte_scheduler import UnifiedByteCache


class GDSF(UnifiedByteCache):
    # The runner uses one simulator at a time per process.
    last = None

    def __init__(self, **kw):
        super().__init__(**kw)
        self.clock = 0.0
        self.heap, self.keys, self.freq = [], {}, {}
        self.counts = Counter()
        self.hit_extra_ms = 0.0
        type(self).last = self

    def _gain(self, it):
        # Same independent saving profile and request history as independent valuation.
        if it.obj_type != "resp":
            return self._independent_gain(it.obj_type)
        gain, n = self._marginal_gain_G(it.uid, it.obj_type, it.rag_chunks,
                                      is_present=it.uid in self.items, mode="independent")
        self.reval_req_total += n
        if not n:
            self.counts["cost_fallback"] += 1
            return self._independent_gain("resp")
        return gain

    def _score(self, it, freq):
        size = it.size_bytes + sum(self._chunk_size(c) for c in it.rag_chunks)
        return self.clock + freq * self._gain(it) / max(1, size)

    def _push(self, it, score):
        # generation is unique, so tuple comparisons never inspect heterogeneous uids.
        entry = (score, it.last_access_step, it.generation, it.uid)
        self.keys[it.uid] = entry
        heapq.heappush(self.heap, entry)
        if len(self.heap) > 3 * len(self.items) + 128:
            self.heap = list(self.keys.values())
            heapq.heapify(self.heap)

    def _remove_item_raw(self, uid):
        self.keys.pop(uid, None)
        self.freq.pop(uid, None)
        return super()._remove_item_raw(uid)

    def _touch(self, uid):
        it = self.items[uid]
        assert not (it.suspended or it.known_stale)
        self.freq[uid] += 1
        self._push(it, self._score(it, self.freq[uid]))
        self.counts["hits_" + it.obj_type] += 1

    def _charge_hit(self, start):
        dt = (time.perf_counter() - start) * 1000
        self.hit_extra_ms += dt
        self.mgmt_overhead_ms_total += dt

    def record_access_hit(self, uid, ts_s):
        super().record_access_hit(uid, ts_s)
        t = time.perf_counter()
        if uid in self.items:
            self._touch(uid)
        self._charge_hit(t)

    def record_rag_chunk_hit(self, req_chunks, bundle_key, ts_s):
        super().record_rag_chunk_hit(req_chunks, bundle_key, ts_s)
        t = time.perf_counter()
        ids = {("rag", k) for c in req_chunks for k in self._inv_chunk.get(c, ())}
        if ("rag", bundle_key) in self.items:
            ids.add(("rag", bundle_key))
        for uid in ids:
            self._touch(uid)
        self._charge_hit(t)

    def on_update_event(self, event_id, doc_id, changed_chunks, ts_s):
        info = super().on_update_event(event_id, doc_id, changed_chunks, ts_s)
        # Same suspended-first eligibility as the simulator's LRU. No aging on expiry.
        if info["pending_resp"]:
            start = time.perf_counter()
            for it in self.items.values():
                if (it.suspended or it.known_stale) and self.keys[it.uid][0] >= 0:
                    self._push(it, -1.0)
            self.mgmt_overhead_ms_total += (time.perf_counter()-start)*1000
        return info

    def admit_or_replace(self, new_item, now_s):
        t = time.perf_counter()
        try:
            return self._admit(new_item, now_s)
        finally:
            self.mgmt_overhead_ms_total += (time.perf_counter()-t)*1000

    def _admit(self, it, now_s):
        self.trial_admissions_total += 1
        uid = it.uid
        if uid in self.items:
            old = self.items[uid]
            self._step += 1
            old.last_access_step, old.last_access_ts_s = self._step, now_s
            if old.suspended or old.known_stale:
                self.freq[uid] = 1
            old.suspended = old.known_stale = False
            if it.resp_entry is not None:
                old.resp_entry = it.resp_entry
                self.resp_pool[it.key] = it.resp_entry
            self._push(old, self._score(old, self.freq[uid]))
            self.counts["refreshes"] += 1
            self._assert_budget()
            return True
        inc = self.incremental_bytes(uid, it.obj_type, it.size_bytes, it.rag_chunks)
        if inc > self.budget_bytes:
            self.counts["oversize"] += 1
            return False
        score = self._score(it, 1)  # insert conceptually BEFORE selecting the victim set
        need = self.total_bytes + inc - self.budget_bytes
        selected, lost_refs = [], Counter()
        while need > 0:
            while self.heap and self.keys.get(self.heap[0][-1]) is not self.heap[0]:
                heapq.heappop(self.heap)
            assert self.heap
            if score < self.heap[0][0]:  # on ties the oldest resident is evicted first
                for entry in selected:
                    heapq.heappush(self.heap, entry)
                self.trial_rollbacks_total += 1
                self.counts["reject_after_selection"] += bool(selected)
                return False
            e = heapq.heappop(self.heap)
            selected.append(e)
            self.eviction_steps_total += 1
            victim = self.items[e[-1]]
            need -= victim.size_bytes
            for c in victim.rag_chunks:
                lost_refs[c] += 1
                if lost_refs[c] == self.chunk_ref_count[c] and c not in it.rag_chunks:
                    need -= self._chunk_size(c)
        for entry in selected:
            removed = self._remove_item_raw(entry[-1])
            assert removed is not None
            if entry[0] >= 0:
                assert self.clock <= entry[0] <= score
                self.clock = entry[0]
            else:
                self.counts["suspended_evictions"] += 1
        self.committed_eviction_steps_total += len(selected)
        self._step += 1
        it.last_access_step, it.last_access_ts_s = self._step, now_s
        self._add_item_raw(it)
        self.freq[uid] = 1
        self._push(it, score)
        self._assert_budget()
        return True

    @classmethod
    def audit(cls):
        c = cls.last
        assert c.keys.keys() == c.freq.keys() == c.items.keys()
        assert all(k[0] >= c.clock or c.items[u].suspended for u, k in c.keys.items())
        assert sum(c.pool_bytes.values()) == c.total_bytes <= c.budget_bytes
        cls.last = None
        return dict(c.counts, final_clock=c.clock, hit_extra_ms=c.hit_extra_ms)


class GDSFCover(GDSF):
    """Sensitivity only. Credit an exact bundle or a deterministic greedy cover."""
    def record_rag_chunk_hit(self, req_chunks, bundle_key, ts_s):
        UnifiedByteCache.record_rag_chunk_hit(self, req_chunks, bundle_key, ts_s)
        t = time.perf_counter()
        exact = ("rag", bundle_key)
        if exact in self.items:
            assert req_chunks == self.items[exact].rag_chunks
            self._touch(exact)
        else:
            remaining = set(req_chunks)
            while remaining:
                ids = {("rag", k) for c in remaining for k in self._inv_chunk.get(c, ())}
                chosen = max((self.items[uid] for uid in ids),
                             key=lambda it: (len(remaining & it.rag_chunks), -it.generation))
                assert remaining & chosen.rag_chunks
                self._touch(chosen.uid)
                remaining.difference_update(chosen.rag_chunks)
        self._charge_hit(t)
