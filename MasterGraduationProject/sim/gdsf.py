"""GDSF section 5 (HPL-98-69R1), with application cache invalidation and dedup."""
import statistics
import heapq
import time
from collections import Counter
from .unified_byte_scheduler import UnifiedByteCache
from .c4_queue_and_runner import load_act_empirical_records


def tool_means(records):
    return {k: statistics.fmean(float(x["c1_e2e_ms"]) for x in records
                                if k == "all" or x["difficulty"] == k)
            for k in ("all", "single_table", "join", "nested_agg")}


class GDSF(UnifiedByteCache):
    """Shared implementation for fixed and unified pools, including cost ablations."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.fixed = self.policy == "fixed_gdsf_avoided"
        if self.fixed and (set(self.fixed_pool_quotas) != set(self.pool_bytes)
                           or min(self.fixed_pool_quotas.values()) < 0
                           or sum(self.fixed_pool_quotas.values()) != self.budget_bytes):
            raise ValueError("Invalid fixed quotas")
        self.mode = self.policy.split("_")[-1]
        self.means = tool_means(load_act_empirical_records())
        pools = self.fixed_pool_quotas if self.fixed else ("all",)
        self.clocks = dict.fromkeys(pools, 0.)
        self.heaps = {k: [] for k in pools}
        self.keys, self.freq = {}, {}
        self.counts = Counter()
        self.hit_extra_ms = 0.0

    def _pool(self, it):
        return it.obj_type if self.fixed else "all"

    def _assert_budget(self):
        super()._assert_budget()
        if sum(self.pool_bytes.values()) != self.total_bytes:
            raise AssertionError("Inconsistent byte accounting")
        if self.fixed:
            for k, cap in self.fixed_pool_quotas.items():
                if self.pool_bytes[k] > cap:
                    raise AssertionError(f"{k} exceeded quota")

    def _gain(self, it):
        # A history entry contains a calibrated median, never a realized service time.
        if it.obj_type in ("act", "resp"):
            history = self._inv_uid.get(it.uid)
            q = history[-1] if history else None
            cost = self.cost
            tool = self.means["all"]
            if q and self.mode in ("group", "avoided"):
                tool = self.means.get(q.difficulty, tool)
            if it.obj_type == "act" and self.mode in ("global", "group", "avoided"):
                return max(0., tool - cost.act_reuse_hit_ms)
            if it.obj_type == "resp" and q and self.mode in ("residual", "avoided"):
                total = cost.resp_gen_ms - cost.resp_exact_hit_ms
                if q.has_plan:
                    total += cost.plan_slot_bind_hit_ms if q.plan_uid in self.items else cost.plan_gen_ms
                if q.has_rag:
                    total += cost.rag_reuse_hit_ms if self.has_rag_complete(q.rag_chunks) else cost.rag_retrieve_ms
                if q.has_act:
                    total += cost.act_reuse_hit_ms if q.act_uid in self.items else q.act_exec_ms
                    if self.mode == "avoided" and q.act_uid not in self.items:
                        # Preserve the pilot's operation order for floating-point ties.
                        total += tool - q.act_exec_ms
                return total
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
        return self.clocks[self._pool(it)] + freq * self._gain(it) / max(1, size)

    def _push(self, it, score):
        # generation is unique, so tuple comparisons never inspect heterogeneous uids.
        entry = (score, it.last_access_step, it.generation, it.uid)
        self.keys[it.uid] = entry
        pool = self._pool(it)
        heap = self.heaps[pool]
        heapq.heappush(heap, entry)
        if len(heap) > 3 * len(self.items) + 128:
            heap[:] = [v for u, v in self.keys.items() if self._pool(self.items[u]) == pool]
            heapq.heapify(heap)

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
        pool = self._pool(it)
        heap = self.heaps[pool]
        limit = self.fixed_pool_quotas[pool] if self.fixed else self.budget_bytes
        used = self.pool_bytes[pool] if self.fixed else self.total_bytes
        if inc > limit:
            self.counts["oversize"] += 1
            return False
        score = self._score(it, 1)  # insert conceptually BEFORE selecting the victim set
        need = used + inc - limit
        selected, lost_refs = [], Counter()
        while need > 0:
            while heap and self.keys.get(heap[0][-1]) is not heap[0]:
                heapq.heappop(heap)
            # Even after removing every resident, a candidate may need more
            # than its quota because shared chunks must remain for the new bundle.
            if not heap or score < heap[0][0]:  # ties evict the oldest resident
                for entry in selected:
                    heapq.heappush(heap, entry)
                self.trial_rollbacks_total += 1
                self.counts["reject_after_selection"] += bool(selected)
                return False
            e = heapq.heappop(heap)
            selected.append(e)
            self.eviction_steps_total += 1
            victim = self.items[e[-1]]
            if self._pool(victim) != pool:
                raise AssertionError("Cross-pool victim")
            need -= victim.size_bytes
            for c in victim.rag_chunks:
                lost_refs[c] += 1
                if lost_refs[c] == self.chunk_ref_count[c] and c not in it.rag_chunks:
                    need -= self._chunk_size(c)
        for entry in selected:
            removed = self._remove_item_raw(entry[-1])
            assert removed is not None
            if entry[0] >= 0:
                assert self.clocks[pool] <= entry[0] <= score
                self.clocks[pool] = entry[0]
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

    def audit(self):
        assert self.keys.keys() == self.freq.keys() == self.items.keys()
        assert all(k[0] >= self.clocks[self._pool(self.items[u])] or self.items[u].suspended
                   for u, k in self.keys.items())
        self._assert_budget()
        return dict(self.counts, clocks=self.clocks, hit_extra_ms=self.hit_extra_ms)

    def record_rag_chunk_hit(self, req_chunks, bundle_key, ts_s):
        super().record_rag_chunk_hit(req_chunks, bundle_key, ts_s)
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
