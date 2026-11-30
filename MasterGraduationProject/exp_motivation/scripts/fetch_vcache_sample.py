"""从 HuggingFace 官方仓库拉取 vCache 语义缓存标准评测集样本并统计真实 resp 复用率。"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "data" / "external_benchmarks"
OUT.mkdir(parents=True, exist_ok=True)


def get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def fetch_stream(dataset: str, max_rows: int = 2000) -> tuple[int, list[dict]]:
    sp = get_json(f"https://datasets-server.huggingface.co/splits?dataset={urllib.parse.quote(dataset)}")
    s0 = sp["splits"][0]
    cfg, split = s0["config"], s0["split"]
    rows: list[dict] = []
    total = 0
    offset = 0
    while offset < max_rows:
        qs = urllib.parse.urlencode({"dataset": dataset, "config": cfg, "split": split, "offset": offset, "length": 100})
        d = get_json(f"https://datasets-server.huggingface.co/rows?{qs}")
        total = int(d.get("num_rows_total", 0))
        batch = [x["row"] for x in d.get("rows", [])]
        if not batch:
            break
        rows.extend(batch)
        offset += len(batch)
        if len(batch) < 100:
            break
    return total, rows


def main() -> int:
    for ds, fname in [
        ("vCache/SemBenchmarkLmArena", "vcache_lmarena_2000.json"),
        ("vCache/SemBenchmarkSearchQueries", "vcache_search_2000.json"),
    ]:
        total, rows = fetch_stream(ds, max_rows=2000)
        (OUT / fname).write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
        cols = list(rows[0].keys()) if rows else []
        print(f"{ds}: total={total}, fetched={len(rows)}, cols={cols}")
        if rows:
            print("  sample:", {k: str(v)[:50] for k, v in rows[0].items()})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
