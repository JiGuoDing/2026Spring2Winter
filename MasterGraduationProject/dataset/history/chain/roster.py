"""The second disjoint 50,000-page observation scope for daily Wikimedia SQL.

The public scope name is `universe`. It describes the new cohort alone.
Both its rows and its independent reference data use the same day-release
contract as the first live extension. No prior cohort contributes facts.
"""
from hashlib import sha256
import json
from pathlib import Path

from expanded.wiki import CATALOG, HISTORY, _require, _verified, duckdb
from live import roster as live

DEFAULT_ROOT = HISTORY / "results/chain_sources"
MANIFEST_SHA256 = "a24e68ea8d8ae791bff83f0b025a911fad16be3e68ab71c714a1ebd9e43439b6"
SCOPE = "universe"
SIZE = live.SIZE
ENTRIES = live.ENTRIES


def _inputs(folder):
    filename = "universe_manifest.json"
    manifest = json.loads(_verified(folder / filename, MANIFEST_SHA256))
    _require(manifest["snapshot"] == "2025-02-01T00:00:00Z" and
             manifest["candidate_checkpoint"] == 1428, "Unexpected opening cohort")
    _require(set(manifest["tables"]) == set(live.SCHEMAS), "Unexpected daily projections")
    sources = {"results/chain_sources/" + filename: MANIFEST_SHA256}
    paths = {}
    for name, spec in manifest["tables"].items():
        filename = f"universe_{name}.parquet"
        _require(spec["file"] == filename, "Unexpected input filename")
        _verified(folder / filename, spec["sha256"])
        sources["results/chain_sources/" + filename] = spec["sha256"]
        paths[name] = str(folder / filename)
    return manifest, paths, sources


class _Daily(live.Backend):
    """Reuse the pinned live loader, SQL execution, policy and independent checks."""
    def __init__(self, folder):
        self.root = folder
        self.manifest, paths, self.source_hashes = _inputs(folder)
        policy = "results/filing_business_v1.json"
        self.rules = json.loads(_verified(HISTORY / policy, CATALOG["receipt_sha256"][policy]))["report"]["rules"]
        self.sql_hashes = {name: entry["sql_sha256"] for name, entry in ENTRIES.items()}
        self.queries = {}
        for name, entry in ENTRIES.items():
            sql = (HISTORY / "business" / entry["sql_file"]).read_text(encoding="utf8")
            _require(sha256(sql.encode()).hexdigest() == self.sql_hashes[name], f"SQL drift: {name}")
            self.queries[name] = sql
        self.db = duckdb.connect(":memory:", config={"threads": 1, "memory_limit": "512MB",
                                                     "max_temp_directory_size": "0B"})
        self.reference = None
        try:
            # The live loader also rejects every page in the original ID
            # interval. Check the other, non-contiguous scope separately.
            self._load(paths)
            prior = live.DEFAULT_ROOT / "objects_pages.parquet"
            receipt = json.loads(_verified(live.DEFAULT_ROOT / "objects_manifest.json", live.MANIFEST_SHA256))
            prior_hash = receipt["tables"]["pages"]["sha256"]
            _verified(prior, prior_hash)
            self.source_hashes["objects_pages.parquet"] = prior_hash
            self.source_hashes["objects_manifest.json"] = live.MANIFEST_SHA256
            overlap = self.db.execute("""SELECT count(*) FROM raw_pages
                SEMI JOIN read_parquet(?) USING(page_id)""", [str(prior)]).fetchone()
            _require(overlap == (0,), "Overlapping extension and universe cohorts")
            self.reference = live.Reference(paths, self.roster)
        except BaseException:
            self.close()
            raise


class Backend:
    """Expose one scope. Chain steps read db views and reference.scope(ids).

    Execute the parent growth_top first on this same worker. The DuckDB
    views retain its authorized UTC day-start clock. Both SQL and Python
    followers must use the parent's half-open dates and ordered page IDs.
    """
    def __init__(self, root=None):
        self.root = DEFAULT_ROOT if root is None else Path(root)
        if (self.root / "results/chain_sources/universe_manifest.json").is_file():
            self.root = self.root / "results/chain_sources"
        engine = self._daily = _Daily(self.root)
        self.db, self.reference = engine.db, engine.reference
        self.manifest, self.source_hashes = engine.manifest, engine.source_hashes
        self.sql_hashes, self.queries, self.rules = engine.sql_hashes, engine.queries, engine.rules
        self.roster = engine.roster
        self.groups = {SCOPE: self.roster}
        self.scope_hashes = {SCOPE: engine.scope_hashes[live.SCOPE]}

    def execute(self, tool, params, at, tenant, scope=SCOPE):
        _require(scope == SCOPE, "Expected universe scope")
        result = self._daily.execute(tool, params, at, tenant)
        # The inherited engine uses "extension" as its private single-scope
        # key. The ID digest, SQL and row hashes all cover the new partition.
        result["scope"] = scope
        if result["snapshot"]:
            _require(result["scope_sha256"] == self.scope_hashes[scope], "Incorrect scope digest")
            result["snapshot"] = "wiki-universe-v1/" + result["as_of"][:10]
        return result

    def close(self):
        self._daily.close()
