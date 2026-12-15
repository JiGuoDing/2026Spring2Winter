"""Read-only pilot using the existing CPU pipeline. Run from the project root with python -B."""
import csv
import hashlib
import json
import os
from pathlib import Path
import sys
from time import perf_counter

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "dataset/costs"))
import rag_pipeline as rag

HERE = Path(__file__).resolve().parent
REV = "6f5ff65298512715a1e669753bc754d2bc8f367b"
DEPTH = 30
WIDTH = 12
TAU = 0.5


class Snapshot:
    """Use the existing local HF snapshot without copying or altering model files."""
    def __truediv__(self, name):
        base = Path(os.getenv("HF_HOME", Path.home() / ".cache/huggingface"))
        repo = base / "hub/models--onnx-community--bge-reranker-v2-m3-ONNX/snapshots" / REV
        if name.endswith(".onnx"):
            return repo / "onnx" / name
        return repo / name


def pairs(pipe):
    last = {}
    for req in sorted(pipe.ds.reqs, key=lambda r: (r["timestamp"], r["req_id"])):
        if "rag" not in req["obj_types"]:
            continue
        key = (req["query_text"], req["permission"], req["domain"])
        old = last.get(key)
        last[key] = req
        if old and any(old["timestamp"] < u["timestamp"] <= req["timestamp"] for u in pipe.ds.updates):
            yield old, req


def ids(items):
    return tuple(i for i, score in items)


def recall(pipe, query, vec, active):
    dense = pipe.dense_search(vec, active[0], DEPTH)
    sparse = pipe.bm25_search(query, active[1], DEPTH)
    fused = pipe.rrf_fuse(sparse, dense, top_k=WIDTH)
    return sparse, dense, ids(fused)


def guarded(pipe, query, vec, previous, active, added, removed, edge_gap=None):
    # Precondition: fixed scoring/index statistics, immutable version-specific chunk IDs.
    sparse, dense, fused = previous
    if not added and not removed:
        return previous, "unchanged"
    if len(added) + len(removed) > 256:
        return recall(pipe, query, vec, active), "bulk"
    if len(sparse) != DEPTH or len(dense) != DEPTH:
        return recall(pipe, query, vec, active), "short"
    if removed.intersection(ids(sparse) + ids(dense)):
        return recall(pipe, query, vec, active), "removed"
    if edge_gap is not None and edge_gap <= 1e-5:
        return recall(pipe, query, vec, active), "edge"
    # Dense argpartition can reorder old ties. Stay conservative near numerical ties.
    if any(a[1] - b[1] <= 1e-5 for a, b in zip(dense, dense[1:])):
        return recall(pipe, query, vec, active), "tie"
    if added:
        s_new = pipe.bm25_search(query, added, DEPTH)
        d_new = pipe.dense_search(vec, np.array(sorted(added), dtype=np.int32), DEPTH)
        if (s_new and s_new[0][1] >= sparse[-1][1]) or d_new[0][1] >= dense[-1][1] - 1e-5:
            return recall(pipe, query, vec, active), "boundary"
    return previous, "stable"


def active_at(pipe, r):
    return pipe._active_indices(r["timestamp"], rag.labels_build.PRIV[r["permission"]])


def ms(start):
    return (perf_counter() - start) * 1000


def save_row(f, writer, row):
    if writer is None:
        writer = csv.DictWriter(f, fieldnames=row.keys())
        writer.writeheader()
    writer.writerow(row)
    f.flush()
    return writer


def dense_with_gap(pipe, vec, active):
    # CPU dense_search, retaining the same partition and tie order. Read the best
    # excluded score from the other side of that partition without a second GEMV.
    scores = pipe.embeddings[active] @ vec
    assert len(scores) > DEPTH
    partition = np.argpartition(scores, -DEPTH)
    part = partition[-DEPTH:]
    top = part[np.argsort(scores[part])[::-1]]
    dense = [(int(active[i]), float(scores[i])) for i in top]
    start = perf_counter()
    gap = dense[-1][1] - float(np.max(scores[partition[:-DEPTH]]))
    return dense, gap, ms(start)


def scan(path, check_edge=False, integrated=False):
    pipe = rag.ModernRAGPipeline(load_reranker=False)
    queries = {}
    writer = None
    with path.open("x", encoding="utf-8", newline="") as f:
        for n, (old, new) in enumerate(pairs(pipe)):
            query = new["query_text"]
            if query not in queries:
                queries[query] = pipe.encode_query(query)
            vec = queries[query]
            before = active_at(pipe, old)
            edge_gap = None
            if integrated:
                dense, edge_gap, extra_ms = dense_with_gap(pipe, vec, before[0])
                sparse = pipe.bm25_search(query, before[1], DEPTH)
                first = sparse, dense, ids(pipe.rrf_fuse(sparse, dense, top_k=WIDTH))
                assert first == recall(pipe, query, vec, before)
            else:
                first = recall(pipe, query, vec, before)
            if check_edge and not integrated:
                # Audit the original dense boundary without changing the production Top-30.
                init = perf_counter()
                extra = pipe.dense_search(vec, before[0], DEPTH + 1)
                edge_gap = extra[DEPTH - 1][1] - extra[DEPTH][1]
                extra_ms = ms(init)
            after = active_at(pipe, new)
            # Both methods reuse the same query vector and filtered catalog.
            # Include the set difference in the incremental time, even on fallback.
            for mode in (["full","guard"] if n % 2 else ["guard","full"]):
                start = perf_counter()
                if mode == "full":
                    truth = recall(pipe, query, vec, after)
                    full_ms = ms(start)
                else:
                    added = after[1] - before[1]
                    removed = before[1] - after[1]
                    predicted, reason = guarded(pipe, query, vec, first, after, added, removed, edge_gap)
                    guard_ms = ms(start)
            overlap = len(set(first[2]) & set(truth[2]))
            row = dict(old=old["req_id"], new=new["req_id"], added=len(added), removed=len(removed),
                       decision=reason, same_bm25=ids(first[0]) == ids(truth[0]),
                       same_dense=ids(first[1]) == ids(truth[1]), same_fused=first[2] == truth[2],
                       overlap=overlap, correct_recall=all(ids(predicted[i]) == ids(truth[i]) for i in [0,1]),
                       correct_fused=predicted[2] == truth[2],
                       recall_ms=round(full_ms,5), guard_ms=round(guard_ms,5))
            if check_edge or integrated:
                row.update(edge_gap=edge_gap, extra_init_ms=round(extra_ms, 5))
            if integrated:
                row.update(old_fused_removed=len(set(first[2]) & removed),
                           added_in_fused=len(set(truth[2]) & added),
                           changed_list=first[2] != truth[2])
            writer = save_row(f, writer, row)
            if n % 200 == 0:
                print("scan", n, flush=True)
    print("scan done", n+1, flush=True)


def stratum(row):
    if row["decision"] == "bulk":
        return "bulk"
    if row["decision"] == "stable":
        return "stable"
    if row["same_fused"] == "True":
        return "recheck"
    return "partial"


def selected(path):
    with path.open(encoding="utf8") as f:
        rows = list(csv.DictReader(f))
    for group, size in (("stable", 5), ("recheck", 5), ("partial", 8), ("bulk", 3)):
        candidates = [r for r in rows if stratum(r) == group]
        def sample_key(r):
            return hashlib.sha256((r["old"] + "/" + r["new"]).encode()).hexdigest()
        for r in sorted(candidates, key=sample_key)[:size]:
            yield group, r


class RecordingPipeline(rag.ModernRAGPipeline):
    def rrf_fuse(self, sparse, dense, k_rrf=60, top_k=WIDTH):
        fused = super().rrf_fuse(sparse, dense, k_rrf, top_k)
        self.last_recall = sparse, dense, ids(fused)
        return fused

    def rerank(self, query_text, cand_indices):
        self.last_scores = super().rerank(query_text, cand_indices)
        return self.last_scores

    def unpack(self, scores):
        # Mirror retrieve's cap, threshold and final packing, using unrounded logits.
        counts = {}
        items = []
        for i, score in scores:
            doc = self.doc_ids[i]
            if counts.get(doc, 0) >= 2:
                continue
            if len(items) >= 3 and score < TAU:
                break
            counts[doc] = counts.get(doc, 0) + 1
            items.append(dict(doc_id=doc, chunk_id=self.chunk_ids[i], version=int(self.versions[i]),
                              text=self.raw_texts[i], score=round(score, 6)))
            if len(items) == 8:
                break
        return rag.sides_repack(items)[0]


def package(items):
    return [(i["doc_id"], i["chunk_id"], i["version"], i["text"]) for i in items]


def timed(path, output, inspect_survivors=False):
    rag.RERANK_CACHE = Snapshot()
    pipe = RecordingPipeline(threads=4)
    reqs = {r["req_id"]: r for r in pipe.ds.reqs}
    # Warm up both ONNX sessions and code paths.
    pipe.retrieve(pipe.ds.reqs[0], tau_rerank=TAU, rerank_top_k=WIDTH)
    if inspect_survivors:
        with path.open(encoding="utf8") as f:
            cases = [("survivors", row) for row in csv.DictReader(f)
                     if row["old_fused_removed"] == "0" and row["same_fused"] == "False"]
    else:
        cases = list(selected(path))
    completed = []
    if output.exists():
        with output.open(encoding="utf8") as previous_file:
            completed = list(csv.DictReader(previous_file))
        assert [(r["old"], r["new"]) for r in completed] == [
            (r["old"], r["new"]) for _, r in cases[:len(completed)]
        ]
    with output.open("a", encoding="utf8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=completed[0].keys()) if completed else None
        for n, (group, row) in enumerate(cases):
            if n < len(completed):
                continue
            old, req = reqs[row["old"]], reqs[row["new"]]
            query = req["query_text"]
            before = active_at(pipe,old)
            first = pipe.retrieve(old, tau_rerank=TAU, rerank_top_k=WIDTH)["items"]
            previous, old_scores = pipe.last_recall, dict(pipe.last_scores)
            vec = pipe.encode_query(query)
            for mode in (["full", "guard"] if n % 2 else ["guard", "full"]):
                pipe._active_cache.clear()
                start = perf_counter()
                if mode == "full":
                    result = pipe.retrieve(req, tau_rerank=TAU, rerank_top_k=WIDTH)
                    full_ms = ms(start)
                    truth = result["items"]
                    ref_candidates, ref_scores = pipe.last_recall[2], dict(pipe.last_scores)
                else:
                    after = active_at(pipe, req)
                    now, reason = guarded(pipe, query, vec, previous, after,
                                          after[1] - before[1], before[1] - after[1])
                    reuse = now[2] == previous[2]
                    if reuse:
                        safe = first
                    else:
                        safe = pipe.unpack(pipe.rerank(query, list(now[2])))
                    safe_ms = ms(start)
            # Diagnostic only. Rerank only the new inputs and merge with old scores.
            changed = [i for i in now[2] if i not in old_scores]
            start = perf_counter()
            patched = old_scores.copy()
            if changed:
                patched.update(pipe.rerank(query, changed))
            merged = sorted([(i, patched[i]) for i in now[2]], key=lambda t: -t[1])
            patch_items = pipe.unpack(merged)
            patch_stage_ms = ms(start)
            record = dict(group=group, old=old["req_id"], new=req["req_id"], decision=reason,
                          reuse=reuse, n_new=len(changed), same_candidates=now[2] == ref_candidates,
                          correct_ordered_pack=package(safe)==package(truth), exact_scores=safe==truth,
                          patched_correct=package(patch_items)==package(truth),
                          patched_set_correct=set(package(patch_items))==set(package(truth)),
                          max_score_diff=round(max(abs(ref_scores[i]-patched[i]) for i in ref_candidates),7),
                          full_ms=round(full_ms,4), safe_ms=round(safe_ms,4),
                          rerank_reference_ms=result["timings_ms"]["rerank"],
                          patch_stage_ms=round(patch_stage_ms,4))
            if inspect_survivors:
                record.update(added_in_fused=row["added_in_fused"],
                              same_previous_pack=package(first) == package(truth),
                              same_previous_set=set(package(first)) == set(package(truth)),
                              same_previous_scores=first == truth,
                              old_pack="|".join(f"{i['chunk_id']}@{i['version']}" for i in first),
                              new_pack="|".join(f"{i['chunk_id']}@{i['version']}" for i in truth))
            writer = save_row(f, writer, record)
            print(n+1,group,record["correct_ordered_pack"],record["patched_correct"],flush=True)


def diagnose(path, output):
    """Replay the first changed-set mismatch. Keep candidates fixed and vary batch composition."""
    with path.open(encoding="utf8") as f:
        case = next(r for r in csv.DictReader(f) if r["patched_set_correct"] == "False")
    rag.RERANK_CACHE = Snapshot()
    pipe = RecordingPipeline(threads=4)
    reqs = {r["req_id"]: r for r in pipe.ds.reqs}
    old, new = reqs[case["old"]], reqs[case["new"]]
    query = new["query_text"]
    pipe.retrieve(old, tau_rerank=TAU, rerank_top_k=WIDTH)
    old_scores = dict(pipe.last_scores)
    result = pipe.retrieve(new, tau_rerank=TAU, rerank_top_k=WIDTH)
    candidates = list(pipe.last_recall[2])
    reference = dict(pipe.last_scores)
    repeated = dict(pipe.rerank(query, candidates))
    single_scores = {i: pipe.rerank(query, [i])[0][1] for i in candidates}
    merged = {i: old_scores.get(i, single_scores[i]) for i in candidates}
    merged_pack = pipe.unpack(sorted(merged.items(), key=lambda pair: -pair[1]))
    def pack_ids(items):
        return [[r["chunk_id"],r["version"]] for r in items]
    data = dict(old=case["old"], new=case["new"], full=pack_ids(result["items"]),
                patched=pack_ids(merged_pack), candidates=[
                    dict(key=pipe.chunk_keys[i], previous=old_scores.get(i), full=reference[i],
                         repeated=repeated[i], single=single_scores[i]) for i in candidates])
    with output.open("x", encoding="utf8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["scan", "edge", "integrated", "width20", "timed", "survivors", "diagnose"])
    parser.add_argument("--out",type=Path,default=HERE)
    options = parser.parse_args()
    options.out.mkdir(exist_ok=True,parents=True)
    if options.action == "scan":
        scan(options.out / "recall.csv")
    elif options.action == "edge":
        scan(options.out / "edge.csv", check_edge=True)
    elif options.action == "integrated":
        scan(options.out / "integrated.csv", integrated=True)
    elif options.action == "width20":
        # Historical CPU cost table used 20 inputs. Check candidate stability only.
        WIDTH = 20
        scan(options.out / "width20.csv", integrated=True)
    elif options.action == "timed":
        timed(options.out / "recall.csv",options.out / "paired.csv")
    elif options.action == "survivors":
        timed(options.out / "integrated.csv", options.out / "survivors.csv", inspect_survivors=True)
    else:
        diagnose(options.out / "paired.csv", options.out / "diagnostic.json")
