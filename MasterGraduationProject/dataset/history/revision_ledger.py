"""Optional local sidecars for exact opening revision checks. Never edit an earlier checkpoint."""
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path


def enabled(home):
    setting = os.getenv("WM_REVISION_LEDGER")
    if setting is not None:
        return setting == "1"
    flag = home / "enable_revision_ledger_v1"
    return flag.is_file() and flag.read_text(encoding="utf-8-sig").strip() == "v1"


def _digest(obj):
    return sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _checksum(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def _binding(entries, catalog, report):
    # _opening_sha256 is the digest checked against each .done receipt by
    # body_checkpoint in this invocation, not a value taken from the cache.
    inputs = [[r["job"], r["file"], r["sha256"], r["proof_sha256"],
               r["_opening_sha256"], r["counts"]["opening_rows"]] for r in entries]
    return _digest([inputs, catalog, report])


def _require(ok):
    if not ok:
        raise ValueError("incomplete revision index")


class RevisionLedger:
    """One immutable seed followed by one immutable revision column per 24 packs.

    Old files are used only if every sidecar through the seed is intact and the
    preceding checkpoint still matches its freshly verified sources and routes.
    A missing or damaged cache means a full rebuild. Duplicate revisions and
    changed authoritative inputs are integrity errors, never cache misses.
    """

    def __init__(self, home, entries, prior_catalog, previous):
        self.root = Path(home) / "revision_ledger_v1"
        self.entries = entries
        self.end = previous["archive_count"] + 24
        self.previous_rows = previous["counts"]["opening_rows"]
        self.new_rows = sum(r["counts"]["opening_rows"] for r in entries[-24:])
        self.current = self.root / str(self.end)
        self.parts = []
        self.parent = None
        self.draft = None
        if len(entries) != self.end or previous["months"] != 18:
            raise AssertionError("unexpected revision checkpoint")
        binding = _binding(entries[:-24], prior_catalog, previous)
        try:
            self._load(binding)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            self.parts = []
            self.parent = None
            print("revision cache unavailable, using full verification:", str(exc)[:170], flush=True)

    def _load(self, binding):
        end = self.end - 24
        link = None
        remaining = self.previous_rows
        while end > 0:
            folder = self.root / str(end)
            manifest = json.loads((folder / "ledger.json").read_bytes())
            _require(isinstance(manifest, dict))
            sign = manifest.pop("sha256")
            _require(sign == _digest(manifest) and (link is None or sign == link))
            _require(manifest["version"] == 1 and manifest["end"] == end)
            if link is None:
                if manifest["binding"] != binding:
                    raise AssertionError("prior revision sources, report or routing changed")
                self.parent = sign
            _require(manifest["total_rows"] == remaining)
            size = manifest["part_rows"]
            _require(type(size) is int and 0 <= size <= remaining)
            part = folder / "all_opening_ids.parquet"
            _require(_checksum(part) == manifest["parquet_sha256"])
            self.parts.append(part.as_posix())
            remaining -= size
            link = manifest["parent"]
            if link is None:
                _require(remaining == 0)
                return
            _require(isinstance(link, str) and len(link) == 64)
            end -= 24
        raise ValueError("missing revision seed")

    def check_new(self, conn, total):
        """Inductively validate uniqueness of the union including every tied row."""
        if not self.parts or total != self.previous_rows + self.new_rows:
            raise AssertionError("wrong revision row count")
        count = conn.execute("select count(*),count(rev) from xml").fetchone()
        if count != (self.new_rows, self.new_rows):
            raise AssertionError("missing new revision")
        old = conn.execute("select count(*) from read_parquet(?)", [self.parts]).fetchone()[0]
        if old != self.previous_rows:
            raise AssertionError("wrong previous ledger row count")
        # Keep the exact count-distinct and hash-build side within the 380 MB
        # checkpoint budget. Never compare hashes in place of revision numbers.
        buckets = max(1, (self.new_rows + 599999) // 600000)
        checked = 0
        for k in range(buckets):
            new = f"select rev from xml where hash(rev)%{buckets}={k}"
            size, unique = conn.execute(f"select count(*), count(distinct rev) from ({new})").fetchone()
            if size != unique:
                raise AssertionError("duplicate revision in new opening files")
            overlap = conn.execute(f"""select 1 from read_parquet(?) previous
                semi join ({new}) incoming using(rev) limit 1""", [self.parts]).fetchone()
            if overlap is not None:
                raise AssertionError("revision already present in previous opening files")
            checked += size
        if checked != self.new_rows:
            raise AssertionError("incomplete revision partitions")

    def stage(self, conn):
        """Call only after passing the full check or check_new. No marker until commit."""
        import duckdb
        try:
            self.current.mkdir(parents=True, exist_ok=False)
            path = self.current / "all_opening_ids.parquet"
            query = "select rev from xml"
            if not self.parts:
                query += " union all select rev from old_revs"
            size = self.new_rows if self.parts else self.previous_rows + self.new_rows
            conn.execute(f"copy ({query}) to ? (format parquet,compression zstd)", [path.as_posix()])
            actual = conn.execute("select count(*), count(rev) from read_parquet(?)",
                                  [path.as_posix()]).fetchone()
            _require(actual == (size, size))
            self.draft = dict(version=1, end=self.end, parent=self.parent, part_rows=size,
                              total_rows=self.previous_rows+self.new_rows, parquet_sha256=_checksum(path))
        except (OSError, ValueError, duckdb.Error) as exc:
            print("revision sidecar not staged:", str(exc)[:170], flush=True)

    def commit(self, catalog, report):
        if self.draft is None:
            return
        _require(report["counts"]["opening_rows"] == self.draft["total_rows"])
        meta = dict(self.draft, binding=_binding(self.entries, catalog, report))
        try:
            with (self.current / "ledger.json").open("x", encoding="utf8") as f:
                json.dump(dict(meta, sha256=_digest(meta)), f, indent=2)
        except OSError as exc:
            print("revision sidecar not signed:", str(exc)[:170], flush=True)
