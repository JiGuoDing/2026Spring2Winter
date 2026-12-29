"""Explicit category and link observations at the caller's UTC clock."""
from bisect import bisect_right
from collections import defaultdict
from datetime import datetime,timedelta
from hashlib import sha256
from time import perf_counter_ns
import gzip
import json
from business.catalog.contract import bind,check_rows
from expanded.wiki import ENTRIES,HISTORY,_instant,_wire,_digest,_require

SOURCE=HISTORY/"results/live_sources/tokens.json.gz"
SHA="7840c69f9cebbc7bb3c4d8675afa734e90e14b167f0b3381f16c3a01523ae197"
TOOLS={k for k,v in ENTRIES.items() if "tokens" in v["dependencies"]}

def arguments(tool,params,now,tenant,rules):
    entry=dict(ENTRIES[tool],time_profile="revision")
    values=dict(params)
    if "start" in entry["inputs"]:
        h=values.pop("width_days",None)
        _require(type(h) is int and h in (3,7) and not {"start","stop","split"}&values.keys(),"invalid half-width")
        end=now.date()-timedelta(days=1)
        values.update(start=end-timedelta(days=2*h),stop=end)
        if "split" in entry["inputs"]: values["split"]=end-timedelta(days=h)
    args=bind(entry,values,tenant=tenant,arrival=now,as_of=now,rules=rules)
    return {k:_wire(v) for k,v in args.items()}

class Graph:
    """Use the already verified opening relations and membership tables on a private connection."""
    def __init__(self,base):
        from live.reference import Ref
        self.base=base
        c=base.db
        data=SOURCE.read_bytes()
        _require(sha256(data).hexdigest()==SHA,"wrong edge source")
        events=json.loads(gzip.decompress(data))
        versions=c.execute("""SELECT page_id,rev,ts,parent,state,nbytes,ref_count,source_digest,
                       category_digest,link_digest FROM live_versions ORDER BY ts,rev""").fetchall()
        expected=[list(map(_wire,v)) for v in versions]
        for v in expected: v[2]=v[2].removesuffix("Z")
        _require(expected==sorted(events["versions"],key=lambda v:(v[2],v[1])),"edge ledger mismatch")
        c.execute("""CREATE TABLE changed_edges AS SELECT * FROM initial_tokens WHERE false""")
        for start in range(0,len(events["rows"]),20000):
            args=list(map(list,zip(*events["rows"][start:start+20000])))
            c.execute("""INSERT INTO changed_edges SELECT unnest(?::BIGINT[]),unnest(?::BIGINT[]),
                     unnest(?::VARCHAR[]),unnest(?::VARCHAR[]),unnest(?::INTEGER[]),unnest(?::INTEGER[])""",args)
        _require(c.execute("SELECT count(*) FROM changed_edges").fetchone()[0]==len(events["rows"]),"lost token")
        del events
        # A new revision always ends the previous validity interval, even if
        # the new text or all its edges are unavailable. Never forward-fill.
        c.execute("""CREATE SCHEMA graph;
        CREATE TABLE lifetimes AS
            WITH facts AS (
              SELECT p.page_id,p.rev,p.title,p.nbytes,p.body,s.ref_count,s.parsed,
                     TIMESTAMP '2025-01-31 23:59:59' AS since
              FROM initial_pages p LEFT JOIN initial_sources s USING(page_id,rev)
              UNION ALL
              SELECT v.page_id,v.rev,p.title,v.nbytes,
                     CASE WHEN v.state='known' THEN 'text_checked' ELSE 'unverified' END,
                     v.ref_count, CASE WHEN v.state='known' THEN 'ok' END,v.ts
              FROM live_versions v JOIN initial_pages p USING(page_id)
            ) SELECT *, lead(since,1,TIMESTAMP '2025-03-01') OVER(PARTITION BY page_id ORDER BY since,rev) AS until_ts
              FROM facts;
        CREATE VIEW graph.current_facts AS SELECT f.* FROM main.lifetimes f SEMI JOIN main.selected USING(page_id)
              WHERE since<=getvariable('as_of_time') AND until_ts>getvariable('as_of_time');
        CREATE VIEW graph.tokens AS SELECT e.* FROM
              (SELECT * FROM main.initial_tokens UNION ALL SELECT * FROM main.changed_edges) e
              SEMI JOIN (SELECT page_id,rev FROM graph.current_facts WHERE parsed='ok') p USING(page_id,rev);
        CREATE VIEW graph.pages AS SELECT page_id,rev,title,nbytes,body FROM graph.current_facts;
        CREATE VIEW graph.sources AS SELECT page_id,rev,ref_count,parsed FROM graph.current_facts;
        CREATE VIEW graph.traffic AS FROM live.traffic;
        CREATE VIEW graph.edits AS FROM live.edits;""")
        self.ref=Ref(base.root)
        self.times={}
        self.unknown={}
        initial=c.execute("SELECT page_id FROM initial_pages WHERE body IS DISTINCT FROM 'text_checked'").fetchall()
        for scope,ids in base.groups.items():
            missing={i for i, in initial if i in ids}
            clocks=[]
            counts=[len(missing)]
            for i,_,ts,_,state,*_ in versions:
                if i in ids:
                    if state=="known": missing.discard(i)
                    else: missing.add(i)
                    clocks.append(ts)
                    counts.append(len(missing))
            self.times[scope]=clocks
            self.unknown[scope]=counts

    def execute(self,tool,params,at,tenant,scope):
        b=self.base
        now=_instant(at)
        _require(tool in TOOLS and scope in b.groups,"unknown relationship scope")
        args=arguments(tool,params,now,tenant,b.rules)
        c=b.db
        c.execute("SET schema='graph'")
        c.execute("SET VARIABLE cohort = ?",[scope])
        c.execute("SET VARIABLE as_of_time = ?",[now])
        t=perf_counter_ns()
        q=c.execute(b.queries[tool],args)
        rows=q.fetchall()
        elapsed=(perf_counter_ns()-t)/1e6
        check_rows(ENTRIES[tool],q.description,rows)
        columns=[v[0] for v in q.description]
        ref=self.ref.answers(tool,args,at,b.groups[scope])
        _require(rows==ref,f"relationship reference mismatch {tool} {scope} {at}")
        ver=bisect_right(self.times[scope],now)
        return dict(status="ok" if rows else "empty",columns=columns,rows=[list(map(_wire,r)) for r in rows],
             verified=True,verification="independent_explicit_relations",sql_calls=1,sql_ms=elapsed,
             sql_sha256=b.sql_hashes[tool],reference_sha256=_digest(ref),bindings=args,as_of=_wire(now),
             snapshot=f"wiki-live/{now.date()}/revision-events-{bisect_right(b.change_times,now)}",
             scope=scope,scope_size=len(b.groups[scope]),scope_sha256=b.scope_hashes[scope],
             group_revision_count=ver,unknown_source_pages=self.unknown[scope][ver],
             null_cells=sum(v is None for r in rows for v in r))
