"""Validate two composable Wikimedia tools against every eligible v5 request.

From dataset/history run python -B -m continuity.pages. No requests are generated.
"""
from array import array
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
import gzip
import hashlib
from heapq import nsmallest
import json
from pathlib import Path

from business.catalog.contract import check_rows
from expanded.scopes import WIKI
from expanded.wiki import (CATALOG, DEFAULT_ROOT, ENTRIES, HISTORY, _bind, _digest,
                           _instant, _require, _wire, duckdb)


HERE = Path(__file__).resolve().parent
V5 = HISTORY / "results/scale_feb_v5"
OUT = HISTORY / "results/continuity_pages"
RELEASE = "2eeb4aa4087bf683965ad82daec8e622cfd2719e9d8c49b49e14e36a84465857"
FIRST_DAY, DAY = date(2025,1,17), timedelta(days=1)
EXTRA = {
    "extension": ("results/live_sources/objects_", "第一批扩展清单", "first extension"),
    "universe": ("results/chain_sources/universe_", "第二批扩展清单", "second extension"),
    "cohort": ("results/scale_sources/universe_", "第三批扩展清单", "third extension"),
}
FOLLOW = {"repeat_leaders":"pages_leader_review", "rolling/edit_clusters":"pages_cluster_neighbors"}
COLUMNS = {
    "pages_leader_review": "list_position page_id observed_days peak_day peak_visits peak_day_edits window_edits".split(),
    "pages_cluster_neighbors": ("list_position page_id first_at last_at before_day before_state before_visits "
                                "after_day after_state after_visits signed_change").split(),
}
TYPES = {
    "pages_leader_review": "BIGINT BIGINT BIGINT DATE BIGINT BIGINT BIGINT".split(),
    "pages_cluster_neighbors": "BIGINT BIGINT TIMESTAMP TIMESTAMP DATE VARCHAR BIGINT DATE VARCHAR BIGINT BIGINT".split(),
}
SCHEMA = {k: {"outputs":[dict(name=n,sql_name=n,type=t) for n,t in zip(COLUMNS[k],TYPES[k],strict=True)]}
          for k in COLUMNS}
TOOLS = tuple(COLUMNS)
SQL = {name: (HERE / "sql" / (name+".sql")).read_text(encoding="utf8") for name in TOOLS}
SQL_HASHES = {k:hashlib.sha256(v.encode()).hexdigest() for k,v in SQL.items()}


def text(parent,scope,args):
    """Render only business parameters and scope. Never expose result keys."""
    _,zh,en = EXTRA[scope] if scope in EXTRA else WIKI[scope]
    start,stop,k = args["start"],str(date.fromisoformat(args["stop"])-DAY),args["k"]
    intro = dict(zh=f"在{zh}内，按 UTC 统计 {start} 至 {stop}，含首尾两日。",
                 en=f"For the {en}, use {start} through {stop} inclusive in UTC. ")
    if parent == "repeat_leaders":
        n = args["min_days"]
        intro["zh"] += (f"按每天有记录的页面排访问量前 {k}，同分取小页号。哪些页至少有 {n} 天上榜？"
                        "列页号、上榜天数和最佳名次，按天数降序、最佳名次和页号升序排。"
                        "再按原序列出每页有访问记录的天数、实测访问量最高日和该日访问量，并列取最早一天。"
                        "同时列出峰值当天和整个窗口各有几次修订，缺测日不填零。")
        intro["en"] += (f"Rank observed pages by daily views, breaking ties by smaller page ID. Which pages "
                        f"reached the top {k} on at least {n} days? Give page ID, days listed and best rank. "
                        "Order by days listed descending, then best rank and page ID ascending. In that order "
                        "show the observed day count, earliest peak date and its views, plus revision counts "
                        "on the peak day and in the full window. Exclude missing days from the peak search.")
    else:
        _require(parent == "rolling/edit_clusters","Unexpected parent")
        intro["zh"] += (f"按页面将相邻间隔不超过一小时的修订连成一段，至少两次才算。列修订次数最多的前 {k} 段，"
                        "给出页号、首末时间和次数，同次数按页号、起始时间升序。"
                        "再依次对比每段开始前一天和结束后一天的访问量，列日期及后者减前者。"
                        "区分窗外和窗内缺测，任一侧无观测时差值留空。")
        intro["en"] += (f"Group each page’s revisions into runs with successive gaps of at most one hour. "
                        f"List the {k} largest runs with at least two edits, giving page ID, first and last "
                        "timestamps and count. Break count ties by page ID then start time ascending. In that "
                        "order compare views on the day before each run starts and the day after it ends. "
                        "Show dates and after minus before. Distinguish out-of-window from missing days and "
                        "leave the change blank if either side is unavailable.")
    return intro


def detail_args(parent, bounds, rows):
    if not rows:
        return None
    args = dict(start=bounds["start"],stop=bounds["stop"],page_ids=[row[0] for row in rows])
    if parent == "rolling/edit_clusters":
        args.update(first_times=[row[1] for row in rows], last_times=[row[2] for row in rows])
    else:
        _require(parent == "repeat_leaders", "Unknown parent")
    return args


def _runs(times,lo,hi):
    first = last = None
    count = 0
    for t in times:
        if not lo <= t.date() < hi:
            continue
        if last is None or t-last > timedelta(hours=1):
            if count >= 2:
                yield first,last,count
            count,first = 0,t
        count,last = count+1,t
    if count >= 2:
        yield first,last,count


class Evidence:
    """A compact independent reducer over raw observations, one cohort at a time."""
    def __init__(self,db,paths,ids):
        self.index = {p:j for j,p in enumerate(ids)}
        self.edits = defaultdict(list)
        self.visits = {FIRST_DAY+j*DAY:array("q",[-1])*len(ids) for j in range(41)}
        cur = db.execute("SELECT page_id,day_utc,ready,visits FROM read_parquet(?)",[paths["traffic"]])
        while chunk := cur.fetchmany(8192):
            for p,d,ready,v in chunk:
                if p in self.index:
                    target,j = self.visits[d],self.index[p]
                    _require(target[j] < 0 and v >= 0 and ready == datetime.combine(d+2*DAY,datetime.min.time()),
                             "Invalid page-day")
                    target[j] = v
        for p,t in db.execute("SELECT page_id,ts FROM read_parquet(?)",[paths["edits"]]).fetchall():
            if p in self.index:
                self.edits[p].append(t)
        for series in self.edits.values():
            series.sort()
        self.top = {d:[i for _,i in nsmallest(20,((-n,i) for i,n in zip(ids,values) if n>=0))]
                    for d,values in self.visits.items()}

    def parent(self,name,args):
        lo,hi = (date.fromisoformat(args[k]) for k in ("start","stop"))
        if name == "repeat_leaders":
            ranks = defaultdict(list)
            for d,ids in self.top.items():
                if lo <= d < hi:
                    for rank,i in enumerate(ids[:args["k"]],1):
                        ranks[i].append(rank)
            eligible = [(i,len(r),min(r)) for i,r in ranks.items() if len(r)>=args["min_days"]]
            return sorted(eligible,key=lambda r:(-r[1],r[2],r[0]))
        runs = ((p,str(a),str(b),n) for p,times in self.edits.items() for a,b,n in _runs(times,lo,hi))
        return nsmallest(args["k"],runs,key=lambda row:(-row[3],row[0],row[1]))

    def detail(self,name,args):
        lo,hi = (date.fromisoformat(args[k]) for k in ("start","stop"))
        result = []
        for j,p in enumerate(args["page_ids"]):
            col = self.index[p]
            if name == "pages_leader_review":
                seen = [(d,v[col]) for d,v in self.visits.items() if lo<=d<hi and v[col]>=0]
                peak,n = min(seen,key=lambda pair:(-pair[1],pair[0]))
                edit_days = [t.date() for t in self.edits.get(p,[]) if lo<=t.date()<hi]
                result.append((j+1,p,len(seen),peak,n,edit_days.count(peak),len(edit_days)))
            else:
                first,last = (datetime.fromisoformat(args[key][j]) for key in ("first_times","last_times"))
                def observation(d):
                    if not lo <= d < hi:
                        return d,"outside",None
                    v = self.visits[d][col]
                    return (d,"unobserved",None) if v<0 else (d,"observed",v)
                left,right = observation(first.date()-DAY),observation(last.date()+DAY)
                delta = None if None in (left[-1],right[-1]) else right[-1]-left[-1]
                result.append((j+1,p,first,last,*left,*right,delta))
        return result


def _sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def _blob(value):
    return (json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(",",":"))+"\n").encode()


def _records(path):
    with gzip.open(path,"rb") as f:
        yield from f


class Inputs:
    def __init__(self):
        release = V5 / "distribution.json"
        _require(_sha(release)==RELEASE,"Unrecognized public release")
        self.hashes = {release.relative_to(HISTORY).as_posix():RELEASE}
        self.files = json.loads(release.read_bytes())["index"]["files"]
        self.signed(HISTORY/"business/catalog/catalog.json")
        self.rules = json.loads(self.signed(HISTORY/"results/filing_business_v1.json").read_bytes())["report"]["rules"]
        self.groups = json.loads(self.signed(V5/"objects.json").read_bytes())["wiki"]
        self.queries = {name:self.signed(HISTORY/"business"/(name+".sql")).read_text(encoding="utf8")
                        for name in FOLLOW}

    def signed(self,path):
        name = path.relative_to(HISTORY).as_posix()
        if name not in self.hashes:
            actual = _sha(path)
            if path.parent == DEFAULT_ROOT / "febdays540":
                match = actual == CATALOG["source_sha256"][path.relative_to(DEFAULT_ROOT).as_posix()]
            else:
                match = any(files.get(name) == [path.stat().st_size,actual] for files in self.files.values())
            _require(match,"Changed input "+name)
            self.hashes[name] = actual
        return path

    def sections(self,scope):
        prefix = HISTORY/EXTRA[scope][0] if scope in EXTRA else None
        return {n:str(self.signed(Path(str(prefix)+n+".parquet") if prefix else DEFAULT_ROOT/"febdays540"/(n+".parquet")))
                for n in ("traffic","edits")}

    def examples(self):
        # Read the signed trace, retaining only one-step independent requests.
        files = [self.signed(V5/name) for name in ("requests.jsonl.gz","bindings.jsonl.gz","dual/trace.jsonl.gz")]
        by_scope = defaultdict(list)
        for rid,(raw,plan,actual) in enumerate(zip(*map(_records,files),strict=True),1):
            b = json.loads(plan)
            if b["action"] != "independent" or b["intent"] not in FOLLOW:
                continue
            r,t = json.loads(raw),json.loads(actual)
            _require(r["id"]==b["id"]==t["id"] and r["at"]==t["at"] and r["parent"] is None
                     and b["scope"]=="wiki" and b["steps"]==[b["intent"]] and len(t["steps"])==1,
                     "Bad v5 record")
            by_scope[b["object"]].append((rid,r,b,t["steps"][0]))
        _require(rid==50101,"Incomplete release")
        return by_scope


class Backend:
    """One fixed authorized cohort. Detail keys can only come from the first SQL output."""
    def __init__(self,inputs,scope):
        self.scope,self.inputs = scope,inputs
        ids = inputs.groups[scope]
        _require(ids == sorted(set(ids)) and ids,"Unordered roster")
        self.scope_sha = _digest(ids)
        paths = inputs.sections(scope)
        self.db = db = duckdb.connect(":memory:",config={"threads":1,"memory_limit":"128MB",
                                                      "max_temp_directory_size":"0B"})
        try:
            self.reference = Evidence(db,paths,ids)
            db.execute("SET VARIABLE clock = TIMESTAMP '2025-02-01'")
            db.execute("CREATE TABLE chosen AS SELECT unnest(?::BIGINT[]) AS page_id",[ids])
            for name,field in (("traffic","ready"),("edits","ts")):
                path = paths[name].replace("'","''")
                db.execute(f"""CREATE VIEW {name} AS SELECT s.* FROM read_parquet('{path}') s
                            SEMI JOIN chosen USING(page_id) WHERE {field}<=getvariable('clock')""")
        except Exception:
            db.close()
            raise

    def query(self,sql,args,schema,expected):
        q = self.db.execute(sql,args)
        rows = q.fetchall()
        check_rows(schema,q.description,rows)
        _require(rows == expected,"Independent ordered result mismatch")
        return [list(map(_wire,row)) for row in rows]

    def execute(self,parent,params,at,tenant,signed_step=None):
        _require(parent in FOLLOW and params.get("k") in (10,20)
                 and (parent!="repeat_leaders" or params.get("min_days")==2),"Invalid parent or parameters")
        when = _instant(at)
        clock,bounds = _bind(parent,params,when,tenant,self.inputs.rules)
        self.db.execute("SET VARIABLE clock = ?",[clock])
        rows = self.query(self.inputs.queries[parent],bounds,ENTRIES[parent],self.reference.parent(parent,bounds))
        snap = f"daily/{self.scope}/{clock.date()}"
        if signed_step is not None:
            expected = dict(tool=parent,bindings=bounds,rows=rows,as_of=_wire(clock),host="gpu04",verified=True,
                            scope=self.scope,scope_sha256=self.scope_sha,snapshot=snap,sql_calls=1,
                            status="ok" if rows else "empty",reference_sha256=_digest(rows),
                            sql_sha256=ENTRIES[parent]["sql_sha256"])
            _require(all(signed_step[k]==v for k,v in expected.items()),"Signed v5 result mismatch")
        detail = FOLLOW[parent]
        args = detail_args(parent,bounds,rows)
        values = [] if args is None else self.query(SQL[detail],args,SCHEMA[detail],self.reference.detail(detail,args))
        _require(len(values)==len(rows),"Lost a page or time interval")
        return dict(parent=parent,detail=detail,scope=self.scope,snapshot=snap,scope_sha256=self.scope_sha,
                    bounds=bounds,bindings=args,rows=rows,values=values,sql_calls=1+(args is not None),
                    status="verified" if rows else "empty_parent_skipped")

    def close(self):
        self.db.close()


def validate():
    inputs = Inputs()
    groups = inputs.examples()
    checks,stats,examples = [],{p:Counter() for p in FOLLOW},{}
    for scope,items in sorted(groups.items()):
        backend = Backend(inputs,scope)
        try:
            for rid,request,b,step in items:
                name = b["intent"]
                result = backend.execute(name,b["params"],request["at"],request["tenant"],step)
                rows,values = result.pop("rows"),result.pop("values")
                stats[name]["parents"] += 1
                stats[name]["empty_skipped"] += not rows
                stats[name]["detail_calls"] += bool(rows)
                stats[name]["detail_rows"] += len(values)
                if name == "rolling/edit_clusters":
                    for v in values:
                        stats[name]["paired"] += v[-1] is not None
                        for state in (v[5],v[8]):
                            stats[name][state+"_sides"] += 1
                else:
                    for v in values:
                        stats[name]["partial_days"] += v[2]<2*b["params"]["width_days"]
                        stats[name]["peak_with_edits"] += v[-2]>0
                checks.append(dict(result,v5_row=rid,id=request["id"],parent_sha256=_digest(rows),
                                   detail_sha256=_digest(values),detail_rows=len(values)))
                if rows and (name not in examples or examples[name]["v5_row"]>rid):
                    examples[name] = dict(v5_row=rid,id=request["id"],scope=scope,at=request["at"],
                        original_text=request["text"],proposed_text=text(name,scope,result["bounds"]),
                        parameters=b["params"],parent_rows=rows,detail_rows=values)
        finally:
            backend.close()
            del backend
    checks.sort(key=lambda x:x["v5_row"])
    _require(len({c["id"] for c in checks})==len(checks)==500,"Unexpected independent request coverage")
    contracts = {}
    for first,second in FOLLOW.items():
        contracts[first] = dict(inputs=dict(k=[10,20],width_days=[3,7],
                                 **({"min_days":[2]} if first=="repeat_leaders" else {})),
                parent_sha256=ENTRIES[first]["sql_sha256"],detail=second,detail_sha256=SQL_HASHES[second],
                detail_bindings={"start":"DATE","stop":"DATE","page_ids":"BIGINT[]",
                     **({"first_times":"TIMESTAMP[]","last_times":"TIMESTAMP[]"} if first!="repeat_leaders" else {})},
                columns=SCHEMA[second]["outputs"])
    report = dict(inputs=inputs.hashes,builder_sha256=_sha(Path(__file__)),duckdb=duckdb.__version__,
                  contracts=contracts,counts=stats,scope_counts={k:len(v) for k,v in groups.items()},
                  examples=examples,requests_generated=False,cache_measured=False,
                  purpose="Only the first steps existed in v5. Proposed follow-ups are contract checks.",
                  window="UTC [arrival day - 1 - 2*width_days, arrival day - 1), each day visible after 48 hours",
                  order="Each nonempty first result determines all follow-up keys in its original order.",
                  sample_rule="First nonempty independent v5 request per parent in release order")
    return report,checks


def main():
    report,checks = validate()
    blobs = {"report.json":_blob(report),
             "checks.jsonl.gz":gzip.compress(b"".join(map(_blob,checks)),mtime=0)}
    manifest = {name:dict(bytes=len(data),sha256=hashlib.sha256(data).hexdigest()) for name,data in blobs.items()}
    blobs["manifest.json"] = _blob(manifest)
    OUT.mkdir(exist_ok=True)
    for key,data in blobs.items():
        p = OUT/key
        if not p.exists():
            with p.open("xb") as f:
                f.write(data)
        _require(p.read_bytes()==data,"Output is different, not overwriting "+str(p))
    print(json.dumps(report["counts"]))


if __name__ == "__main__":
    main()
