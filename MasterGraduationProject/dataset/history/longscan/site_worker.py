"""Read-only SQL worker in the signed gpu04 archive, no GPU or disk spill."""
from datetime import datetime, date, time, timedelta
from hashlib import sha256
from pathlib import Path
import json
import socket
import sys
from time import perf_counter_ns

DAY = timedelta(days=1)
WEB = "web_sustained"
CHANNEL = "web_clients"
EDIT = "web_edits"


def check(ok, why):
    if not ok:
        raise ValueError(why)


def source(kind, name, pin):
    key = f"partitions/{kind}/{name}.parquet"
    actual = Path(key)
    check(actual.is_file() and actual.resolve()==Path.cwd()/key, "Partition path")
    with actual.open("rb") as src:
        import hashlib
        check(hashlib.file_digest(src,"sha256").hexdigest()==pin, "Changed partition "+key)
    return key


def measure(c, query, args):
    start = perf_counter_ns()
    cursor = c.execute(query,args)
    rows = cursor.fetchall()
    elapsed = perf_counter_ns()-start
    columns = [x[0] for x in cursor.description]
    return dict(rows=rows,columns=columns,ns=elapsed)


def run(payload):
    import duckdb
    check(socket.gethostname()=="gpu04" and str(Path.cwd())==payload["root"], "Expected gpu04 archive")
    sql = payload["sql"]
    check(set(sql)=={WEB,CHANNEL,EDIT},"Unrecognized statements")
    config = dict(threads=3,memory_limit="60GB",temp_directory="",preserve_insertion_order=False)
    db = duckdb.connect(config=config)
    checked = {}
    events = {m:source("events",m,h) for m,h in payload["events"].items()}
    for span in payload["spans"]:
        start,stop,asof = (date.fromisoformat(span[k]) for k in ("start","stop","asof"))
        check(start.weekday()==0 and stop-start==14*DAY and stop+DAY<=asof<stop+8*DAY,"Bad week")
        dates = [start+i*DAY for i in range(14)]
        keys = [d.strftime("%Y%m%d") for d in dates]
        for d,key in zip(dates,keys):
            if key in checked:
                continue
            spec = payload["views"][key]
            file = source("views",key,spec["sha256"])
            row = db.execute("""select count(*),sum(visits),min(day_utc),max(day_utc),min(ready),max(ready),
                countif(visits is null or visits<0 or ready is null or day_utc is null),
                countif(page_id>0 and client in ('desktop','mobile-web')),
                sum(visits) filter (where page_id>0 and client in ('desktop','mobile-web'))
                from read_parquet(?)""",[file]).fetchone()
            ready = datetime.combine(d+2*DAY,time())
            check(row[:7]==(spec["rows"],spec["visits"],d,d,ready,ready,0),"Changed day "+key)
            checked[key] = dict(path=file,rows=row[0],visits=row[1],web_rows=row[7],web_visits=row[8])
        views = [checked[key]["path"] for key in keys]
        files = sorted({events[d.strftime("%Y-%m")] for d in dates})
        db.execute(f"create or replace view web as from read_parquet({views!r})")
        db.execute(f"create or replace view edits as from read_parquet({files!r})")
        args = dict(start=start,stop=stop,asof=datetime.combine(asof,time()))
        first = measure(db,sql[WEB],args)
        ids = [r[0] for r in first["rows"]]
        check(len(ids)==len(set(ids)) and len(ids)<=20,"Rank")
        tools = {WEB:first}
        if ids:
            for child in (CHANNEL,EDIT):
                tools[child] = measure(db,sql[child],dict(args,ids=ids))
        peak = db.execute("select sum(memory_usage_bytes),sum(temporary_storage_bytes) from duckdb_memory()").fetchone()
        emit(dict(span=span,tools=tools,rows=sum(checked[k]["rows"] for k in keys),
                  observations=sum(checked[k]["web_rows"] for k in keys),after_query_memory=peak))
    emit(dict(days=checked,duckdb=duckdb.__version__,config=config))
    db.close()


def emit(item):
    print(json.dumps(item,default=lambda v:v.isoformat()+"Z"),flush=True)


if __name__=="__main__":
    sys.path.insert(0,"runtime/python313")
    run(PAYLOAD)
