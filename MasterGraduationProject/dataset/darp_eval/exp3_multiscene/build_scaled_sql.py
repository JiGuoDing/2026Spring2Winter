"""Build new indexed snapshots. Existing snapshots and the input scale database stay read-only."""
from pathlib import Path
import argparse
import hashlib
import json
import re
import shutil
import sqlite3


def readonly(path):
    return path.resolve().as_uri() + "?mode=ro&immutable=1"


def require(ok, why):
    if not ok:
        raise ValueError(why)


def build(root, dest):
    source = root / "darp_eval/exp3_multiscene/db"
    scale = root / "db/scale/prod_scale.sqlite"
    dest.mkdir(parents=True, exist_ok=False)
    (dest / "events").mkdir()
    original = source / "base_v0.sqlite"
    first = dest / original.name
    shutil.copyfile(original, first)
    conn = sqlite3.connect(first, uri=True)
    conn.execute("PRAGMA temp_store=MEMORY")
    conn.execute("PRAGMA cache_size=-196608")
    conn.execute("ATTACH DATABASE ? AS history", (readonly(scale),))
    tables = [r[0] for r in conn.execute("select name from main.sqlite_master where type='table'")]
    require(len(tables) == 60 and all(re.fullmatch(r"\w+", t) for t in tables), "schema mismatch")
    pk = {t: next(x[1] for x in conn.execute(f"pragma main.table_info({t})") if x[5]) for t in tables}
    offset = 100000000
    # Four years preserves leap day. Give the history a separate primary key range.
    counts = {}
    with conn:
        for table in tables:
            if not table.startswith(("fact_", "log_")) and table != "dim_date":
                continue
            info = [x[1] for x in conn.execute(f"pragma main.table_info({table})")]
            require(info == [x[1] for x in conn.execute(f"pragma history.table_info({table})")], table)
            expr = []
            for col in info:
                if col == pk[table]:
                    expr.append(f"{col}+{offset}")
                elif col == "date_key":
                    expr.append("date_key-40000")
                elif col in ("order_no", "ticket_no", "biz_no"):
                    expr.append(f"'archive_' || {col}")
                elif col == "updated_at" or col == "etl_batch_id" or (
                    table == "dim_date" and col in ("name","code","valid_from","valid_to","description","ext_attr")
                ):
                    expr.append(f"replace(replace({col},'2024','2020'),'2025','2021')")
                else:
                    expr.append(col)
            conn.execute(f"insert into main.{table} select {','.join(expr)} from history.{table}")
            counts[table] = conn.execute("select changes()").fetchone()[0]
        for t in counts:
            if t != "dim_date":
                require(not conn.execute(f"select 1 from main.{t} where date_key<20240101 and date_key not in "
                                         "(select date_key from main.dim_date) limit 1").fetchone(), t)
    print("history rows", sum(counts.values()), flush=True)
    indices = list(conn.execute("select name,tbl_name from history.sqlite_master where type='index'"))
    with conn:
        for name, t in indices:
            cols = [x[2] for x in conn.execute(f'pragma history.index_info("{name}")')]
            require(t in tables and all(re.fullmatch(r"\w+", x) for x in [name, *cols]), "invalid index")
            conn.execute(f"CREATE INDEX main.{name} ON {t} ({','.join(cols)})")
        conn.execute("ANALYZE main")
    conn.close()
    print("indexes",len(indices),flush=True)
    report = {"history": counts, "indexes": len(indices), "snapshots": {}}
    for src in [original, *sorted((source / "events").glob("E??.sqlite"))]:
        target = dest / src.relative_to(source)
        if target != first:
            shutil.copyfile(first, target)
        db = sqlite3.connect(target, uri=True)
        db.execute("attach database ? as event", (readonly(src),))
        with db:
            for t in tables:
                require(db.execute(f"select max({pk[t]}) from event.{t}").fetchone()[0] < offset, t)
                if target != first:
                    db.execute(f"insert or replace into main.{t} select * from event.{t}")
                actual = db.execute(f"select * from main.{t} where {pk[t]} < ? order by {pk[t]}",(offset,)).fetchall()
                expected = db.execute(f"select * from event.{t} order by {pk[t]}").fetchall()
                require(actual == expected, f"{src.name}: changed business rows in {t}")
        require(not db.execute("pragma main.foreign_key_check").fetchall(), "foreign key violation")
        require(db.execute("pragma main.quick_check").fetchall()==[("ok",)],src)
        total = sum(db.execute(f"select count(*) from main.{t}").fetchone()[0] for t in tables)
        db.close()
        with target.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        report["snapshots"][src.name] = dict(rows=total, bytes=target.stat().st_size,
                                             sha256=digest, original_tables_checked=len(tables))
        print(src.name, total, flush=True)
    require(len(report["snapshots"]) == 9, "incomplete snapshots")
    (dest.parent / "sql_build.json").write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.source, args.output)
