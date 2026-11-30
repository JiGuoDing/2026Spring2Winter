"""构建 100k 块扩容语料的上下文增强块级向量索引（dataset-v0.9.0，确定性 ONNX CPU 增量编码）。

增量复用策略：
  - 直接复用既有 embeddings/chunk_embeddings.npz 的全部 13,770 块向量（零重复计算，逐字节一致）；
  - 仅对 knowledge/scale/docs_scale_100k.jsonl 中新增的 ~86,400 块运行 Xenova/bge-small-zh-v1.5 ONNX 批量长度排序编码；
  - 合并落盘至 dataset/embeddings/scale/chunk_embeddings_100k.npz（不入 Git）与 meta.json（入 Git 与 MANIFEST.json）。
"""
from __future__ import annotations

import io as pyio
import sys
import time
import zipfile
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common import io  # noqa: E402

CACHE_DIR = ROOT / "embeddings" / "cache" / "Xenova--bge-small-zh-v1.5"
ONNX_PATH = CACHE_DIR / "onnx" / "model.onnx"
TOK_PATH = CACHE_DIR / "tokenizer.json"
CORE_NPZ = ROOT / "embeddings" / "chunk_embeddings.npz"
SCALE_DOCS = ROOT / "knowledge" / "scale" / "docs_scale_100k.jsonl"
OUT_DIR = ROOT / "embeddings" / "scale"
OUT_NPZ = OUT_DIR / "chunk_embeddings_100k.npz"
OUT_META = OUT_DIR / "meta.json"

MAX_LEN = 256
BATCH_SIZE = 128


def contextual_text(doc: dict, chunk: dict) -> str:
    return (
        f"[{doc['doc_type']} | {doc['domain']} | {doc['doc_id']}@v{doc['version']} | {doc['permission']}] "
        f"{chunk['text']}"
    )


def save_deterministic_npz(path: Path, arrays: dict[str, np.ndarray]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name in sorted(arrays):
            buf = pyio.BytesIO()
            np.save(buf, arrays[name], allow_pickle=False)
            zi = zipfile.ZipInfo(f"{name}.npy", date_time=(1980, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(zi, buf.getvalue())


def encode_texts(texts: list[str], batch_size: int = BATCH_SIZE) -> np.ndarray:
    assert ONNX_PATH.is_file() and TOK_PATH.is_file(), f"缺少本地缓存模型: {CACHE_DIR}"
    tok = Tokenizer.from_file(str(TOK_PATH))
    tok.enable_truncation(max_length=MAX_LEN)
    tok.enable_padding(pad_id=0, pad_token="[PAD]")

    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 8
    opts.inter_op_num_threads = 1
    sess = ort.InferenceSession(str(ONNX_PATH), sess_options=opts, providers=["CPUExecutionProvider"])
    in_names = {i.name for i in sess.get_inputs()}

    n = len(texts)
    order = sorted(range(n), key=lambda i: (len(texts[i]), i))
    out = np.empty((n, 512), dtype=np.float32)
    t0 = time.perf_counter()
    for start in range(0, n, batch_size):
        idxs = order[start : start + batch_size]
        batch = [texts[i] for i in idxs]
        encs = tok.encode_batch(batch)
        input_ids = np.array([e.ids for e in encs], dtype=np.int64)
        attn_mask = np.array([e.attention_mask for e in encs], dtype=np.int64)
        feeds = {"input_ids": input_ids, "attention_mask": attn_mask}
        if "token_type_ids" in in_names:
            feeds["token_type_ids"] = np.zeros_like(input_ids, dtype=np.int64)
        hidden = sess.run(None, feeds)[0]
        cls = hidden[:, 0, :].astype(np.float32)
        norms = np.linalg.norm(cls, axis=1, keepdims=True)
        cls /= np.maximum(norms, 1e-12)
        for j, orig_i in enumerate(idxs):
            out[orig_i] = cls[j]
        done = min(n, start + batch_size)
        if done % 8192 == 0 or done == n:
            elapsed = time.perf_counter() - t0
            rate = done / max(elapsed, 1e-6)
            eta = (n - done) / max(rate, 1e-6)
            print(f"  已编码新增块 {done:,}/{n:,} ({elapsed:.1f}s | {rate:.1f} chunks/s | ETA {eta:.0f}s)", flush=True)
    return out


def main() -> int:
    t0 = time.perf_counter()
    assert CORE_NPZ.is_file(), f"缺少核心块向量: {CORE_NPZ}"
    assert SCALE_DOCS.is_file(), f"缺少扩容语料: {SCALE_DOCS}"

    core_z = np.load(CORE_NPZ, allow_pickle=False)
    core_keys = [str(k) for k in core_z["chunk_keys"]]
    core_emb = core_z["embeddings"].astype(np.float32)
    core_map = {k: i for i, k in enumerate(core_keys)}
    print(f"加载既有核心块向量: {len(core_keys):,} 块", flush=True)

    all_keys: list[str] = []
    all_cids: list[str] = []
    all_dids: list[str] = []
    all_perms: list[str] = []
    all_vers: list[int] = []
    new_positions: list[int] = []
    new_texts: list[str] = []
    reuse_positions: list[tuple[int, int]] = []

    for doc in io.read_jsonl(SCALE_DOCS):
        ver = int(doc["version"])
        did = doc["doc_id"]
        perm = doc["permission"]
        for ch in doc["chunks"]:
            cid = ch["chunk_id"]
            k = f"{did}@v{ver}::{cid}"
            pos = len(all_keys)
            all_keys.append(k)
            all_cids.append(cid)
            all_dids.append(did)
            all_perms.append(perm)
            all_vers.append(ver)
            ci = core_map.get(k)
            if ci is not None:
                reuse_positions.append((pos, ci))
            else:
                new_positions.append(pos)
                new_texts.append(contextual_text(doc, ch))

    total = len(all_keys)
    print(f"总计 {total:,} 块（直接复用 {len(reuse_positions):,} 块，待编码新增 {len(new_texts):,} 块）", flush=True)

    full_emb = np.empty((total, 512), dtype=np.float32)
    for dst_i, src_i in reuse_positions:
        full_emb[dst_i] = core_emb[src_i]

    if new_texts:
        new_emb = encode_texts(new_texts)
        for dst_i, vec in zip(new_positions, new_emb):
            full_emb[dst_i] = vec

    save_deterministic_npz(
        OUT_NPZ,
        {
            "chunk_keys": np.array(all_keys, dtype="<U64"),
            "chunk_ids": np.array(all_cids, dtype="<U32"),
            "doc_ids": np.array(all_dids, dtype="<U28"),
            "permissions": np.array(all_perms, dtype="<U12"),
            "versions": np.array(all_vers, dtype=np.int32),
            "embeddings": full_emb,
        },
    )
    elapsed = time.perf_counter() - t0
    size_mb = OUT_NPZ.stat().st_size / (1024 * 1024)
    meta = {
        "dataset_version": "0.9.0",
        "model": "Xenova/bge-small-zh-v1.5 (ONNX float32 L2-normalized)",
        "source_docs": "knowledge/scale/docs_scale_100k.jsonl",
        "output_file": "embeddings/scale/chunk_embeddings_100k.npz",
        "total_chunks": total,
        "reused_core_chunks": len(reuse_positions),
        "newly_encoded_chunks": len(new_texts),
        "dim": 512,
        "size_mb": round(size_mb, 2),
        "build_seconds": round(elapsed, 2),
        "sha256": io.sha256_file(OUT_NPZ),
    }
    io.write_json(OUT_META, meta)
    print(f"完成 100k 块向量索引：{OUT_NPZ} ({total:,} × 512, {size_mb:.1f} MB, 总耗时 {elapsed:.1f}s)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
