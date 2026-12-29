"""A second physical implementation of the same growth rank. No cache state."""
from datetime import date,datetime,time,timedelta
import sys


def limited(sql):
    if sql.count("FROM web\n")!=1 or sql.count("AS increase,up_days\n")!=1:
        raise ValueError("Unexpected rank template")
    # When at least 2049 pages were inspected, the smallest recent total
    # is a conservative upper bound for the growth of every excluded page.
    return sql.replace("WITH daily AS (","""WITH candidates AS MATERIALIZED (
 SELECT page_id,sum(visits) AS recent_total
 FROM web WHERE page_id>0 AND client IN ('desktop','mobile-web')
 AND ready<=$asof::TIMESTAMP AND day_utc>=$start::DATE+7 AND day_utc<$stop::DATE
 GROUP BY page_id ORDER BY recent_total DESC,page_id LIMIT 2049
), daily AS (""").replace("FROM web\n","FROM web SEMI JOIN candidates USING(page_id)\n").replace(
        "AS increase,up_days\n","""AS increase,up_days,
        (select count(*) from candidates) AS tested,
        (select min(recent_total) from candidates) AS upper_bound
""")


def rank_sql(c,sql,args):
    rows = c.execute(limited(sql),args).fetchall()
    if rows and (rows[0][-2]<2049 or (len(rows)==20 and rows[-1][3]>rows[0][-1])):
        return [r[:-2] for r in rows],dict(method="bounded",tested=rows[0][-2],upper=rows[0][-1])
    return c.execute(sql,args).fetchall(),dict(method="direct_fallback")


def bind_views(c,span):
    lo,stop,day = [date.fromisoformat(span[k]) for k in ("start","stop","asof")]
    if not (lo.weekday()==0 and (stop-lo).days==14 and 1<=(day-stop).days<=7):
        raise ValueError("Weekly clock")
    dates = [lo+i*timedelta(days=1) for i in range(14)]
    paths = [f"partitions/views/{d:%Y%m%d}.parquet" for d in dates]
    c.execute(f"create or replace view web as from read_parquet({paths!r})")
    files = sorted({f"partitions/events/{d:%Y-%m}.parquet" for d in dates})
    return dict(start=lo,stop=stop,asof=datetime.combine(day,time())),paths,files


def execute(payload):
    import duckdb,hashlib,json,socket
    from pathlib import Path
    from time import perf_counter_ns
    if socket.gethostname()!="gpu04" or str(Path.cwd())!=payload["root"]:
        raise ValueError("Archive host")
    config = dict(threads=3,memory_limit="16GB",temp_directory="",preserve_insertion_order=False)
    c = duckdb.connect(config=config)
    checked = set()
    tool = payload.get("detail")
    if tool not in (None,"web_clients","web_edits"):
        raise ValueError("Unknown detail")
    for span in payload["spans"]:
        args,files,events = bind_views(c,span)
        if tool=="web_edits":
            c.execute(f"create or replace view edits as from read_parquet({events!r})")
        for name in files+(events if tool=="web_edits" else []):
            if name in checked:
                continue
            p = Path(name)
            pin = payload["views"][p.stem]["sha256"] if name in files else payload["events"][p.stem]
            with p.open("rb") as f:
                if hashlib.file_digest(f,"sha256").hexdigest()!=pin:
                    raise ValueError("Partition drift")
            checked.add(name)
        tic = perf_counter_ns()
        rows,proof = rank_sql(c,payload["sql"]["web_sustained"],args)
        tools = dict(web_sustained=dict(ns=perf_counter_ns()-tic,rows=rows))
        if rows and tool:
            parameters = dict(args,ids=[r[0] for r in rows])
            tic = perf_counter_ns()
            detail = c.execute(payload["sql"][tool],parameters).fetchall()
            tools[tool] = dict(ns=perf_counter_ns()-tic,rows=detail)
        print(json.dumps(dict(span=span,tools=tools,proof=proof,config=config,duckdb=duckdb.__version__),
                         default=lambda x:x.isoformat()+"Z"),flush=True)
    c.close()


if __name__=="__main__":
    sys.path.insert(0,"runtime/python313")
    execute(PAYLOAD)
