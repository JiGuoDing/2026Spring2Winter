"""Build and cross-check the daily inputs; never rewrite prior artifacts."""
from datetime import date, timedelta
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys

HISTORY = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HISTORY))
from expanded.wiki import CATALOG, DEFAULT_ROOT, _verified, _require, duckdb
from live.daily_pull import OUT, INPUT


def _save(path, data):
    if path.exists():
        _require(path.read_bytes() == data, "new output directory required if content changes")
    else:
        with path.open("xb") as f:
            f.write(data)


def build(root=DEFAULT_ROOT, folder=OUT):
    capture = (folder / "daily_capture.json.gz").read_bytes()
    raw = json.loads(gzip.decompress(capture))
    receipt = json.loads(_verified(HISTORY / "results/febdays540.json", INPUT))["report"]
    pins = {k: receipt["inputs"][k] for k in ("jan", "feb", "days")}
    pins.update(pages=receipt["inputs"]["facts"]["pages"]["sha256"],
                edits=receipt["tables"]["edits"]["sha256"])
    _require(raw["source"] == pins and set(raw["days"]) == set(pins["days"]), "unverified capture")
    report = dict(input_pins=pins, inputs_sha256=INPUT, capture_sha256=sha256(capture).hexdigest(),
                  extractor_sha256=sha256((HISTORY / "live/daily_pull.py").read_bytes()).hexdigest(),
                  source_duckdb=raw["duckdb"], build_duckdb=duckdb.__version__,
                  source_host="gpu04", eligibility_changed=False, missing_imputed=False,
                  files={}, prior={}, day_statistics={})
    with duckdb.connect(":memory:", config={"threads": 1, "memory_limit": "512MB",
                                            "max_temp_directory_size": "0B"}) as c:
        for table, rel in {"roster":"bizsource420/pages.parquet", "edits":"febdays540/edits.parquet",
                           "traffic":"febdays540/traffic.parquet", "prior_cells":"daymatch420/cells.parquet",
                           "prior_size":"bizmore420/edit_size.parquet"}.items():
            digest = CATALOG["source_sha256"][rel]
            _verified(root / rel, digest)
            report["prior"][rel] = digest
            c.execute(f"CREATE TABLE {table} AS FROM read_parquet(?)", [str(root / rel)])
        c.execute("""CREATE TEMP TABLE evidence(day_utc DATE, page_id BIGINT, exact_visits BIGINT,
                     unnumbered BIGINT, other_id BIGINT, alias_visits BIGINT)""")
        for index, key in enumerate(sorted(raw["days"])):
            day = date(2025, 1, 17) + index * timedelta(days=1)
            day_data = raw["days"][key]
            m = pins["days"][key]
            _require(key == day.strftime("%Y%m%d") and day_data["stats"][:2] == [m["rows"], m["visits"]]
                     and day_data["stats"][-1] == 0, "daily totals")
            report["day_statistics"][key] = dict(zip(
                ["rows", "visits", "missing_id_rows", "zero_rows", "bad_rows"], day_data["stats"], strict=True))
            c.execute("""INSERT INTO evidence SELECT ?::DATE, unnest(?::BIGINT[]), unnest(?::BIGINT[]),
                         unnest(?::BIGINT[]), unnest(?::BIGINT[]), unnest(?::BIGINT[])""",
                      [day, *map(list, zip(*day_data["matches"], strict=True))])
        c.execute("""
            CREATE TABLE cells AS SELECT page_id, day_utc, day_utc + INTERVAL 2 DAY AS ready,
                exact_visits, unnumbered, other_id, alias_visits,
                CASE WHEN exact_visits>0 THEN 'direct_positive'
                     WHEN exact_visits=0 THEN 'direct_zero'
                     WHEN other_id IS NOT NULL THEN 'other_id'
                     WHEN alias_visits IS NOT NULL THEN 'other_title'
                     WHEN unnumbered IS NOT NULL THEN 'missing_id_only'
                     ELSE 'no_row' END AS state
            FROM (SELECT page_id, t.d::DATE AS day_utc FROM roster
                  CROSS JOIN generate_series(DATE '2025-01-17', DATE '2025-02-26', INTERVAL 1 DAY) t(d))
            LEFT JOIN evidence USING (page_id,day_utc);
        """)
        c.execute("""CREATE TABLE edit_size AS SELECT e.*,v.nbytes FROM edits e JOIN (
            SELECT unnest(?::BIGINT[]) AS rev, unnest(?::BIGINT[]) AS nbytes) v USING(rev)""",
                  list(map(list, zip(*raw["sizes"], strict=True))))

        checks = {
            "cells": ("SELECT count(*),count(DISTINCT(page_id,day_utc)) FROM cells", (12596*41,)*2),
            "edit_size": ("SELECT count(*),count(DISTINCT rev) FROM edit_size", (1893,)*2),
            "out_of_scope": ("SELECT count(*) FROM evidence ANTI JOIN roster USING(page_id)", (0,)),
            "traffic_difference": ("""SELECT count(*) FROM cells FULL JOIN traffic USING(page_id,day_utc)
                  WHERE exact_visits IS DISTINCT FROM visits OR (visits IS NOT NULL AND
                  cells.ready IS DISTINCT FROM traffic.ready)""", (0,)),
            "first_14_cell_difference": ("""SELECT count(*) FROM (
                   SELECT * EXCLUDE (ready) FROM cells WHERE day_utc<'2025-01-31'
                   ) a FULL JOIN prior_cells b USING(page_id,day_utc)
                   WHERE (a.exact_visits,a.unnumbered,a.other_id,a.alias_visits,a.state)
                   IS DISTINCT FROM (b.exact_visits,b.unnumbered,b.other_id,b.alias_visits,b.state)""", (0,)),
            "first_14_edit_difference": ("""SELECT count(*) FROM (
                   SELECT * FROM edit_size WHERE ts<'2025-01-31'
                   ) a FULL JOIN prior_size b USING(rev)
                   WHERE (a.page_id,a.ts,a.parent,a.nbytes)
                   IS DISTINCT FROM (b.page_id,b.ts,b.parent,b.nbytes)""", (0,)),
        }
        report["checks"] = {}
        for name, (sql, expected) in checks.items():
            actual = c.execute(sql).fetchone()
            _require(actual == expected, f"{name} mismatch: {actual}")
            report["checks"][name] = list(actual)
        report["states"] = dict(c.execute("SELECT state,count(*) FROM cells GROUP BY state").fetchall())
        report["missing_size"] = c.execute("SELECT count(*) FROM edit_size WHERE nbytes IS NULL").fetchone()[0]
        for table, keys in [("cells", "day_utc,page_id"), ("edit_size", "ts,rev")]:
            path = folder / ("daily_" + table + ".parquet")
            if path.exists():
                # A rerun must reconcile both multisets, including NULLs.
                c.execute(f"CREATE TABLE previous_{table} AS FROM read_parquet(?)", [str(path)])
                for left, right in [(table, "previous_" + table), ("previous_" + table, table)]:
                    _require(c.execute(f"FROM {left} EXCEPT ALL FROM {right}").fetchone() is None,
                             f"refuse to overwrite {path.name}")
            else:
                c.execute(f"COPY (FROM {table} ORDER BY {keys}) TO ? (FORMAT PARQUET,COMPRESSION ZSTD)", [str(path)])
            report["files"][path.name] = sha256(path.read_bytes()).hexdigest()
        target = folder / "daily_manifest.json"
        _save(target, (json.dumps(report, indent=2, sort_keys=True) + "\n").encode())
    print(report["checks"], report["states"], report["missing_size"])
    print(sha256(target.read_bytes()).hexdigest())


if __name__ == "__main__":
    build()
