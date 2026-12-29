"""Audit daily input coverage for the ten revision-pair scripts. No request generation."""
from collections import Counter
from datetime import datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
from business.catalog.contract import check_rows
from business.revisions.reference import answers
from expanded.reference import _differences
from expanded.scopes import checked, roster
from expanded.wiki import ENTRIES, DEFAULT_ROOT, _instant, _wire, duckdb
from unified.generate import HISTORY,RESULTS,canon,digest,save
from unified.replay import RULES,require

OUT=RESULTS/"rolling_inputs_jan31"
TOOLS={k:e for k,e in ENTRIES.items() if "pairs" in e["dependencies"]}
COLS="page_id rev ts parent status parent_bytes child_bytes parent_refs child_refs".split()
DAY=timedelta(days=1)
T0=datetime(2025,2,1)

class DailyPairs:
    """Use only for explicit rolling-window requests. The published opening requests stay fixed."""
    def __init__(self,root=DEFAULT_ROOT,path=OUT/"pairs.json"):
        self.db=duckdb.connect(":memory:",config={"threads":1,"memory_limit":"384MB","max_temp_directory_size":"0B"})
        try:
            self.load(root,path)
        except Exception:
            self.db.close()
            raise

    def close(self):
        self.db.close()

    def load(self,root,path):
        c=self.db
        self.sha=digest(path)
        data=json.loads(path.read_bytes())
        require(data["columns"]==COLS and data["inputs"],"missing evidence")
        require(sha256(canon(data["rows"]).encode()).hexdigest()==data["rows_sha256"],"pair data drift")
        require(digest(Path(__file__).with_name("build.py"))==data["inputs"]["builder"],"builder drift")
        for name,expected in data["inputs"]["receipts"].items():
            require(digest(RESULTS/(name+".json"))==expected,"source receipt drift")
        rows=[(i,r,datetime.fromisoformat(ts),p,status,a,b,f,g) for i,r,ts,p,status,a,b,f,g in data["rows"]]
        require(all((s=="paired" and a is not None and b is not None)
                or (s!="paired" and (a,b,x,y)==(None,)*4) for i,r,t,p,s,a,b,x,y in rows),"invalid pair state")
        edits=c.execute("SELECT page_id,rev,ts,parent FROM read_parquet(?) ORDER BY page_id,ts,rev",
                        [checked(root,"febdays540/edits.parquet")]).fetchall()
        require([e[:4] for e in rows]==edits and len(edits)==len({e[1] for e in edits})==1893,"incomplete timeline")
        early=c.execute("SELECT * FROM read_parquet(?) ORDER BY page_id,ts,rev",
                        [checked(root,"bizpairs420/pairs.parquet")]).fetchall()
        require([e for e in rows if e[2]<T0-DAY]==early and len(early)==728,"opening evidence changed")
        require(sum(T0-DAY<=e[2]<T0 for e in rows)==31,"missing January 31")
        self.raw=rows
        self.quality=Counter(r[4] for r in rows)
        c.execute("""CREATE TABLE evidence(page_id BIGINT,rev BIGINT,ts TIMESTAMP,parent BIGINT,status VARCHAR,
                     parent_bytes BIGINT,child_bytes BIGINT,parent_refs INTEGER,child_refs INTEGER)""")
        c.executemany("INSERT INTO evidence VALUES (?,?,?,?,?,?,?,?,?)",rows)
        self.groups={k:frozenset(v) for k,v in roster(root).items()}
        c.execute("CREATE TABLE members(label VARCHAR,page_id BIGINT)")
        for name,m in self.groups.items():
            c.execute("INSERT INTO members SELECT ?,unnest(?::BIGINT[])",[name,sorted(m)])
        c.execute("CREATE TABLE observations AS SELECT * FROM read_parquet(?)",
                  [checked(root,"febdays540/traffic.parquet")])
        require(c.execute("""SELECT count(*) FROM observations
                 WHERE ready IS DISTINCT FROM day_utc+INTERVAL '2 days'""").fetchone()==(0,),"bad clock")
        self.views=c.execute("SELECT page_id,day_utc,visits FROM observations").fetchall()
        c.execute("""SET VARIABLE grp='all';
            SET VARIABLE lo=DATE '2025-01-17';
            SET VARIABLE hi=DATE '2025-01-31';
            CREATE VIEW chosen AS SELECT page_id FROM members WHERE label=getvariable('grp');
            CREATE VIEW pairs AS SELECT e.* FROM evidence e SEMI JOIN chosen USING(page_id)
                WHERE ts>=getvariable('lo') AND ts<getvariable('hi');
            CREATE VIEW traffic AS SELECT v.* FROM observations v SEMI JOIN chosen USING(page_id)
                WHERE day_utc>=getvariable('lo') AND day_utc<getvariable('hi')
                  AND ready<=getvariable('hi')+INTERVAL '1 day'""")
        self.sql={}
        for k,e in TOOLS.items():
            path=HISTORY/"business"/e["sql_file"]
            require(digest(path)==e["sql_sha256"],"changed SQL")
            self.sql[k]=path.read_text("utf8")

    def execute(self,tool,params,at,tenant,scope="all"):
        # New wrapper. Reuse the verified input contract but move only the
        # request's time profile, never an already recorded question's meaning.
        from business.catalog.contract import bind
        now=_instant(at)
        when=datetime.combine(now.date(),datetime.min.time())
        args=dict(params)
        half=args.pop("width_days")
        require(type(half) is int and half in (3,7) and "start" not in args and "stop" not in args,"invalid window")
        stop=when.date()-DAY
        start=stop-half*2*DAY
        entry=dict(TOOLS[tool],time_profile="daily")
        values=bind(entry,dict(args,start=start,stop=stop),tenant=tenant,arrival=now,as_of=when,rules=RULES)
        members=self.groups[scope]
        for k,v in (("grp",scope),("lo",start),("hi",stop)):
            self.db.execute("SET VARIABLE "+k+" = ?",[v])
        result=self.db.execute(self.sql[tool],values)
        rows=result.fetchall()
        check_rows(entry,result.description,rows)
        raw=[r for r in self.raw if r[0] in members and start<=r[2].date()<stop]
        name=tool.rsplit("/",1)[1]
        if tool.startswith("versions/"):
            expected=_differences(raw,start,stop,name=="revision_changes")
        else:
            visits=[r for r in self.views if r[0] in members and start<=r[1]<stop] if name=="attention_on_change" else []
            p=dict(k=10,min_bytes=2048)
            p.update({k:_wire(v) for k,v in values.items()})
            expected=answers(raw,visits,p)[name]
        require(rows==expected,"reference mismatch "+tool)
        return [[_wire(x) for x in r] for r in rows]

def audit():
    pair=DailyPairs()
    try:
        fingerprint=sha256()
        by_tool={}
        checked_calls=0
        checked_empty=0
        for name,entry in TOOLS.items():
            outputs=[]
            calls=empty=0
            for width,k,threshold in [(3,10,2048),(7,20,4096)]:
                args={"width_days":width}
                if "k" in entry["inputs"]: args["k"]=k
                if "min_bytes" in entry["inputs"]: args["min_bytes"]=threshold
                for day in range(28):
                    now=_wire(T0+day*DAY)
                    for obj in (pair.groups if day in (0,27) else ["all"]):
                        rows=pair.execute(name,args,now,"alpha",obj)
                        fingerprint.update((canon([name,args,now,obj,rows])+"\n").encode())
                        if obj=="all": outputs.append(sha256(canon(rows).encode()).hexdigest())
                        calls+=1
                        empty+=not rows
            checked_calls+=calls
            checked_empty+=empty
            by_tool[name]=dict(calls=calls,empty=empty,
                all_changed_between_days=sum(outputs[i]!=outputs[i-1] for i in range(1,56) if i!=28))
        try:
            pair.execute("versions/revision_changes",dict(width_days=3),_wire(T0),"gamma")
        except PermissionError: pass
        else: raise ValueError("authorization")
        require(checked_calls==800,"missing coverage")
        src=[Path(__file__),HISTORY/"expanded/reference.py",HISTORY/"business/revisions/reference.py",
             HISTORY/"expanded/wiki.py",HISTORY/"expanded/scopes.py",HISTORY/"business/catalog/contract.py",
             HISTORY/"business/catalog/catalog.json",HISTORY/"results/filing_business_v1.json"]
        return dict(requests_generated=0,existing_requests_changed=0,clock="UTC midnight",verified=checked_calls,
                    empty=checked_empty,unauthorized_rejected=True,events=len(pair.raw),statuses=pair.quality,
                    pair_sha256=pair.sha,ordered_result_sha256=fingerprint.hexdigest(),tools=by_tool,
                    input_code={p.relative_to(HISTORY).as_posix():digest(p) for p in src})
    finally:
        pair.close()

if __name__=="__main__":
    summary=audit()
    save(OUT/"audit.json",summary)
    print(summary["verified"],summary["empty"],summary["statuses"])
