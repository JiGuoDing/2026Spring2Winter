"""Daily observations on the third disjoint set of 50,000 opening candidates.

The sealed sources cover only this cohort. The prior manifests and page IDs
are checked for disjointness, never joined to produce any query result.
"""
from hashlib import sha256
import json
from pathlib import Path

from chain import roster as chain
from expanded.wiki import CATALOG, HISTORY, _require, _verified, duckdb
from live import roster as live

DEFAULT_ROOT = HISTORY / "results/scale_sources"
MANIFEST_SHA256 = "ab817bfc2c9d8cc71424bd04af5b8565a6984d6521ad8d19175738cf4614d708"
# Independent pins from review_status1524.json and childguard1524.json.
FRAME_SHA256 = "ec8fe4bceb5baeb60a84b77a90aa762c643b69ff8a7fad46190d9e8491e6df9b"
SCOPE = "cohort"
SIZE = chain.SIZE
ENTRIES = chain.ENTRIES


def _inputs(folder):
    name = "universe_manifest.json"
    manifest = json.loads(_verified(folder / name, MANIFEST_SHA256))
    spec = manifest["source"]["spec"]
    _require(manifest["snapshot"] == "2025-02-01T00:00:00Z" and
             manifest["candidate_checkpoint"] == spec["candidate_checkpoint"] == 1524 and
             spec["frame"] == FRAME_SHA256 and spec["candidates"] == 6_948_818 and
             spec["requested"] == SIZE and spec["excluded"] == [57290653, 57354113] and
             spec["original"] == CATALOG["source_sha256"]["bizsource420/pages.parquet"] and
             manifest["official_million_draw"] is False, "Unexpected candidate roster")
    _require(set(manifest["tables"]) == set(live.SCHEMAS), "Unexpected observation tables")
    paths = {}
    sources = {"results/scale_sources/" + name: MANIFEST_SHA256}
    for table, item in manifest["tables"].items():
        filename = f"universe_{table}.parquet"
        _require(item["file"] == filename, "Unexpected observation filename")
        _verified(folder / filename, item["sha256"])
        sources["results/scale_sources/" + filename] = item["sha256"]
        paths[table] = str(folder / filename)
    return manifest, paths, sources


def _check_previous(db, spec, sources):
    # The first 12,596 pages lie entirely inside the interval already
    # rejected by live.Backend._load. Verify both later ID lists directly.
    seen = set()
    for prior, stem, prefix, receipt, pages in (
            (live, "objects", "", "live_hash", "prior_ids"),
            (chain, "universe", "results/chain_sources/", "chain_hash", "second_ids")):
        checksum = prior.MANIFEST_SHA256
        manifest = stem + "_manifest.json"
        old = json.loads(_verified(prior.DEFAULT_ROOT / manifest, checksum))
        _require(spec[receipt] == checksum and spec[pages] == old["id_list_sha256"],
                 "Wrong exclusion receipt")
        source = old["source"]["spec"]
        _require(spec["days"] == source["days"] and spec["months"] == source["months"],
                 "Inconsistent historical source partitions")
        filename = stem + "_pages.parquet"
        path = prior.DEFAULT_ROOT / filename
        page_hash = old["tables"]["pages"]["sha256"]
        _verified(path, page_hash)
        sources[prefix + manifest] = checksum
        sources[prefix + filename] = page_hash
        ids = [i for i, in db.execute("SELECT page_id FROM read_parquet(?) ORDER BY page_id",
                                      [str(path)]).fetchall()]
        body = "".join(f"{i}\n" for i in ids)
        _require(sha256(body.encode()).hexdigest() == spec[pages] and len(ids) == SIZE and
                 len(set(ids)) == SIZE and seen.isdisjoint(ids), "Invalid prior membership")
        seen.update(ids)
    return seen


class _Daily(live.Backend):
    """Use the live loader and SQL checks on the new files in a separate DB."""
    def __init__(self, folder):
        self.root = folder
        self.manifest, paths, self.source_hashes = _inputs(folder)
        policy = "results/filing_business_v1.json"
        self.rules = json.loads(_verified(HISTORY / policy, CATALOG["receipt_sha256"][policy]))["report"]["rules"]
        self.sql_hashes = {t: item["sql_sha256"] for t, item in ENTRIES.items()}
        self.queries = {}
        for tool, item in ENTRIES.items():
            sql = (HISTORY / "business" / item["sql_file"]).read_text(encoding="utf8")
            _require(sha256(sql.encode()).hexdigest() == self.sql_hashes[tool], f"SQL drift: {tool}")
            self.queries[tool] = sql
        self.db = duckdb.connect(":memory:", config={"threads": 1, "memory_limit": "512MB",
                                                     "max_temp_directory_size": "0B"})
        self.reference = None
        try:
            self._load(paths)
            previous = _check_previous(self.db, self.manifest["source"]["spec"], self.source_hashes)
            _require(self.roster.isdisjoint(previous), "Page belongs to a previous cohort")
            self.reference = live.Reference(paths, self.roster)
        except BaseException:
            self.close()
            raise


class Backend(chain.Backend):
    """Single public scope. Ordered follow-ups share db and reference.scope(ids)."""
    def __init__(self, root=None):
        self.root = DEFAULT_ROOT if root is None else Path(root)
        if (self.root / "results/scale_sources/universe_manifest.json").is_file():
            self.root = self.root / "results/scale_sources"
        engine = self._daily = _Daily(self.root)
        self.db, self.reference = engine.db, engine.reference
        self.manifest, self.source_hashes = engine.manifest, engine.source_hashes
        self.sql_hashes, self.queries, self.rules = engine.sql_hashes, engine.queries, engine.rules
        self.roster = engine.roster
        self.groups = {SCOPE: self.roster}
        self.scope_hashes = {SCOPE: engine.scope_hashes[live.SCOPE]}

    def execute(self, tool, params, at, tenant, scope=SCOPE):
        _require(scope == SCOPE, "Expected cohort scope")
        out = self._daily.execute(tool, params, at, tenant)
        out["scope"] = scope
        if out["snapshot"]:
            _require(out["scope_sha256"] == self.scope_hashes[scope], "Incorrect scope digest")
            out["snapshot"] = "wiki-cohort-v1/" + out["as_of"][:10]
        return out
