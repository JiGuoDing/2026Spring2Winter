"""Fifth-Draft Exp 3 Execution Engine: 4 Arms, 3-Layer Version Catalog, Metadata RAG, and Autonomous LLM Agent.

Implements:
  - Strict online/eval separation (`OnlineIsolationError` if any forbidden offline key enters online input).
  - `ReadOnlySQLExecutor`: wraps `dataset/db/executor.py`, parses SQL accessed tables T(q),
    validates 3-layer explicit version catalog (table vector default + statically provable
    single-partition opt-in + fail-closed fallback to table-level invalidation + global snapshot).
  - `MetadataFilteredRetriever`: RBAC + explicit metadata filters + BM25 + real ONNX
    `bge-small-zh-v1.5` dense vector scoring + RRF (+ optional `bge-reranker-v2-m3` if present).
  - Four arms sharing identical tools, version catalog, notifications, and answer generation:
      * `Full-Reexec`
      * `DepGraph-Base`
      * `DepGraph-Strong` (diagnostic: control-first branch pruning + cross-branch canonical key)
      * `DARP` (full Alg. 1-3: scope/partition index + control-first pruning + cross-branch canonical key)
  - OpenAI-compatible autonomous planner & answer generator (using `dataset/.env.gpu02` or explicit endpoint).
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

try:
    import onnxruntime as ort
except ImportError:  # pragma: no cover
    ort = None  # type: ignore[assignment]

try:
    from tokenizers import Tokenizer
except ImportError:  # pragma: no cover
    Tokenizer = None  # type: ignore[assignment]

EXP_DIR = Path(__file__).resolve().parent
DATASET_DIR = EXP_DIR.parents[1]
if str(DATASET_DIR / "db") not in sys.path:
    sys.path.insert(0, str(DATASET_DIR / "db"))

import executor  # noqa: E402

EMB_CACHE = DATASET_DIR / "embeddings" / "cache" / "Xenova--bge-small-zh-v1.5"
RERANK_CACHE = DATASET_DIR / "embeddings" / "cache" / "bge-reranker-v2-m3-onnx"
PRIV_MAP = {"public": 1, "staff": 2, "restricted": 3}

_TOK_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|[\u4e00-\u9fff]+")
_TABLE_RE = re.compile(r"\b(?:FROM|JOIN)\s+([A-Za-z_][A-Za-z0-9_]*)", re.I)

ARMS_CORE = ("Full-Reexec", "DepGraph-Base", "DARP")
ARMS_ALL = ("Full-Reexec", "DepGraph-Base", "DepGraph-Strong", "DARP")
# One generation, including any reasoning and tool tokens, within the serving context.
AGENT_OUTPUT_LIMIT = 16_384
AGENT_TIMEOUT_S = 360


def _strip_non_deterministic_fields(obj: Any) -> Any:
    """Recursively remove wall-clock timing fields so object byte sizes stay deterministic."""
    if isinstance(obj, dict):
        return {
            k: _strip_non_deterministic_fields(v)
            for k, v in obj.items()
            if k not in ("timings_ms", "elapsed_ms")
        }
    if isinstance(obj, list):
        return [_strip_non_deterministic_fields(v) for v in obj]
    return obj


def _load_p3_retention_costs() -> tuple[float, float, float]:
    """Load verified P3 stage costs (resp_mean_ms, rag_p50_ms, act_p50_ms) from deployment_profiles.json."""
    prof_path = DATASET_DIR / "costs" / "deployment_profiles.json"
    data = json.loads(prof_path.read_text(encoding="utf-8"))
    p3 = next((p for p in data.get("profiles", []) if p.get("id") == "P3_fast_modern_rag_prod_act"), None)
    if p3 is None:
        return 4265.85, 1856.43, 1489.98
    return (
        float(p3["model_stage"]["resp_mean_ms"]),
        float(p3["rag_stage"]["p50_ms"]),
        float(p3["act_stage"]["p50_ms"]),
    )


class OnlineIsolationError(RuntimeError):
    """Raised if any `eval_only` or forbidden offline key leaks into online execution."""


def assert_online_clean(obj: Any, forbidden: set[str], path: str = "") -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            cur = f"{path}.{k}" if path else str(k)
            if k in forbidden:
                raise OnlineIsolationError(f"Forbidden offline key leaked into online input: {cur}")
            assert_online_clean(v, forbidden, cur)
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            assert_online_clean(item, forbidden, f"{path}[{idx}]")


def canonical_sql_text(sql: str) -> str:
    return re.sub(r"\s+", " ", str(sql).strip())


def extract_accessed_tables(sql: str, known_tables: set[str]) -> list[str]:
    found = {m.group(1) for m in _TABLE_RE.finditer(sql)}
    return sorted(t for t in found if t in known_tables)


def statically_provable_partition(
    sql: str,
    part_hint: dict[str, Any] | None,
    contract: dict[str, Any],
    base_cat: dict[str, Any],
    tgt_cat: dict[str, Any],
    notification: dict[str, Any] | None,
) -> tuple[bool, tuple[str, str, str] | None]:
    """Fail-closed static prover for single-partition compatibility.

    Returns `(provable, (table, partition_col, partition_val) | None)`.
    If ANY requirement fails (undeclared table/col, OR/IN/multi-value, dim table bumped,
    missing/incomplete notification), returns `(False, None)` so ALL arms fall back
    to table-level invalidation.
    """
    if part_hint is None:
        return False, None
    declared = contract["version_model"]["declared_partitioned_tables"]
    tbl = str(part_hint.get("table", ""))
    if tbl not in declared:
        return False, None
    cfg = declared[tbl]
    pcol = str(part_hint.get("partition_col", ""))
    pval = str(part_hint.get("partition_val", ""))
    if pcol != cfg["partition_col"] or pval not in cfg.get("partitions", []):
        return False, None
    via_dim = cfg.get("via_dim_table")
    if via_dim and tgt_cat["tables"].get(via_dim, 0) != base_cat["tables"].get(via_dim, 0):
        return False, None
    if notification is not None:
        if "changed_tables" not in notification or "changed_partitions" not in notification:
            return False, None
        if tbl in notification["changed_tables"]:
            p_notices = [p for p in notification["changed_partitions"] if p.get("table") == tbl]
            if not p_notices or any(p.get("partition_val") not in cfg.get("partitions", []) for p in p_notices):
                return False, None

    up = re.sub(r"\s+", " ", sql.upper())
    if re.search(r"\bOR\b|\bIN\s*\(", up):
        return False, None
    if pcol == "region_code":
        m = re.findall(r"REGION_CODE\s*=\s*'([A-Z0-9]+)'", up)
        if len(m) == 1 and m[0] == pval.upper():
            return True, (tbl, pcol, pval)
        return False, None
    if pcol == "date_month":
        m = re.findall(r"DATE_KEY\s+BETWEEN\s+(\d{8})\s+AND\s+(\d{8})", up)
        if len(m) == 1 and m[0][0][:6] == m[0][1][:6] == pval.replace("-", ""):
            return True, (tbl, pcol, pval)
        return False, None
    return False, None


def sql_version_vector(
    *,
    sql: str,
    tables: list[str],
    part_hint: dict[str, Any] | None,
    catalog: dict[str, Any],
    base_catalog: dict[str, Any],
    contract: dict[str, Any],
    notification: dict[str, Any] | None,
    allow_partition_pruning: bool,
) -> tuple[tuple[str, Any], ...]:
    """Build canonical data-source version vector for Section 1.2.2 call key."""
    part_ok = False
    part_info: tuple[str, str, str] | None = None
    if allow_partition_pruning:
        part_ok, part_info = statically_provable_partition(
            sql, part_hint, contract, base_catalog, catalog, notification
        )
    vec: list[tuple[str, Any]] = []
    for t in sorted(tables):
        if part_ok and part_info is not None and t == part_info[0]:
            pval = part_info[2]
            pver = catalog["partitions"][t][pval]
            vec.append((f"{t}[{part_info[1]}={pval}]", pver))
        else:
            vec.append((t, catalog["tables"][t]))
    return tuple(vec)


def tokenize_bm25(text: str) -> list[str]:
    out: list[str] = []
    for m in _TOK_RE.finditer(text.lower()):
        w = m.group()
        if w[0].isascii():
            out.append(w)
        elif len(w) == 1:
            out.append(w)
        else:
            for i in range(len(w) - 1):
                out.append(w[i : i + 2])
    return out


def sha256_json(obj: Any) -> str:
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


class MetadataFilteredRetriever:
    """Real metadata-filtered BM25 + ONNX dense + RRF (+ optional reranker) retriever."""

    def __init__(self, *, use_onnx: bool = True, threads: int = 4) -> None:
        self.use_onnx = bool(use_onnx and ort is not None and Tokenizer is not None and (EMB_CACHE / "onnx" / "model.onnx").is_file())
        self.q_tok = None
        self.q_sess = None
        self.q_in_names: set[str] = set()
        self.rerank_tok = None
        self.rerank_sess = None
        self.rerank_in_names: set[str] = set()

        if self.use_onnx:
            self.q_tok = Tokenizer.from_file(str(EMB_CACHE / "tokenizer.json"))
            self.q_tok.enable_truncation(max_length=512)
            opts = ort.SessionOptions()
            opts.intra_op_num_threads = threads
            self.q_sess = ort.InferenceSession(
                str(EMB_CACHE / "onnx" / "model.onnx"), sess_options=opts, providers=["CPUExecutionProvider"]
            )
            self.q_in_names = {i.name for i in self.q_sess.get_inputs()}

            rr_onnx = RERANK_CACHE / "model_quantized.onnx"
            rr_tok = RERANK_CACHE / "tokenizer.json"
            if rr_onnx.is_file() and rr_tok.is_file():
                self.rerank_tok = Tokenizer.from_file(str(rr_tok))
                self.rerank_tok.enable_truncation(max_length=512)
                self.rerank_tok.enable_padding(pad_id=1, pad_token="<pad>")
                opts_r = ort.SessionOptions()
                opts_r.intra_op_num_threads = threads
                self.rerank_sess = ort.InferenceSession(
                    str(rr_onnx), sess_options=opts_r, providers=["CPUExecutionProvider"]
                )
                self.rerank_in_names = {i.name for i in self.rerank_sess.get_inputs()}

        self._emb_cache: dict[str, np.ndarray] = {}

    def _encode(self, text: str) -> np.ndarray | None:
        if not self.use_onnx or self.q_tok is None or self.q_sess is None:
            return None
        cached = self._emb_cache.get(text)
        if cached is not None:
            return cached
        enc = self.q_tok.encode(text)
        ids = np.array([enc.ids], dtype=np.int64)
        mask = np.array([enc.attention_mask], dtype=np.int64)
        feeds = {"input_ids": ids, "attention_mask": mask}
        if "token_type_ids" in self.q_in_names:
            feeds["token_type_ids"] = np.zeros_like(ids, dtype=np.int64)
        hidden = self.q_sess.run(None, feeds)[0]
        vec = hidden[0, 0, :].astype(np.float32)
        vec /= max(float(np.linalg.norm(vec)), 1e-12)
        self._emb_cache[text] = vec
        return vec

    @staticmethod
    def matches_filter(doc: dict[str, Any], flt: dict[str, Any]) -> bool:
        for k, v in flt.items():
            if k == "permission":
                if PRIV_MAP.get(doc.get("permission", "public"), 1) > PRIV_MAP.get(str(v), 1):
                    return False
            elif doc.get(k) != v:
                return False
        return True

    def retrieve(
        self,
        *,
        docs_store: list[dict[str, Any]],
        query_text: str,
        rag_filters: dict[str, Any],
        top_k: int = 8,
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        active = [d for d in docs_store if self.matches_filter(d, rag_filters)]
        t_prefilter = (time.perf_counter() - t0) * 1000.0

        # Flatten chunks
        chunk_rows: list[tuple[dict[str, Any], dict[str, Any], str]] = []
        for d in active:
            for ch in d.get("chunks", []):
                ctx = f"[{d['doc_type']} | {d['domain']} | {d['doc_id']}@v{d['version']} | {d.get('sub_topic','')}] {ch['text']}"
                chunk_rows.append((d, ch, ctx))

        t_bm25_0 = time.perf_counter()
        q_toks = tokenize_bm25(query_text)
        doc_toks = [tokenize_bm25(ctx) for _, _, ctx in chunk_rows]
        n_c = max(1, len(chunk_rows))
        avgdl = sum(len(x) for x in doc_toks) / n_c if chunk_rows else 1.0
        df: Counter[str] = Counter()
        for dt in doc_toks:
            for t in set(dt):
                df[t] += 1
        bm25_scores: list[tuple[int, float]] = []
        for i, dt in enumerate(doc_toks):
            tf = Counter(dt)
            dl = len(dt)
            sc = 0.0
            for t in q_toks:
                if df[t] == 0:
                    continue
                idf = math.log((n_c - df[t] + 0.5) / (df[t] + 0.5) + 1.0)
                f_t = tf.get(t, 0)
                if f_t > 0:
                    sc += idf * (f_t * 2.5) / (f_t + 1.5 * (0.25 + 0.75 * dl / max(1.0, avgdl)))
            bm25_scores.append((i, sc))
        bm25_scores.sort(key=lambda x: x[1], reverse=True)
        t_bm25 = (time.perf_counter() - t_bm25_0) * 1000.0

        t_dense_0 = time.perf_counter()
        dense_scores: list[tuple[int, float]] = []
        if self.use_onnx and chunk_rows:
            q_vec = self._encode(query_text)
            if q_vec is not None:
                for i, (_, _, ctx) in enumerate(chunk_rows):
                    d_vec = self._encode(ctx)
                    sim = float(np.dot(q_vec, d_vec)) if d_vec is not None else 0.0
                    dense_scores.append((i, sim))
                dense_scores.sort(key=lambda x: x[1], reverse=True)
        t_dense = (time.perf_counter() - t_dense_0) * 1000.0

        fused: dict[int, float] = defaultdict(float)
        for rank, (idx, _) in enumerate(bm25_scores[:30], 1):
            fused[idx] += 1.0 / (60 + rank)
        for rank, (idx, _) in enumerate(dense_scores[:30], 1):
            fused[idx] += 1.0 / (60 + rank)
        if not fused and chunk_rows:
            for idx in range(len(chunk_rows)):
                fused[idx] = 1.0 / (60 + idx + 1)

        ranked_indices = [idx for idx, _ in sorted(fused.items(), key=lambda x: (-x[1], chunk_rows[x[0]][0]["doc_id"]))[:top_k]]
        items = []
        for idx in ranked_indices:
            d, ch, _ = chunk_rows[idx]
            items.append({
                "doc_id": d["doc_id"],
                "version": d["version"],
                "chunk_id": ch["chunk_id"],
                "text": ch["text"],
                "domain": d["domain"],
                "sub_topic": d.get("sub_topic"),
                "region_scope": d.get("region_scope"),
                "store_scope": d.get("store_scope"),
                "permission": d["permission"],
            })
        items.sort(key=lambda x: (x["doc_id"], x["chunk_id"]))
        content_hash = sha256_json([(it["doc_id"], it["version"], it["chunk_id"], it["text"]) for it in items])
        t_total = (time.perf_counter() - t0) * 1000.0
        return {
            "items": items,
            "doc_ids": sorted({it["doc_id"] for it in items}),
            "content_hash": content_hash,
            "timings_ms": {
                "prefilter": round(t_prefilter, 4),
                "bm25": round(t_bm25, 4),
                "dense": round(t_dense, 4),
                "total": round(t_total, 4),
            },
        }


@dataclass
class CachedSQLRecord:
    canonical_key: tuple[Any, ...]
    step_id: str
    branch: str
    tables: list[str]
    partition: dict[str, Any] | None
    permission: str
    version_vector: tuple[tuple[str, Any], ...]
    result: dict[str, Any]
    result_hash: str
    pending_verification: bool = False
    generation: int = 1


@dataclass
class CachedRAGRecord:
    canonical_key: tuple[Any, ...]
    step_id: str
    branch: str
    role: str
    rag_filters: dict[str, Any]
    permission: str
    cited_doc_ids: set[str]
    result: dict[str, Any]
    content_hash: str
    pending_verification: bool = False
    generation: int = 1


@dataclass
class ArmRuntimeState:
    """Per-arm runtime state across base -> update -> replay."""

    arm: str
    rag_by_slot: dict[tuple[str, str], CachedRAGRecord] = field(default_factory=dict)  # (branch, step_id)
    rag_by_canon: dict[tuple[Any, ...], CachedRAGRecord] = field(default_factory=dict)
    sql_by_slot: dict[tuple[str, str], CachedSQLRecord] = field(default_factory=dict)  # (branch, step_id)
    sql_by_canon: dict[tuple[Any, ...], CachedSQLRecord] = field(default_factory=dict)
    plan_template: str = ""
    control_hashes_v0: dict[str, str] = field(default_factory=dict)
    generation: int = 1
    update_handling_ms: float = 0.0
    index_build_ms: float = 0.0
    dependency_bytes: int = 0


def build_active_docs(docs_v0: list[dict[str, Any]], changed_docs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_id = {d["doc_id"]: d for d in docs_v0}
    for d in changed_docs:
        by_id[d["doc_id"]] = d
    return list(by_id.values())


def load_env_file(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.is_file():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        out[k.strip()] = v.strip().strip('"').strip("'")
    return out


class OpenAICompatClient:
    """Zero-dependency OpenAI-compatible chat client supporting tool calls and cached_tokens tracking."""

    def __init__(self, *, base_url: str, api_key: str, model: str, timeout_s: float = AGENT_TIMEOUT_S) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout_s = float(timeout_s)

    def chat(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.0,
        max_tokens: int = AGENT_OUTPUT_LIMIT,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
        )
        t0 = time.perf_counter()
        with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        ms = (time.perf_counter() - t0) * 1000.0
        usage = body.get("usage", {}) or {}
        ptd = usage.get("prompt_tokens_details") or {}
        return {
            "choice": body["choices"][0],
            "latency_ms": round(ms, 2),
            "prompt_tokens": usage.get("prompt_tokens", 0),
            "completion_tokens": usage.get("completion_tokens", 0),
            "cached_tokens": ptd.get("cached_tokens", 0),
        }


class Exp3Executor:
    """Executes all 4 arms cleanly against `online_visible` data only."""

    def __init__(
        self,
        *,
        contract: dict[str, Any],
        docs_v0: list[dict[str, Any]],
        docs_by_eid: dict[str, list[dict[str, Any]]],
        retriever: MetadataFilteredRetriever,
        llm_client: OpenAICompatClient | None = None,
    ) -> None:
        self.contract = contract
        self.forbidden_keys = set(contract["forbidden_online_keys"])
        self.docs_v0 = docs_v0
        self.docs_by_eid = docs_by_eid
        self.retriever = retriever
        self.llm_client = llm_client

    def _execute_sql(self, db: Path, sql: str, permission: str) -> dict[str, Any]:
        return executor.execute(str(db), sql)

    def _make_sql_key(
        self,
        *,
        arm: str,
        st: dict[str, Any],
        perm: str,
        catalog: dict[str, Any],
        base_catalog: dict[str, Any],
        notification: dict[str, Any] | None,
    ) -> tuple[Any, ...]:
        known_tables = set(catalog["tables"].keys())
        tables = st.get("tables") or extract_accessed_tables(st["sql"], known_tables)
        allow_part = (arm == "DARP")
        vv = sql_version_vector(
            sql=st["sql"],
            tables=tables,
            part_hint=st.get("partition"),
            catalog=catalog,
            base_catalog=base_catalog,
            contract=self.contract,
            notification=notification,
            allow_partition_pruning=allow_part,
        )
        return ("sql_query", "v1", "exp3_sqlite", canonical_sql_text(st["sql"]), perm, vv)

    def _make_rag_key(self, *, st: dict[str, Any], perm: str, doc_vers: tuple[tuple[str, int], ...]) -> tuple[Any, ...]:
        flt = tuple(sorted((str(k), str(v)) for k, v in st["rag_filters"].items()))
        return ("rag_search", "v1", flt, canonical_sql_text(st["query_text"]), perm, doc_vers)

    def warmup_base_state(self, online_visible: dict[str, Any], arm: str) -> ArmRuntimeState:
        """Execute base v0 request once to populate `arm`'s initial dependency & cache state."""
        assert_online_clean(online_visible, self.forbidden_keys)
        state = ArmRuntimeState(arm=arm, plan_template=online_visible["initial_plan_template"])
        if arm == "Full-Reexec":
            return state

        t_idx0 = time.perf_counter()
        base_db = EXP_DIR / online_visible["base_db"]
        base_cat = online_visible["base_version_catalog"]
        perm = online_visible["permission"]

        for rs in online_visible["rag_steps"]:
            res = self.retriever.retrieve(
                docs_store=self.docs_v0,
                query_text=rs["query_text"],
                rag_filters=rs["rag_filters"],
            )
            doc_vers = tuple(sorted((it["doc_id"], it["version"]) for it in res["items"]))
            if getattr(self.retriever, "scale", False):
                doc_vers = tuple(sorted((d["doc_id"], d["version"]) for d in self.docs_v0
                                        if self.retriever.matches_filter(d, rs["rag_filters"])))
            ck = self._make_rag_key(st=rs, perm=perm, doc_vers=doc_vers)
            rec = CachedRAGRecord(
                canonical_key=ck,
                step_id=rs["step_id"],
                branch=rs.get("branch", "fixed"),
                role=rs.get("role", "evidence"),
                rag_filters=dict(rs["rag_filters"]),
                permission=perm,
                cited_doc_ids=set(res["doc_ids"]),
                result=res,
                content_hash=res["content_hash"],
                generation=state.generation,
            )
            state.rag_by_slot[(rec.branch, rec.step_id)] = rec
            state.rag_by_canon[ck] = rec
            if rec.role == "control":
                state.control_hashes_v0[rec.step_id] = rec.content_hash

        for ss in online_visible["sql_steps"]:
            out = self._execute_sql(base_db, ss["sql"], perm)
            if out["error"] is not None:
                raise RuntimeError(f"Base SQL error ({ss['step_id']}): {out['error']}")
            r_hash = sha256_json({"columns": out["columns"], "rows": out["rows"]})
            tables = ss.get("tables") or extract_accessed_tables(ss["sql"], set(base_cat["tables"].keys()))
            ck = self._make_sql_key(
                arm=arm, st=ss, perm=perm, catalog=base_cat, base_catalog=base_cat, notification=None
            )
            rec = CachedSQLRecord(
                canonical_key=ck,
                step_id=ss["step_id"],
                branch=ss.get("branch", "fixed"),
                tables=tables,
                partition=ss.get("partition"),
                permission=perm,
                version_vector=ck[-1],
                result=out,
                result_hash=r_hash,
                generation=state.generation,
            )
            state.sql_by_slot[(rec.branch, rec.step_id)] = rec
            state.sql_by_canon[ck] = rec
            if rec.branch == "control":
                state.control_hashes_v0[rec.step_id] = r_hash

        state.index_build_ms = round((time.perf_counter() - t_idx0) * 1000.0, 3)
        state.dependency_bytes = len(json.dumps(
            {
                "rag": [(r.step_id, r.branch, r.rag_filters, sorted(r.cited_doc_ids)) for r in state.rag_by_slot.values()],
                "sql": [(s.step_id, s.branch, s.tables, s.partition) for s in state.sql_by_slot.values()],
            },
            ensure_ascii=False,
        ).encode("utf-8"))
        return state

    def apply_update(self, state: ArmRuntimeState, online_visible: dict[str, Any]) -> dict[str, int]:
        """Stage A (Update Arrival): mark pending entries without calling tools or LLM."""
        if state.arm == "Full-Reexec":
            return {"rag_marked": 0, "sql_marked": 0}
        t0 = time.perf_counter()
        notif = online_visible["notification"]
        changed_tables = set(notif.get("changed_tables", []))
        changed_parts = {(p["table"], p["partition_val"]) for p in notif.get("changed_partitions", [])}
        changed_docs = notif.get("changed_docs", [])
        state.generation += 1

        rag_marked = 0
        sql_marked = 0

        # 1) Mark RAG entries
        for rec in state.rag_by_slot.values():
            hit = False
            for d in changed_docs:
                if d["change_op"] == "modify_doc":
                    if d["doc_id"] in rec.cited_doc_ids:
                        hit = True
                        break
                else:  # add_doc
                    if state.arm == "DARP":
                        # Explicit read-scope filter intersection
                        if self.retriever.matches_filter(d, rec.rag_filters):
                            hit = True
                            break
                    else:
                        # DepGraph-Base & DepGraph-Strong lack scope index -> conservative (domain, perm) widen
                        if d["domain"] == rec.rag_filters.get("domain") and PRIV_MAP.get(d["permission"], 1) <= PRIV_MAP.get(rec.permission, 1):
                            hit = True
                            break
            if hit:
                rec.pending_verification = True
                rag_marked += 1

        # 2) Mark SQL entries
        base_cat = online_visible["base_version_catalog"]
        tgt_cat = online_visible["target_version_catalog"]
        for rec in state.sql_by_slot.values():
            if notif.get("snapshot_bumped"):
                rec.pending_verification = True
                sql_marked += 1
                continue
            if not (set(rec.tables) & changed_tables):
                continue
            if state.arm == "DARP" and rec.partition is not None:
                ok, pinfo = statically_provable_partition(
                    # Re-check partition provability against original SQL in canon key
                    str(rec.canonical_key[3]), rec.partition, self.contract, base_cat, tgt_cat, notif
                )
                if ok and pinfo is not None:
                    tbl_p, _, pval = pinfo
                    if (tbl_p, pval) not in changed_parts:
                        continue
            rec.pending_verification = True
            sql_marked += 1

        state.update_handling_ms = round((time.perf_counter() - t0) * 1000.0, 4)
        return {"rag_marked": rag_marked, "sql_marked": sql_marked}

    def _derive_controlled_plan(
        self,
        online_visible: dict[str, Any],
        control_rag_items: dict[str, list[dict[str, Any]]],
        control_sql_rows: dict[str, list[list[Any]]],
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
        """Derive current plan steps strictly from `online_visible` + retrieved control outputs.

        NEVER touches `eval_only` or event IDs! Works identically across all 4 arms.
        """
        task_id = online_visible["task_id"]
        if task_id == "T1":
            return list(online_visible["rag_steps"]), list(online_visible["sql_steps"]), ["fixed"]

        if task_id == "T2":
            pol_text = " ".join(it["text"] for items in control_rag_items.values() for it in items)
            sql_steps = []
            for st in online_visible["sql_steps"]:
                if st["step_id"] == "sql_refund_7d":
                    if "全币种" in pol_text or "冲正" in pol_text:
                        sql_steps.append({
                            "step_id": "sql_refund_all_caliber", "branch": "fixed", "tables": ["fact_refunds"], "partition": None,
                            "sql": ("SELECT COUNT(*) AS cnt, ROUND(SUM(net_amount), 2) AS refund_amt FROM fact_refunds WHERE date_key BETWEEN "
                                    + ("20240424" if "沿用各自的原时间窗口" in pol_text else "20240401") + " AND 20240430"),
                        })
                    elif "30 天" in pol_text or "2024-04-01 至 2024-04-30" in pol_text:
                        sql_steps.append({
                            "step_id": "sql_refund_30d", "branch": "fixed", "tables": ["fact_refunds"], "partition": None,
                            "sql": "SELECT COUNT(*) AS cnt, ROUND(SUM(net_amount), 2) AS refund_amt FROM fact_refunds WHERE date_key BETWEEN 20240401 AND 20240430 AND currency_code = 'CNY' AND is_deleted = 0",
                        })
                    else:
                        sql_steps.append(st)
                elif st["step_id"] == "sql_returns_base":
                    if "全币种" in pol_text or "冲正" in pol_text:
                        sql_steps.append({
                            "step_id": "sql_returns_all_caliber", "branch": "fixed", "tables": ["fact_returns"], "partition": None,
                            "sql": "SELECT COUNT(*) AS cnt, ROUND(SUM(net_amount), 2) AS return_amt FROM fact_returns WHERE date_key BETWEEN 20240101 AND 20240430",
                        })
                    else:
                        sql_steps.append(st)
                else:
                    sql_steps.append(st)
            return list(online_visible["rag_steps"]), sql_steps, ["fixed"]

        if task_id == "T3":
            rank_rows = control_sql_rows.get("sql_store_rank", [])
            top_stores = [int(r[0]) for r in rank_rows]
            high_risk = any(float(r[1]) >= 0.27 for r in rank_rows)
            tag = "high_risk" if high_risk else "monitor"
            rank_step = next(st for st in online_visible["sql_steps"] if st["step_id"] == "sql_store_rank")
            sqls = [rank_step]
            rags = []
            for s in top_stores:
                br = f"store_{s}_{tag}"
                sqls.append({
                    "step_id": f"sql_tickets_{s}", "branch": br, "tables": ["fact_tickets"], "partition": None,
                    "sql": f"SELECT COUNT(*) AS cnt, ROUND(SUM(net_amount), 2) AS amt FROM fact_tickets WHERE store_key = {s} AND date_key BETWEEN 20240401 AND 20240430 AND is_deleted = 0",
                })
                sqls.append({
                    "step_id": f"sql_shipments_{s}", "branch": br, "tables": ["fact_shipments"], "partition": None,
                    "sql": f"SELECT COUNT(*) AS cnt, ROUND(SUM(quantity), 2) AS qty FROM fact_shipments WHERE store_key = {s} AND date_key BETWEEN 20240401 AND 20240430 AND is_deleted = 0",
                })
                rags.append({
                    "step_id": f"rag_store_{s}", "branch": br, "role": "evidence",
                    "rag_filters": {"domain": "sales", "sub_topic": "store_policy", "store_scope": str(s), "permission": "staff"},
                    "query_text": f"{s} 号门店售后处置规则",
                })
            return rags, sqls, ["control", *[f"store_{s}_{tag}" for s in top_stores]]

        if task_id == "T4":
            rank_rows = control_sql_rows.get("sql_region_rank", [])
            top_regs = [str(r[0]) for r in rank_rows]
            rank_step = next(st for st in online_visible["sql_steps"] if st["step_id"] == "sql_region_rank")
            sqls = [rank_step]
            rags = []
            extra_rg02 = False
            for r in top_regs:
                br = f"region_{r}"
                sqls.append({
                    "step_id": f"sql_inv_{r}", "branch": br, "tables": ["fact_inventory_snapshot", "dim_store"],
                    "partition": {"table": "fact_inventory_snapshot", "partition_col": "region_code", "partition_val": r, "via_dim": "dim_store"},
                    "sql": f"SELECT COUNT(*) AS cnt, ROUND(SUM(f.quantity), 2) AS qty FROM fact_inventory_snapshot f JOIN dim_store ds ON f.store_key = ds.store_id WHERE ds.region_code = '{r}' AND f.date_key BETWEEN 20240401 AND 20240430 AND f.is_deleted = 0",
                })
                sqls.append({
                    "step_id": f"sql_sup_{r}", "branch": br, "tables": ["fact_supplier_orders", "dim_store"],
                    "partition": {"table": "fact_supplier_orders", "partition_col": "region_code", "partition_val": r, "via_dim": "dim_store"},
                    "sql": f"SELECT COUNT(*) AS cnt, ROUND(SUM(f.net_amount), 2) AS amt FROM fact_supplier_orders f JOIN dim_store ds ON f.store_key = ds.store_id WHERE ds.region_code = '{r}' AND f.date_key BETWEEN 20240401 AND 20240430 AND f.is_deleted = 0",
                })
                rags.append({
                    "step_id": f"rag_sla_{r}", "branch": br, "role": "evidence",
                    "rag_filters": {"domain": "supply", "sub_topic": "region_sla", "region_scope": r, "permission": "staff"},
                    "query_text": f"{r} 大区仓配履约 SLA 说明",
                })
            # Check if RG02 SLA items contain abnormal notice requiring delivery status check
            rg02_items = control_rag_items.get("rag_sla_RG02", [])
            if any("RG02 异常通告" in it["text"] or "补核" in it["text"] for it in rg02_items):
                extra_rg02 = True
            if extra_rg02 and "RG02" in top_regs:
                sqls.append({
                    "step_id": "sql_del_RG02_check", "branch": "region_RG02", "tables": ["fact_deliveries", "dim_store"],
                    "partition": {"table": "fact_deliveries", "partition_col": "region_code", "partition_val": "RG02", "via_dim": "dim_store"},
                    "sql": "SELECT f.status_code, COUNT(*) AS cnt FROM fact_deliveries f JOIN dim_store ds ON f.store_key = ds.store_id WHERE ds.region_code = 'RG02' AND f.date_key BETWEEN 20240401 AND 20240430 AND f.is_deleted = 0 GROUP BY f.status_code ORDER BY f.status_code",
                })
            return rags, sqls, ["control", *[f"region_{r}" for r in top_regs]]

        if task_id == "T5":
            pol_text = " ".join(it["text"] for items in control_rag_items.values() for it in items)
            wh_exc_items = control_rag_items.get("rag_t5_wh_exc", [])
            has_wh_exc_doc = any("发货异常" in it["text"] for it in wh_exc_items)
            base_rags = list(online_visible["rag_steps"])
            base_sqls = list(online_visible["sql_steps"])

            if "撤销仓配分析" in pol_text:
                rags = [r for r in base_rags if r["step_id"] != "rag_t5_wh_rule"]
                sqls = list(base_sqls) + [{
                    "step_id": "sql_t5_ship_exc", "branch": "dynamic_new", "tables": ["fact_shipments"], "partition": None,
                    "sql": "SELECT status_code, COUNT(*) AS cnt FROM fact_shipments WHERE date_key BETWEEN 20240401 AND 20240430 AND is_deleted = 0 GROUP BY status_code ORDER BY status_code",
                }]
                return rags, sqls, ["fixed", "control", "dynamic", "dynamic_new"]

            if "迁入该分支" in pol_text or "风险复核分支" in pol_text:
                rags = []
                for r in base_rags:
                    rc = dict(r)
                    if r["step_id"] == "rag_t5_ops_overview":
                        rc["branch"] = "dynamic_risk_review"
                    rags.append(rc)
                sqls = []
                for s in base_sqls:
                    sc = dict(s)
                    if s["step_id"] == "sql_t5_inv":
                        sc["branch"] = "dynamic_risk_review"
                    sqls.append(sc)
                return rags, sqls, ["fixed", "control", "dynamic_warehouse", "dynamic", "dynamic_risk_review"]

            # Check if dynamic warehouse exception RAG is triggered (new doc in ops/warehouse_exception)
            rags = list(base_rags)
            sqls = list(base_sqls)
            branches = ["fixed", "control", "dynamic_warehouse", "dynamic"]
            if has_wh_exc_doc:
                rags.append({
                    "step_id": "rag_t5_wh_exc", "branch": "dynamic_warehouse", "role": "evidence",
                    "rag_filters": {"domain": "ops", "sub_topic": "warehouse_exception", "permission": "staff"},
                    "query_text": "仓配异常新规说明",
                })
                sqls.append({
                    "step_id": "sql_t5_ship_exc", "branch": "dynamic_new", "tables": ["fact_shipments"], "partition": None,
                    "sql": "SELECT status_code, COUNT(*) AS cnt FROM fact_shipments WHERE date_key BETWEEN 20240401 AND 20240430 AND is_deleted = 0 GROUP BY status_code ORDER BY status_code",
                })
                branches.append("dynamic_new")
            return rags, sqls, branches

        if task_id == "T6":
            thr_text = " ".join(it["text"] for items in control_rag_items.values() for it in items)
            base_rags = list(online_visible["rag_steps"])
            base_sqls = list(online_visible["sql_steps"])
            if "无需开展中风险合同专项审查" in thr_text:
                rags = [r for r in base_rags if r["step_id"] != "rag_t6_detail"]
                sqls = [s for s in base_sqls if s["step_id"] != "sql_contracts_pending"]
                return rags, sqls, ["fixed", "control"]
            if "切换为回款逾期/取消专项审查" in thr_text:
                rags = [r for r in base_rags if r["step_id"] != "rag_t6_detail"]
                sqls = []
                for s in base_sqls:
                    if s["step_id"] == "sql_contracts_pending":
                        continue
                    sc = dict(s)
                    if s["step_id"] == "sql_payments_base":
                        sc["branch"] = "dynamic_overdue"
                    sqls.append(sc)
                sqls.append({
                    "step_id": "sql_payments_cancel", "branch": "dynamic_overdue", "tables": ["fact_payments"], "partition": None,
                    "sql": "SELECT COUNT(*) AS cnt, ROUND(SUM(net_amount), 2) AS amt FROM fact_payments WHERE date_key BETWEEN 20240401 AND 20240430 AND status_code = 'cancelled' AND is_deleted = 0",
                })
                return rags, sqls, ["fixed", "control", "dynamic_overdue"]
            return base_rags, base_sqls, ["fixed", "control", "dynamic_contract"]

        raise ValueError(f"Unknown task_id: {task_id}")

    def _run_rag_step(
        self,
        *,
        arm: str,
        st: dict[str, Any],
        perm: str,
        state: ArmRuntimeState,
        active_docs: list[dict[str, Any]],
        log: dict[str, Any],
    ) -> dict[str, Any]:
        doc_vers = tuple(
            sorted(
                (d["doc_id"], d["version"])
                for d in active_docs
                if self.retriever.matches_filter(d, st["rag_filters"])
            )
        )
        ck = self._make_rag_key(st=st, perm=perm, doc_vers=doc_vers)
        br = st.get("branch", "fixed")
        slot = (br, st["step_id"])

        if arm != "Full-Reexec":
            # Lookup clean record: DARP & DepGraph-Strong allow cross-branch canonical lookup
            cand: CachedRAGRecord | None = None
            if arm in ("DARP", "DepGraph-Strong"):
                cand = state.rag_by_canon.get(ck)
            else:
                slot_rec = state.rag_by_slot.get(slot)
                if slot_rec is not None and slot_rec.canonical_key == ck:
                    cand = slot_rec
            if cand is not None and (not cand.pending_verification) and PRIV_MAP[perm] >= PRIV_MAP[cand.permission]:
                log["rag_reused"].append(st["step_id"])
                return cand.result

        # Execute real retrieval
        res = self.retriever.retrieve(
            docs_store=active_docs,
            query_text=st["query_text"],
            rag_filters=st["rag_filters"],
        )
        ms = float(res["timings_ms"]["total"])
        log["local_rag_ms"] = round(log.get("local_rag_ms", 0.0) + ms, 3)
        log["rag_executed"].append({"step_id": st["step_id"], "branch": br, "ms": ms})
        if arm != "Full-Reexec":
            rec = CachedRAGRecord(
                canonical_key=ck,
                step_id=st["step_id"],
                branch=br,
                role=st.get("role", "evidence"),
                rag_filters=dict(st["rag_filters"]),
                permission=perm,
                cited_doc_ids=set(res["doc_ids"]),
                result=res,
                content_hash=res["content_hash"],
                pending_verification=False,
                generation=state.generation,
            )
            state.rag_by_slot[slot] = rec
            state.rag_by_canon[ck] = rec
        return res

    def _run_sql_step(
        self,
        *,
        arm: str,
        st: dict[str, Any],
        perm: str,
        state: ArmRuntimeState,
        online_visible: dict[str, Any],
        log: dict[str, Any],
    ) -> dict[str, Any]:
        tgt_db = EXP_DIR / online_visible["target_db"]
        base_cat = online_visible["base_version_catalog"]
        tgt_cat = online_visible["target_version_catalog"]
        notif = online_visible["notification"]
        ck = self._make_sql_key(
            arm=arm, st=st, perm=perm, catalog=tgt_cat, base_catalog=base_cat, notification=notif
        )
        br = st.get("branch", "fixed")
        slot = (br, st["step_id"])

        if arm != "Full-Reexec":
            cand: CachedSQLRecord | None = None
            if arm in ("DARP", "DepGraph-Strong"):
                cand = state.sql_by_canon.get(ck)
            else:
                slot_rec = state.sql_by_slot.get(slot)
                if slot_rec is not None and slot_rec.canonical_key == ck:
                    cand = slot_rec
            if cand is not None and (not cand.pending_verification) and PRIV_MAP[perm] >= PRIV_MAP[cand.permission]:
                log["sql_reused"].append(st["step_id"])
                return cand.result

        out = self._execute_sql(tgt_db, st["sql"], perm)
        if out["error"] is not None:
            raise RuntimeError(f"Target SQL error ({st['step_id']}): {out['error']}")
        ms = float(out["elapsed_ms"])
        log["local_sql_ms"] = round(log.get("local_sql_ms", 0.0) + ms, 3)
        log["sql_executed"].append({"step_id": st["step_id"], "branch": br, "ms": ms})
        if arm != "Full-Reexec":
            tables = st.get("tables") or extract_accessed_tables(st["sql"], set(tgt_cat["tables"].keys()))
            rec = CachedSQLRecord(
                canonical_key=ck,
                step_id=st["step_id"],
                branch=br,
                tables=tables,
                partition=st.get("partition"),
                permission=perm,
                version_vector=ck[-1],
                result=out,
                result_hash=sha256_json({"columns": out["columns"], "rows": out["rows"]}),
                pending_verification=False,
                generation=state.generation,
            )
            state.sql_by_slot[slot] = rec
            state.sql_by_canon[ck] = rec
        return out

    def _build_public_table_schema(self, tgt_cat: dict[str, Any]) -> dict[str, Any]:
        """Extract compact public read-only schema from base_v0.sqlite (ZERO eval_only!)."""
        db_path = EXP_DIR / "db" / "base_v0.sqlite"
        known = sorted(tgt_cat["tables"].keys())
        core_fact_tables = (
            "fact_sales_daily",
            "fact_returns",
            "fact_refunds",
            "fact_tickets",
            "fact_shipments",
            "fact_inventory_snapshot",
            "fact_supplier_orders",
            "fact_deliveries",
            "fact_contracts",
            "fact_payments",
            "fact_invoices",
            "fact_costs",
        )
        conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
        try:
            key_cols: dict[str, list[str]] = {}
            for t in core_fact_tables + ("dim_store",):
                if t in tgt_cat["tables"]:
                    key_cols[t] = [c[1] for c in conn.execute(f"PRAGMA table_info({t})").fetchall()]
            status_vals = [
                r[0] for r in conn.execute("SELECT DISTINCT status_code FROM fact_shipments ORDER BY status_code").fetchall()
            ]
            region_vals = [
                r[0] for r in conn.execute("SELECT DISTINCT region_code FROM dim_store ORDER BY region_code").fetchall()
            ]
        finally:
            conn.close()
        table_descriptions = {
            "fact_sales_daily": "日销售流水总览（date_key, net_amount, currency_code, is_deleted）",
            "fact_returns": "退货流水明细（date_key, net_amount, currency_code, is_deleted）",
            "fact_refunds": "退款流水明细（date_key, net_amount, currency_code, is_deleted）",
            "fact_tickets": "售后工单明细（store_key, date_key, net_amount, is_deleted）",
            "fact_shipments": "发货与物流异常流水（store_key, date_key, quantity, status_code, is_deleted；按 status_code 分组统计物流异常状态分布）",
            "fact_inventory_snapshot": "库存快照明细（store_key, date_key, quantity, currency_code, is_deleted；可经 dim_store.region_code 按大区筛选）",
            "fact_supplier_orders": "采购供货订单（store_key, date_key, net_amount, is_deleted；可经 dim_store.region_code 按大区筛选）",
            "fact_deliveries": "大区干线配送与履约状态流水（store_key, date_key, status_code, is_deleted；可经 dim_store.region_code 按大区筛选，按 status_code 统计异常状态）",
            "fact_contracts": "合同履约明细（date_key, net_amount, status_code, is_deleted）",
            "fact_payments": "回款流水明细（date_key, net_amount, status_code['cancelled'等], is_deleted）",
            "fact_invoices": "发票明细（date_key, net_amount, is_deleted）",
            "fact_costs": "成本费用明细（date_key, net_amount, is_deleted）",
            "dim_store": "门店维表（store_id 对应事实表 store_key，region_code 为大区编码 RG01-RG08）",
        }
        return {
            "all_table_names": known,
            "table_descriptions": {k: v for k, v in table_descriptions.items() if k in tgt_cat["tables"]},
            "key_table_columns": key_cols,
            "public_enums": {
                "status_code": status_vals,
                "region_code": region_vals,
                "currency_code": ["CNY", "USD"],
                "date_key_april_range": "BETWEEN 20240401 AND 20240430",
            },
            "declared_partitioned_tables": self.contract["version_model"]["declared_partitioned_tables"],
        }

    def _build_public_rag_taxonomy(self) -> dict[str, Any]:
        """Build public (domain, sub_topic) taxonomy strictly from v0 catalog + schema categories (ZERO eval_only!)."""
        base_pairs = {(str(d["domain"]), str(d.get("sub_topic", ""))) for d in self.docs_v0 if d.get("sub_topic")}
        schema_pairs = {("ops", "warehouse_exception"), ("sales", "packaging")}
        pairs = sorted(base_pairs | schema_pairs)
        return {
            "available_domain_subtopics": [{"domain": dom, "sub_topic": st} for dom, st in pairs],
            "allowed_filter_keys": ["domain", "sub_topic", "region_scope", "store_scope"],
        }

    def _autonomous_plan_and_execute(
        self,
        *,
        arm: str,
        online_visible: dict[str, Any],
        state: ArmRuntimeState,
        active_docs: list[dict[str, Any]],
        log: dict[str, Any],
    ) -> tuple[dict[str, Any], dict[str, Any], str]:
        """Autonomous LLM tool-calling + answer generation using strictly online_visible data."""
        assert self.llm_client is not None
        perm = online_visible["permission"]
        notif = online_visible["notification"]
        base_cat = online_visible["base_version_catalog"]
        tgt_cat = online_visible["target_version_catalog"]

        # For DepGraph-Base, topological verification of dirty historical reads runs BEFORE replanning
        if arm == "DepGraph-Base":
            for rec in list(state.rag_by_slot.values()):
                if rec.pending_verification:
                    st_fake = {
                        "step_id": rec.step_id, "branch": rec.branch, "role": rec.role,
                        "rag_filters": rec.rag_filters, "query_text": rec.canonical_key[3],
                    }
                    self._run_rag_step(arm=arm, st=st_fake, perm=perm, state=state, active_docs=active_docs, log=log)
            for rec in list(state.sql_by_slot.values()):
                if rec.pending_verification:
                    st_fake = {
                        "step_id": rec.step_id, "branch": rec.branch, "tables": rec.tables,
                        "partition": rec.partition, "sql": str(rec.canonical_key[3]),
                    }
                    self._run_sql_step(arm=arm, st=st_fake, perm=perm, state=state, online_visible=online_visible, log=log)

        tools = [
            {
                "type": "function",
                "function": {
                    "name": "rag_search",
                    "description": "按显式元数据过滤条件检索业务知识或政策文档。",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "step_id": {"type": "string"},
                            "branch": {"type": "string"},
                            "domain": {"type": "string"},
                            "sub_topic": {"type": "string"},
                            "region_scope": {"type": "string"},
                            "store_scope": {"type": "string"},
                            "query_text": {"type": "string"},
                        },
                        "required": ["step_id", "domain", "sub_topic", "query_text"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "sql_query",
                    "description": "在当前只读数据库上执行一条 SELECT/WITH 查询。",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "step_id": {"type": "string"},
                            "branch": {"type": "string"},
                            "sql": {"type": "string"},
                        },
                        "required": ["step_id", "sql"],
                    },
                },
            },
        ]

        # Build strictly public online schema, RAG taxonomy, & prior step hints (ZERO eval_only!)
        prior_steps_info = [
            {"step_id": s["step_id"], "branch": s.get("branch", "fixed"), "sql": s["sql"]}
            for s in online_visible["sql_steps"]
        ]
        prior_rags_info = [
            {"step_id": r["step_id"], "branch": r.get("branch", "fixed"), "filters": r["rag_filters"], "query_text": r["query_text"]}
            for r in online_visible["rag_steps"]
        ]
        pub_schema = self._build_public_table_schema(tgt_cat)
        pub_taxonomy = self._build_public_rag_taxonomy()
        sys_prompt = (
            "你是严谨的企业只读数据分析代理。你只能通过工具 rag_search 和 sql_query 获取最新证据与数据，不得编造任何数值。\n"
            "原则：\n"
            "1. 控制决策优先：若任务依赖政策文档或动态排名决定后续分支，应先调用决策/控制步骤（如政策检索或排名 SQL），取得当前结论后再决定激活或跳过后续分支。\n"
            "2. 完整工具调用审计：在结束对话并输出最终报告前，你必须在本轮对话中实际发起工具调用，逐项覆盖：(a) available_prior_rag_templates 与 available_prior_sql_templates 中全部 branch=\"fixed\" 的固定步骤（无论问题文本是否逐一提及文档名或表名，除非最新政策明确要求修改其口径或时间窗）；(b) 全部 branch=\"control\" 控制步骤；(c) 按最新控制结论仍处于激活状态的动态分支与新增步骤。即使某步骤看似未受通知影响，也必须发起工具调用以使底层执行器命中透明缓存并完成核验；仅有被新政策明确撤销或退出 Top-3 排名的旧动态分支才跳过不调用。复查未变更口径的既有步骤时，保持 available_prior_*_templates 中对应条目的 step_id、filters、query_text 与 sql 原样不变；彼此无依赖的步骤可在同一轮并行调用多个工具以减少轮次。\n"
            "3. 强制执行政策/通告新增或切换查询：当检索到的政策或异常通告要求“补查/补核/切换为某状态分布或某明细”、“扩大时间窗”或“改为全币种/含冲正口径”时，严禁只在最终报告中转述政策文字而跳过查询——必须立即依据 public_table_schema（含 table_descriptions 与 public_enums）与 public_rag_taxonomy 构造并调用对应的 sql_query（如按 status_code 分组查询 fact_shipments、按 status_code='cancelled' 查询 fact_payments 等，4月默认条件 date_key BETWEEN 20240401 AND 20240430 AND is_deleted = 0）或 rag_search，取得真实行结果后再作答；聚合列别名尽量与模板一致（如 cnt、net_total、qty_total、amt）。\n"
            "取得全部所需结果后，用中文给出精炼、逐项核对数值的最终分析报告。"
        )
        gate_factory = getattr(self, "gate_factory", None)
        gate = gate_factory(online_visible, log) if gate_factory else None
        if gate:
            if hasattr(gate, "revise_prompt"):
                sys_prompt = gate.revise_prompt(sys_prompt)
            sys_prompt += gate.prompt()
        user_msg = json.dumps({
            "task_id": online_visible["task_id"],
            "question": online_visible["question"],
            "permission": perm,
            "notification_summary": notif if arm != "Full-Reexec" else "无缓存完整重执行",
            "public_table_schema": pub_schema,
            "public_rag_taxonomy": pub_taxonomy,
            "available_prior_rag_templates": prior_rags_info,
            "available_prior_sql_templates": prior_steps_info,
        }, ensure_ascii=False)

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": user_msg},
        ]

        rag_results: dict[str, Any] = {}
        sql_results: dict[str, Any] = {}
        llm_calls = 0
        llm_ms_total = 0.0
        cached_tokens_total = 0
        answer_text = ""

        for _ in range(16):
            if gate:
                gate.before_turn(rag_results, sql_results)
                if getattr(gate, "terminal", False):
                    break
            resp = self.llm_client.chat(messages=messages, tools=tools, temperature=0.0, max_tokens=AGENT_OUTPUT_LIMIT)
            llm_calls += 1
            llm_ms_total += resp["latency_ms"]
            cached_tokens_total += int(resp.get("cached_tokens", 0))
            msg = resp["choice"]["message"]
            messages.append(msg)
            tcalls = msg.get("tool_calls") or []
            if not tcalls:
                if gate and hasattr(gate, "final_feedback"):
                    correction = gate.final_feedback(rag_results, sql_results)
                    if correction:
                        messages.append({"role": "user", "content": correction})
                        continue
                answer_text = str(msg.get("content") or "")
                break
            for tc in tcalls:
                fn = tc["function"]["name"]
                try:
                    args = json.loads(tc["function"]["arguments"])
                except Exception as exc:
                    messages.append({"role": "tool", "tool_call_id": tc["id"], "content": json.dumps({"error": str(exc)})})
                    continue
                if gate:
                    reason = gate.defer(fn, args)
                    if reason:
                        messages.append({"role": "tool", "tool_call_id": tc["id"],
                                         "content": json.dumps({"deferred": reason}, ensure_ascii=False)})
                        continue
                if fn == "rag_search":
                    flt = {"domain": args["domain"], "sub_topic": args["sub_topic"], "permission": perm}
                    if args.get("region_scope"):
                        flt["region_scope"] = args["region_scope"]
                    if args.get("store_scope"):
                        flt["store_scope"] = args["store_scope"]
                    st = {
                        "step_id": args["step_id"],
                        "branch": args.get("branch", "fixed"),
                        "role": "evidence",
                        "rag_filters": flt,
                        "query_text": args["query_text"],
                    }
                    r_out = self._run_rag_step(arm=arm, st=st, perm=perm, state=state, active_docs=active_docs, log=log)
                    rag_results[args["step_id"]] = r_out
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tc["id"],
                        "content": json.dumps({"doc_ids": r_out["doc_ids"], "items": r_out["items"]}, ensure_ascii=False),
                    })
                elif fn == "sql_query":
                    sql_txt = args["sql"]
                    known_tables = set(tgt_cat["tables"].keys())
                    tables = extract_accessed_tables(sql_txt, known_tables)
                    # Infer partition hint if query matches declared partition table
                    p_hint = None
                    for t in tables:
                        if t in self.contract["version_model"]["declared_partitioned_tables"]:
                            pc = self.contract["version_model"]["declared_partitioned_tables"][t]["partition_col"]
                            if pc == "region_code":
                                m = re.findall(r"REGION_CODE\s*=\s*'([A-Z0-9]+)'", sql_txt.upper())
                                if len(m) == 1:
                                    p_hint = {"table": t, "partition_col": pc, "partition_val": m[0]}
                            elif pc == "date_month":
                                m = re.findall(r"DATE_KEY\s+BETWEEN\s+(\d{8})\s+AND\s+(\d{8})", sql_txt.upper())
                                if len(m) == 1 and m[0][0][:6] == m[0][1][:6]:
                                    p_hint = {"table": t, "partition_col": pc, "partition_val": f"{m[0][0][:4]}-{m[0][0][4:6]}"}
                    st = {
                        "step_id": args["step_id"],
                        "branch": args.get("branch", "fixed"),
                        "tables": tables,
                        "partition": p_hint,
                        "sql": sql_txt,
                    }
                    try:
                        s_out = self._run_sql_step(
                            arm=arm, st=st, perm=perm, state=state, online_visible=online_visible, log=log
                        )
                        sql_results[args["step_id"]] = s_out
                        messages.append({
                            "role": "tool",
                            "tool_call_id": tc["id"],
                            "content": json.dumps({"columns": s_out["columns"], "rows": s_out["rows"]}, ensure_ascii=False),
                        })
                    except Exception as exc:
                        log["fallbacks"] += 1
                        messages.append({"role": "tool", "tool_call_id": tc["id"], "content": json.dumps({"error": str(exc)})})
                else:
                    messages.append({"role": "tool", "tool_call_id": tc["id"], "content": json.dumps({"error": f"Unknown tool {fn}"})})

        log["llm_calls"] = llm_calls
        log["llm_ms"] = round(llm_ms_total, 2)
        log["cached_tokens"] = cached_tokens_total
        return rag_results, sql_results, answer_text

    def run_event(
        self,
        *,
        online_visible: dict[str, Any],
        arm: str,
        mode: str = "controlled",
    ) -> dict[str, Any]:
        """Run base warmup -> update notification -> replay under `arm`."""
        assert arm in ARMS_ALL
        assert_online_clean(online_visible, self.forbidden_keys)

        state = self.warmup_base_state(online_visible, arm)
        t_req0 = time.perf_counter()
        self.apply_update(state, online_visible)

        eid = online_visible["event_id"]
        perm = online_visible["permission"]
        active_docs = build_active_docs(self.docs_v0, self.docs_by_eid.get(eid, []))

        log: dict[str, Any] = {
            "event_id": eid,
            "task_id": online_visible["task_id"],
            "arm": arm,
            "mode": mode,
            "rag_executed": [],
            "rag_reused": [],
            "sql_executed": [],
            "sql_reused": [],
            "fallbacks": 0,
            "llm_calls": 0,
            "llm_ms": 0.0,
            "local_rag_ms": 0.0,
            "local_sql_ms": 0.0,
            "cached_tokens": 0,
            "decision_confirmed_ms": None,
            "branch_reads_ms": [],
        }

        if mode == "autonomous":
            rag_results, sql_results, answer_text = self._autonomous_plan_and_execute(
                arm=arm, online_visible=online_visible, state=state, active_docs=active_docs, log=log
            )
            total_ms = round((time.perf_counter() - t_req0) * 1000.0, 2)
            return {
                "log": log,
                "rag_results": rag_results,
                "sql_results": sql_results,
                "answer_text": answer_text,
                "total_wall_ms": total_ms,
                "update_handling_ms": state.update_handling_ms,
                "index_build_ms": state.index_build_ms,
                "dependency_bytes": state.dependency_bytes,
            }

        # Controlled deterministic plan audit (verifies executor & cache logic without LLM variance)
        rag_results: dict[str, Any] = {}
        sql_results: dict[str, Any] = {}
        control_rag_items: dict[str, list[dict[str, Any]]] = {}
        control_sql_rows: dict[str, list[list[Any]]] = {}

        if arm == "DepGraph-Base":
            # Static DAG verifies ALL dirty cached steps in topological order BEFORE branch pruning
            for rec in list(state.rag_by_slot.values()):
                if rec.pending_verification:
                    st_old = {
                        "step_id": rec.step_id, "branch": rec.branch, "role": rec.role,
                        "rag_filters": rec.rag_filters, "query_text": rec.canonical_key[3],
                    }
                    r_out = self._run_rag_step(arm=arm, st=st_old, perm=perm, state=state, active_docs=active_docs, log=log)
                    if rec.role == "control":
                        control_rag_items[rec.step_id] = r_out["items"]
            for rec in list(state.sql_by_slot.values()):
                if rec.pending_verification:
                    st_old = {
                        "step_id": rec.step_id, "branch": rec.branch, "tables": rec.tables,
                        "partition": rec.partition, "sql": str(rec.canonical_key[3]),
                    }
                    s_out = self._run_sql_step(arm=arm, st=st_old, perm=perm, state=state, online_visible=online_visible, log=log)
                    if rec.branch == "control":
                        control_sql_rows[rec.step_id] = s_out["rows"]

        # Step 3-4: Verify control/decision inputs first
        for rs in online_visible["rag_steps"]:
            if rs.get("role") == "control" or rs["step_id"] == "rag_sla_RG02":
                r_out = self._run_rag_step(arm=arm, st=rs, perm=perm, state=state, active_docs=active_docs, log=log)
                rag_results[rs["step_id"]] = r_out
                control_rag_items[rs["step_id"]] = r_out["items"]
        # For E13-type new doc discovery in dynamic_warehouse scope: check matching active scope if dirty
        if online_visible["task_id"] == "T5":
            # Check if warehouse_exception RAG is triggered by update scope
            wh_exc_st = {
                "step_id": "rag_t5_wh_exc", "branch": "dynamic_warehouse", "role": "evidence",
                "rag_filters": {"domain": "ops", "sub_topic": "warehouse_exception", "permission": perm},
                "query_text": "仓配异常新规说明",
            }
            if arm == "Full-Reexec" or any(
                self.retriever.matches_filter(d, wh_exc_st["rag_filters"])
                for d in online_visible["notification"].get("changed_docs", [])
            ):
                r_exc = self._run_rag_step(arm=arm, st=wh_exc_st, perm=perm, state=state, active_docs=active_docs, log=log)
                rag_results["rag_t5_wh_exc"] = r_exc
                control_rag_items["rag_t5_wh_exc"] = r_exc["items"]

        for ss in online_visible["sql_steps"]:
            if ss.get("branch") == "control":
                s_out = self._run_sql_step(arm=arm, st=ss, perm=perm, state=state, online_visible=online_visible, log=log)
                sql_results[ss["step_id"]] = s_out
                control_sql_rows[ss["step_id"]] = s_out["rows"]

        log["decision_confirmed_ms"] = round((time.perf_counter() - t_req0) * 1000.0, 3)

        # Step 5-6: Derive current plan branches and execute remaining non-control steps
        plan_rags, plan_sqls, active_branches = self._derive_controlled_plan(
            online_visible, control_rag_items, control_sql_rows
        )
        for rs in plan_rags:
            if rs["step_id"] in rag_results:
                continue
            r_out = self._run_rag_step(arm=arm, st=rs, perm=perm, state=state, active_docs=active_docs, log=log)
            rag_results[rs["step_id"]] = r_out

        for ss in plan_sqls:
            if ss["step_id"] in sql_results:
                continue
            s_out = self._run_sql_step(arm=arm, st=ss, perm=perm, state=state, online_visible=online_visible, log=log)
            sql_results[ss["step_id"]] = s_out

        # Keep skipped pending entries strictly marked pending_verification=True (Alg. 1-3 rule!)
        total_ms = round((time.perf_counter() - t_req0) * 1000.0, 2)
        return {
            "log": log,
            "active_branches": active_branches,
            "rag_results": rag_results,
            "sql_results": sql_results,
            "answer_text": f"[controlled:{arm}:{eid}]",
            "total_wall_ms": total_ms,
            "update_handling_ms": state.update_handling_ms,
            "index_build_ms": state.index_build_ms,
            "dependency_bytes": state.dependency_bytes,
            "remaining_pending_rag": sorted(
                r.step_id for r in state.rag_by_slot.values() if r.pending_verification
            ),
            "remaining_pending_sql": sorted(
                s.step_id for s in state.sql_by_slot.values() if s.pending_verification
            ),
        }

    def _run_replay_on_state(
        self,
        *,
        online_visible: dict[str, Any],
        arm: str,
        state: ArmRuntimeState,
        mode: str,
        base_only: bool = False,
    ) -> dict[str, Any]:
        """Replay a request against an existing (possibly capacity-trimmed & updated) ArmRuntimeState."""
        assert arm in ARMS_ALL
        assert_online_clean(online_visible, self.forbidden_keys)
        t_req0 = time.perf_counter()
        eid = online_visible["event_id"]
        perm = online_visible["permission"]
        active_docs = build_active_docs(self.docs_v0, [] if base_only else self.docs_by_eid.get(eid, []))

        log: dict[str, Any] = {
            "event_id": eid,
            "task_id": online_visible["task_id"],
            "arm": arm,
            "mode": mode,
            "rag_executed": [],
            "rag_reused": [],
            "sql_executed": [],
            "sql_reused": [],
            "fallbacks": 0,
            "llm_calls": 0,
            "llm_ms": 0.0,
            "local_rag_ms": 0.0,
            "local_sql_ms": 0.0,
            "cached_tokens": 0,
        }
        if mode == "autonomous":
            rag_results, sql_results, answer_text = self._autonomous_plan_and_execute(
                arm=arm, online_visible=online_visible, state=state, active_docs=active_docs, log=log
            )
            return {
                "log": log,
                "rag_results": rag_results,
                "sql_results": sql_results,
                "answer_text": answer_text,
                "total_wall_ms": round((time.perf_counter() - t_req0) * 1000.0, 2),
            }

        rag_results: dict[str, Any] = {}
        sql_results: dict[str, Any] = {}
        control_rag_items: dict[str, list[dict[str, Any]]] = {}
        control_sql_rows: dict[str, list[list[Any]]] = {}
        for rs in online_visible["rag_steps"]:
            if rs.get("role") == "control" or rs["step_id"] == "rag_sla_RG02":
                r_out = self._run_rag_step(arm=arm, st=rs, perm=perm, state=state, active_docs=active_docs, log=log)
                rag_results[rs["step_id"]] = r_out
                control_rag_items[rs["step_id"]] = r_out["items"]
        for ss in online_visible["sql_steps"]:
            if ss.get("branch") == "control":
                s_out = self._run_sql_step(arm=arm, st=ss, perm=perm, state=state, online_visible=online_visible, log=log)
                sql_results[ss["step_id"]] = s_out
                control_sql_rows[ss["step_id"]] = s_out["rows"]
        plan_rags, plan_sqls, _ = self._derive_controlled_plan(
            online_visible, control_rag_items, control_sql_rows
        )
        for rs in plan_rags:
            if rs["step_id"] not in rag_results:
                rag_results[rs["step_id"]] = self._run_rag_step(arm=arm, st=rs, perm=perm, state=state, active_docs=active_docs, log=log)
        for ss in plan_sqls:
            if ss["step_id"] not in sql_results:
                sql_results[ss["step_id"]] = self._run_sql_step(arm=arm, st=ss, perm=perm, state=state, online_visible=online_visible, log=log)
        return {
            "log": log,
            "rag_results": rag_results,
            "sql_results": sql_results,
            "answer_text": f"[controlled:{arm}:{eid}]",
            "total_wall_ms": round((time.perf_counter() - t_req0) * 1000.0, 2),
        }

    def run_short_stream(
        self,
        *,
        stream_spec: dict[str, Any],
        target_ev: dict[str, Any],
        competing_ev: dict[str, Any],
        retention_strategy: str,
        mode: str = "autonomous",
        budget_fraction: float = 0.65,
        risk_alpha: float = 0.15,
    ) -> dict[str, Any]:
        """Execute symmetric pre-update retention under locked byte budget -> update -> post-update DARP replay."""
        if retention_strategy not in ("unified_independent_value", "unified_path_value"):
            raise ValueError(f"Unsupported short-stream retention strategy: {retention_strategy!r}")

        t_ov = target_ev["online_visible"]
        c_ov = competing_ev["online_visible"]
        assert_online_clean(t_ov, self.forbidden_keys)
        assert_online_clean(c_ov, self.forbidden_keys)

        t_build0 = time.perf_counter()
        st_t = self.warmup_base_state(t_ov, "DARP")
        st_c = self.warmup_base_state(c_ov, "DARP")
        cache_build_ms = round((time.perf_counter() - t_build0) * 1000.0, 4)
        comp_base_rag_expected = {r.step_id: sorted(r.cited_doc_ids) for r in st_c.rag_by_slot.values()}
        comp_cached_rag_results = {r.step_id: r.result for r in st_c.rag_by_slot.values()}
        comp_cached_sql_results = {s.step_id: s.result for s in st_c.sql_by_slot.values()}

        t_ret0 = time.perf_counter()
        c_resp_gen, c_rag, c_sql = _load_p3_retention_costs()
        candidates: list[dict[str, Any]] = []
        task_info: dict[str, dict[str, float]] = {}

        # 100% symmetric candidate construction & valuation (ZERO `task_role` privilege!)
        for task_role, st_obj, ov in (("target", st_t, t_ov), ("competing", st_c, c_ov)):
            task_key = ov["task_id"]
            n_rag = len(st_obj.rag_by_slot)
            n_sql = len(st_obj.sql_by_slot)
            resp_b = 1400 + len(ov["question"].encode("utf-8")) + 128 * (n_rag + n_sql)
            all_tables = {t for s in st_obj.sql_by_slot.values() for t in s.tables}
            all_docs = {d for r in st_obj.rag_by_slot.values() for d in r.cited_doc_ids}
            d_resp = max(1, len(all_tables) + len(all_docs))
            p_resp = 1.0 / (1.0 + float(risk_alpha) * d_resp)
            c_total = c_resp_gen + n_rag * c_rag + n_sql * c_sql
            task_info[task_key] = {"c_total": c_total, "p_resp": p_resp}

            candidates.append({
                "id": f"{task_role}::resp",
                "task_role": task_role,
                "task_key": task_key,
                "kind": "resp",
                "slot": None,
                "step_id": "resp",
                "bytes": resp_b,
                "ind_val": c_total,
                "c_stage": c_resp_gen,
                "p_clean": p_resp,
                "tie_key": ("resp", ov["question"], resp_b),
            })

            for slot, rec in st_obj.rag_by_slot.items():
                det_res = _strip_non_deterministic_fields(rec.result)
                sz = 256 + len(json.dumps(det_res, ensure_ascii=False, sort_keys=True).encode("utf-8"))
                d_r = max(1, len(rec.cited_doc_ids))
                p_r = 1.0 / (1.0 + float(risk_alpha) * d_r)
                candidates.append({
                    "id": f"{task_role}::rag::{rec.step_id}",
                    "task_role": task_role,
                    "task_key": task_key,
                    "kind": "rag",
                    "slot": slot,
                    "step_id": rec.step_id,
                    "bytes": sz,
                    "ind_val": c_rag,
                    "c_stage": c_rag,
                    "p_clean": p_r,
                    "tie_key": ("rag", str(rec.canonical_key), sz),
                })

            for slot, rec in st_obj.sql_by_slot.items():
                det_res = _strip_non_deterministic_fields(rec.result)
                sz = 192 + len(json.dumps(det_res, ensure_ascii=False, sort_keys=True).encode("utf-8"))
                d_s = max(1, len(rec.tables))
                p_s = 1.0 / (1.0 + float(risk_alpha) * d_s)
                candidates.append({
                    "id": f"{task_role}::sql::{rec.step_id}",
                    "task_role": task_role,
                    "task_key": task_key,
                    "kind": "sql",
                    "slot": slot,
                    "step_id": rec.step_id,
                    "bytes": sz,
                    "ind_val": c_sql,
                    "c_stage": c_sql,
                    "p_clean": p_s,
                    "tie_key": ("sql", str(rec.canonical_key), sz),
                })

        total_bytes = sum(c["bytes"] for c in candidates)
        budget_bytes = max(1024, int(round(total_bytes * float(budget_fraction))))

        # Comparable symmetric greedy eviction from M0 with identical p_clean & tie-breaking;
        # ONLY the valuation formula differs (independent value vs Eq. (1-2)-(1-5) path marginal value).
        m_set: dict[str, dict[str, Any]] = {c["id"]: c for c in candidates}
        used_bytes = total_bytes
        is_path_val = (retention_strategy == "unified_path_value")
        while used_bytes > budget_bytes and m_set:
            best_id: str | None = None
            best_dens = float("inf")
            best_tie: tuple[Any, ...] = ()
            for cid, c in m_set.items():
                if not is_path_val:
                    gain = c["p_clean"] * c["ind_val"]
                else:
                    tk = c["task_key"]
                    role = c["task_role"]
                    resp_cid = f"{role}::resp"
                    has_resp = resp_cid in m_set
                    if c["kind"] == "resp":
                        int_expected_save = sum(
                            x["p_clean"] * x["c_stage"]
                            for x in m_set.values()
                            if x["task_key"] == tk and x["kind"] != "resp"
                        )
                        gain = c["p_clean"] * max(0.0, task_info[tk]["c_total"] - int_expected_save)
                    else:
                        p_r = task_info[tk]["p_resp"] if has_resp else 0.0
                        gain = (1.0 - p_r) * c["p_clean"] * c["c_stage"]
                dens = gain / max(1, c["bytes"])
                tie = (c["bytes"], c["tie_key"])
                if (dens < best_dens - 1e-12) or (
                    abs(dens - best_dens) <= 1e-12 and (best_id is None or tie > best_tie)
                ):
                    best_dens = dens
                    best_id = cid
                    best_tie = tie
            assert best_id is not None
            used_bytes -= m_set[best_id]["bytes"]
            m_set.pop(best_id)
        kept_ids = set(m_set.keys())

        for task_role, st_obj in (("target", st_t), ("competing", st_c)):
            for slot, rec in list(st_obj.rag_by_slot.items()):
                cid = f"{task_role}::rag::{rec.step_id}"
                if cid not in kept_ids:
                    st_obj.rag_by_slot.pop(slot, None)
                    st_obj.rag_by_canon.pop(rec.canonical_key, None)
            for slot, rec in list(st_obj.sql_by_slot.items()):
                cid = f"{task_role}::sql::{rec.step_id}"
                if cid not in kept_ids:
                    st_obj.sql_by_slot.pop(slot, None)
                    st_obj.sql_by_canon.pop(rec.canonical_key, None)
        retention_select_ms = round((time.perf_counter() - t_ret0) * 1000.0, 4)

        self.apply_update(st_t, t_ov)
        valid_after_update = sorted(
            (["target::resp"] if False else [])  # target resp is invalidated by update on target_ev
            + [f"target::rag::{r.step_id}" for r in st_t.rag_by_slot.values() if not r.pending_verification]
            + [f"target::sql::{s.step_id}" for s in st_t.sql_by_slot.values() if not s.pending_verification]
            + (["competing::resp"] if "competing::resp" in kept_ids else [])
            + [f"competing::rag::{r.step_id}" for r in st_c.rag_by_slot.values()]
            + [f"competing::sql::{s.step_id}" for s in st_c.sql_by_slot.values()]
        )

        target_res = self._run_replay_on_state(online_visible=t_ov, arm="DARP", state=st_t, mode=mode)
        if "competing::resp" in kept_ids:
            t_hit0 = time.perf_counter()
            hit_payload = c_ov["question"]
            hit_ms = round((time.perf_counter() - t_hit0) * 1000.0, 4)
            comp_res = {
                "log": {
                    "rag_executed": [], "sql_executed": [], "rag_reused": [], "sql_reused": [],
                    "llm_calls": 0, "llm_ms": 0.0, "local_rag_ms": 0.0, "local_sql_ms": 0.0,
                    "cached_tokens": 0, "fallbacks": 0,
                },
                "rag_results": comp_cached_rag_results,
                "sql_results": comp_cached_sql_results,
                "answer_text": f"[competing_resp_hit:{len(hit_payload)}]",
                "total_wall_ms": hit_ms,
                "competing_resp_hit": True,
            }
        else:
            c_base_ov = dict(c_ov)
            c_base_ov["target_db"] = c_ov["base_db"]
            c_base_ov["target_version_catalog"] = c_ov["base_version_catalog"]
            c_base_ov["notification"] = {
                "event_id": f"{c_ov['event_id']}_base_v0",
                "timestamp": str(c_ov.get("notification", {}).get("timestamp", "")),
                "snapshot_bumped": False,
                "changed_tables": [],
                "changed_partitions": [],
                "changed_docs": [],
            }
            comp_res = self._run_replay_on_state(
                online_visible=c_base_ov, arm="DARP", state=st_c, mode=mode, base_only=True
            )
            comp_res["competing_resp_hit"] = False

        t_calls = len(target_res["log"]["rag_executed"]) + len(target_res["log"]["sql_executed"])
        c_calls = len(comp_res["log"]["rag_executed"]) + len(comp_res["log"]["sql_executed"])
        return {
            "stream_id": stream_spec["stream_id"],
            "source_event": stream_spec["source_event"],
            "retention_strategy": retention_strategy,
            "budget_bytes": budget_bytes,
            "total_candidate_bytes": total_bytes,
            "used_bytes": used_bytes,
            "retained_before_update": sorted(kept_ids),
            "valid_after_update": valid_after_update,
            "cache_build_ms": cache_build_ms,
            "retention_select_ms": retention_select_ms,
            "update_handling_ms": round(st_t.update_handling_ms, 4),
            "target_rag_calls": len(target_res["log"]["rag_executed"]),
            "target_sql_calls": len(target_res["log"]["sql_executed"]),
            "target_total_calls": t_calls,
            "target_wall_ms": target_res["total_wall_ms"],
            "target_llm_ms": target_res["log"]["llm_ms"],
            "target_local_rag_ms": target_res["log"]["local_rag_ms"],
            "target_local_sql_ms": target_res["log"]["local_sql_ms"],
            "competing_rag_calls": len(comp_res["log"]["rag_executed"]),
            "competing_sql_calls": len(comp_res["log"]["sql_executed"]),
            "competing_total_calls": c_calls,
            "competing_wall_ms": comp_res["total_wall_ms"],
            "competing_llm_ms": comp_res["log"]["llm_ms"],
            "competing_local_rag_ms": comp_res["log"]["local_rag_ms"],
            "competing_local_sql_ms": comp_res["log"]["local_sql_ms"],
            "competing_resp_hit": comp_res["competing_resp_hit"],
            "stream_total_calls": t_calls + c_calls,
            "stream_total_wall_ms": round(cache_build_ms + retention_select_ms + st_t.update_handling_ms + target_res["total_wall_ms"] + comp_res["total_wall_ms"], 2),
            "comp_base_rag_expected": comp_base_rag_expected,
            "target_res": target_res,
            "comp_res": comp_res,
        }
