"""Hybrid retrieval over one active background snapshot plus the event-specific policy catalog."""
import hashlib
import json
import re
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import exp3_engine as eng
from gpu04_service import Tools, records

TOPICS = {
    "sales": {"sales_overview":"销售总览 销售金额 业绩统计", "refund_policy":"退款政策 退货率 退货规则",
              "tax_compliance":"税务合规 税额 核算", "store_policy":"门店售后 客诉处置 客单价",
              "packaging":"包材 包装 损耗"},
    "supply": {"region_sla":"大区仓配 物流 SLA 履约"},
    "ops": {"ops_overview":"运营总览 库存 数量 运营基础口径", "warehouse_rule":"仓配规则 仓库分拣",
            "warehouse_exception":"仓配异常 发货异常 运单"},
    "finance": {"audit_threshold":"审计阈值 风险政策", "audit_detail":"专项审计 审查细则",
                "finance_standard":"财务标准 营收 对账准则"},
}


def ms(start):
    return round(1000*(time.perf_counter()-start), 4)


def context(d, chunk):
    return f"[{TOPICS.get(d['domain'], {}).get(d['sub_topic'], d['sub_topic'])}] {chunk['text']}"


def item(d, ch, source):
    return {**{k: d.get(k) for k in ("doc_id","version","domain","sub_topic","region_scope","store_scope","permission")},
            "chunk_id":ch["chunk_id"], "text":ch["text"], "source":source}


class Hybrid:
    def __init__(self, model):
        self.model = model
        if model.rerank_sess is None or not model.use_onnx:
            raise RuntimeError("Both ONNX models are required")
        model.rerank_tok.enable_truncation(max_length=256)
        root = eng.DATASET_DIR
        corpus = root/"knowledge/scale/docs_scale_100k.jsonl"
        npz = root/"embeddings/scale/chunk_embeddings_100k.npz"
        for path, digest in [(corpus, "58dec2e74e0872deb8f01dfae64da86ace40302b92aa176f6d63109e2f7ae793"),
                             (npz, "78a8240abf389f2025f99b2dec80405cb7dea04afd713f99280556fb1e08d546")]:
            with path.open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() != digest:
                    raise RuntimeError(f"Changed asset {path.name}")
        with np.load(npz, allow_pickle=False) as data:
            self.vectors = data["embeddings"]
            self.total = len(self.vectors)
            mapping = {str(k):i for i,k in enumerate(data["chunk_keys"])}
            levels = data["permissions"]
        if len(mapping)!=self.total:
            raise ValueError("Duplicate embedding keys")
        anchors = {domain: np.array([model._encode(q) for q in topics.values()])
                   for domain,topics in TOPICS.items()}
        groups = defaultdict(list)
        self.items = {}
        self.terms = {}
        self.length = {}
        self.ids = set()
        for d in records(corpus):
            if d["version"] != 1:
                continue
            doc = d["doc_id"]
            if doc in self.ids or d["permission"] not in eng.PRIV_MAP:
                raise ValueError("Duplicate or invalid document")
            self.ids.add(doc)
            indices = [mapping[f"{doc}@v1::{ch['chunk_id']}"] for ch in d["chunks"]]
            domain = d["domain"]
            # Imputed topics are retrieval facets, never access grants.
            if domain in anchors:
                scores = anchors[domain] @ self.vectors[indices].mean(axis=0)
                topic = list(TOPICS[domain])[int(scores.argmax())]
            else:
                topic = "metadata"
            region = re.search(r"\bRG\d{2}\b", d["chunks"][0]["text"])
            # Synthetic store facet only for unscoped historical store material.
            store = str(101 + int(hashlib.sha256(doc.encode()).hexdigest()[:8],16)%5)
            d.update(sub_topic=topic, region_scope=region[0] if region else "ALL",
                     store_scope=store if topic=="store_policy" else "ALL")
            key = (domain,topic,d["region_scope"],d["store_scope"],d["permission"])
            for i,ch in zip(indices,d["chunks"]):
                if levels[i] != d["permission"]:
                    raise ValueError("Permission metadata mismatch")
                self.items[i] = item(d,ch,"reference")
                groups[key].append(i)
                tokens = eng.tokenize_bm25(ch["text"])
                self.terms[i] = Counter(tokens)
                self.length[i] = len(tokens)
        self.groups = [(dict(zip(("domain","sub_topic","region_scope","store_scope","permission"),k)),v)
                       for k,v in groups.items()]
        if len(self.items)!=90910:
            raise ValueError("Unexpected active background size")
        self.revision = eng.sha256_json([hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), self.total])

    def retrieve(self, *, docs_store, query_text, rag_filters, top_k):
        start = time.perf_counter()
        match = self.model.matches_filter
        active = [i for m,ids in self.groups if match(m,rag_filters) for i in ids]
        fresh = [(item(d,ch,"current"),context(d,ch)) for d in docs_store
                 if match(d,rag_filters) for ch in d["chunks"]]
        timings = {"prefilter":ms(start)}
        q = eng.tokenize_bm25(query_text)
        qv = self.model._encode(query_text)
        pool = []
        # Fuse separately for current policy and background reference collections.
        # Neither the event's expected hits nor its answers are available here.
        for source, indices in (("current",list(range(len(fresh)))), ("reference",active)):
            if not indices:
                continue
            tick = time.perf_counter()
            if source == "current":
                texts = [t for _,t in fresh]
                terms = [Counter(eng.tokenize_bm25(t)) for t in texts]
                length = np.array([sum(tf.values()) for tf in terms])
                vec = np.stack([self.model._encode(t) for t in texts])
            else:
                terms = [self.terms[i] for i in indices]
                length = np.array([self.length[i] for i in indices])
                vec = self.vectors[indices]
            score = np.zeros(len(indices))
            norm = 1.5*(.25+.75*length/max(1,length.mean()))
            for term,count in Counter(q).items():
                tf = np.fromiter((x.get(term,0) for x in terms),dtype=np.float64)
                idf = np.log((len(tf)+1)/(np.count_nonzero(tf)+.5))
                score += count*idf*(2.5*tf)/(tf+norm)
            similarity = vec @ qv
            fused = Counter()
            for scores in (score,similarity):
                for rank,j in enumerate(np.argsort(-scores,kind="stable")[:30],1):
                    fused[int(j)] += 1/(60+rank)
            # Keep room for both document sources in the cross-encoder batch.
            for j,_ in fused.most_common(6 if source=="current" else 12):
                i = indices[j]
                if source == "current":
                    pool.append(fresh[i])
                else:
                    x = self.items[i]
                    pool.append((x,"[背景参考] "+x["text"]))
            timings[source+"_recall"] = ms(tick)
        tick = time.perf_counter()
        chosen = []
        if pool:
            enc = self.model.rerank_tok.encode_batch([(query_text,t) for _,t in pool])
            inputs = {"input_ids":np.array([x.ids for x in enc],dtype=np.int64),
                      "attention_mask":np.array([x.attention_mask for x in enc],dtype=np.int64)}
            scores = self.model.rerank_sess.run(None,inputs)[0].reshape(-1)
            per_doc = Counter()
            order = np.argsort(-scores,kind="stable").tolist()
            # Preserve source diversity. Current effective policy competes
            # within a quarter of the slots, then fill by global relevance.
            # No per-event identities or evaluation labels enter this rule.
            primary = [i for i in order if pool[i][0]["source"]=="current"][:max(1,top_k//4)]
            for idx in primary + [i for i in order if i not in primary]:
                row = pool[idx][0]
                if per_doc[row["doc_id"]] >= 2:
                    continue
                chosen.append(row)
                per_doc[row["doc_id"]] += 1
                if len(chosen)>=top_k:
                    break
        timings.update(rerank=ms(tick),total=ms(start))
        return dict(items=chosen,doc_ids=sorted({x["doc_id"] for x in chosen}),
                    content_hash=eng.sha256_json(chosen),timings_ms=timings,
                    candidates=dict(background=len(active),current=len(fresh),reranked=len(pool)))


class ScaleTools(Tools):
    def __init__(self):
        super().__init__()
        self.hybrid = Hybrid(self.engine.retriever)
        self.engine.retriever = self.hybrid

    def dispatch(self, name, params):
        if name=="health":
            return {**super().dispatch(name,params), "backend":"gpu04-scale",
                    "revision":self.hybrid.revision, "background":len(self.hybrid.items),
                    "indexed":self.hybrid.total, "rerank":True}
        if name=="references":
            return sorted(self.hybrid.ids)
        return super().dispatch(name,params)
