"""Isolated priority-only pilot. Run as a module from the project root."""
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from heapq import heappop, heappush
from pathlib import Path
from unittest.mock import patch
import gzip
import math
import os
import sys

from sim import gdsf, unified_byte_scheduler as scheduler
from sim.run_adaptive_gdsf import (DEFAULT, CASES, EXP1, TEST_STREAMS, DatasetBundle, V12_DIR,
    digest, gate, inventory, now, read, run_v5_byte_simulation, write_json, write_trace)
from sim.audit_adaptive_gdsf import FULL, manifest

HERE = Path(__file__).resolve().parent


def check():
    lock = read(DEFAULT / "lock.json")
    assert lock["inputs"] == inventory()
    assert lock["reuse"] == read(EXP1 / "lock.json")["policies"]["adaptive"]
    assert manifest(DEFAULT) == (DEFAULT / "SHA256SUMS").read_text(encoding="utf8")
    assert lock["hash_seed"] == os.environ["PYTHONHASHSEED"] == "0"
    return lock


def variant(policy, event_fields, records):
    # Keep the per-domain clocks synchronized using only notifications that have arrived.
    counts = Counter()

    class Events(scheduler.DeterministicEventQueue):
        def pop(self):
            event = super().pop()
            payload = event[-1]
            if payload[0] == "UPD":
                obs = scheduler.OnlineViewGuard("update_events", payload[1], event_fields)
                counts[obs["domain"]] += 1
            return event

    class Priority(gdsf.GDSF):
        def __init__(self, **kw):
            super().__init__(**kw)
            assert self.policy == FULL and not self.fixed
            self.by_domain = defaultdict(list)
            self.pressure_time = None
            self.admitting = None

        def promote(self, now_s):
            for d, heap in self.by_domain.items():
                cutoff = policy.window(d, now_s, counts[d])[1]
                while heap and heap[0][0] < cutoff:  # equality remains eligible
                    stamp, seq, uid = heappop(heap)
                    item = self.items.get(uid)
                    if item is None or item.resp_entry.store_seq != seq:
                        continue  # removed or refreshed
                    if item.suspended or item.known_stale:
                        continue
                    assert item.resp_entry.reuse_stamp == stamp
                    self._push(item, -1.)  # same class as suspended, no clock advance
                    self.counts["age_marked"] += 1
            self.pressure_time = now_s

        def _admit(self, it, now_s):
            need = (it.uid not in self.items and self.total_bytes +
                    self.incremental_bytes(it.uid, it.obj_type, it.size_bytes, it.rag_chunks)
                    > self.budget_bytes)
            if need:
                self.promote(now_s)
                self.admitting = it.obj_type
            result = super()._admit(it, now_s)
            self.admitting = None
            if result and it.obj_type == "resp":
                entry = it.resp_entry
                heappush(self.by_domain[entry.domain], (entry.reuse_stamp, entry.store_seq, it.uid))
            return result

        def _remove_item_raw(self, uid):
            if self.admitting is not None:
                item = self.items[uid]
                if self.keys[uid][0] < 0 and not (item.suspended or item.known_stale):
                    e = item.resp_entry
                    assert e.reuse_stamp < policy.window(e.domain, self.pressure_time, counts[e.domain])[1]
                    records.append((self.pressure_time, e.req_id, e.domain, counts[e.domain],
                                    item.size_bytes, self.admitting))
            return super()._remove_item_raw(uid)

        def audit(self):
            assert sum(counts.values()) == 200
            assert self.keys.keys() == self.freq.keys() == self.items.keys()
            for uid, key in self.keys.items():
                item = self.items[uid]
                if key[0] < self.clocks["all"] and not item.suspended:
                    e = item.resp_entry
                    assert key[0] == -1 and e.reuse_stamp < policy.window(
                        e.domain, self.pressure_time, counts[e.domain])[1]
            self._assert_budget()
            out = dict(self.counts, clocks=self.clocks, hit_extra_ms=self.hit_extra_ms)
            out["age_evicted"] = len(records)
            out["suspended_evictions"] = out.get("suspended_evictions", 0) - len(records)
            assert out["suspended_evictions"] >= 0
            return out
    return Events, Priority


def stream_job(job):
    dest, stream = job
    lock = read(DEFAULT / "lock.json")
    policy = gate(read(EXP1 / "lock.json"))
    bundle = DatasetBundle(V12_DIR)
    order = [r["req_id"] for r in bundle.get_stream(stream)]
    assert len(order) == 15000
    for case in CASES:
        name = f"{stream}_{FULL}"
        out = dest / case / name
        opts = dict(stream_name=stream, policy=FULL, budget_lock=lock["budgets"][case],
                    model_slot="gemma-4-26b-a4b", rag_mode="gpu_100k", act_mode="prod_c1",
                    seed=42, d_slo_ms=lock["slo"], enable_shadow_audit=False, reuse_policy=policy)
        # Compare every column of the unchanged replay before applying the local subclass.
        t, stages = [], {}
        run_v5_byte_simulation(bundle, **opts, outcomes=t, call_trace=stages)
        ref = DEFAULT / case / (name + ".csv.gz")
        copy = out.with_suffix(".baseline.csv.gz")
        write_trace(copy, t, order, stages)
        assert gzip.decompress(ref.read_bytes()) == gzip.decompress(copy.read_bytes())
        print("BASELINE MATCH", case, stream, len(t), flush=True)
        start = now()
        trace, stages, records = [], {}, []
        events, priority = variant(policy, bundle.whitelists["update_events"], records)
        with patch.object(gdsf, "GDSF", priority), patch.object(scheduler, "DeterministicEventQueue", events):
            r = run_v5_byte_simulation(bundle, **opts, outcomes=trace, call_trace=stages)
        write_trace(out.with_suffix(".csv.gz"), trace, order, stages)
        r.update(start=start, end=now(), seed=42, updates=200, slo_ms=lock["slo"],
                 case=case, reuse=lock["reuse"], shadow_enabled=False,
                 fg_sum_ms=math.fsum(t[-1] for t in trace), unsafe=sum(t[3] for t in trace),
                 stale=sum(t[4] for t in trace), correct=sum(t[5] for t in trace),
                 baseline_sha256=digest(ref), variant="age_priority_only")
        write_json(out.with_suffix(".json"), r)
        write_json(out.with_suffix(".victims.json"), records)
        print("PRIORITY", case, stream, len(records), "evicted", r["fg_mean_ms"], r["unsafe"],
              15000-len(stages)-r["unsafe"], flush=True)


if __name__ == "__main__":
    assert __debug__
    lock = check()
    dest = HERE / "runs" / sys.argv[1]
    assert dest.parent == HERE / "runs" and dest.name.isalnum()
    dest.mkdir(parents=True, exist_ok=False)
    for case in CASES:
        (dest / case).mkdir()
    write_json(dest / "pilot.json", dict(start=now(), runner=digest(Path(__file__)),
               lock=digest(DEFAULT/"lock.json"), baseline_manifest=digest(DEFAULT/"SHA256SUMS"),
               primary=CASES[0], secondary=CASES[1], streams=TEST_STREAMS, strategy=FULL,
               goal="unsafe <= baseline; mean foreground lower; safe reuse higher",
               variant="age beyond gate budget gets same priority as suspended under pressure only"))
    with ProcessPoolExecutor(3) as pool:
        list(pool.map(stream_job, [(dest, s) for s in TEST_STREAMS]))
    assert lock == check()
    print("RUN COMPLETE", now())
