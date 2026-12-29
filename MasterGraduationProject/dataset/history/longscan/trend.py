"""One robust-growth watchlist and a dependent peak review.

From dataset/history run python -B -m longscan.trend. A repeat run checks
the same results and reports fresh timings without replacing the first run.
"""
from array import array
from collections import Counter
from contextlib import closing
from datetime import datetime
from functools import cache
import gzip
import hashlib
import json
from math import ceil, lcm
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from continuity import pages as base
from expanded.wiki import DAY, HISTORY, START, _digest, _instant, _require, _wire, duckdb

HERE = Path(__file__).resolve().parent
OUT = HISTORY/"results/longscan_trend"
ROSTERS = dict(all=12596,extension=50000,universe=50000,cohort=50000)
SCOPE = "watchlist"
RANK,REVIEW = TOOLS = ("trend_growth","trend_peak_review")
SCALE = lcm(*range(1,14))
SQL_PATHS = {t:HERE/"sql"/(t+".sql") for t in TOOLS}
SQL = {t:p.read_text(encoding="utf8") for t,p in SQL_PATHS.items()}
SQL_HASHES = {t:hashlib.sha256(q.encode()).hexdigest() for t,q in SQL.items()}
COLUMNS = {RANK:"page_id slope_num slope_den".split(),
           REVIEW:("list_position page_id day_utc visits intercept_num excess_num denominator "
                   "revisions prior_revisions").split()}
SCHEMA = {t:dict(outputs=[dict(sql_name=n,name=n,type="DATE" if n=="day_utc" else "BIGINT") for n in names])
          for t,names in COLUMNS.items()}
MEMORY = "156MB"


@cache
def _rules():
    return tuple(tuple(r) for r in base.Inputs().rules)


def bindings(tool,params,at,tenant,scope=SCOPE):
    _require(scope==SCOPE and tool in TOOLS and type(params) is dict and params.keys()=={"k"}
             and type(params["k"]) is int and params["k"] in (10,20),"Unknown ranking or invalid slots")
    now = _instant(at)
    if not any(t==tenant and s=="wiki" and datetime.fromisoformat(begin)<=now<datetime.fromisoformat(end)
               for t,s,begin,end in _rules()):
        raise PermissionError("Inactive wiki permission")
    clock = datetime.combine(now.date(),datetime.min.time())
    stop = clock.date()-DAY
    return dict(start=stop-14*DAY,stop=stop,clock=clock,k=params["k"])


def text(tool,params,at,tenant,scope=SCOPE):
    args = bindings(tool,params,at,tenant,scope)
    lo,hi,k = args["start"],args["stop"]-DAY,args["k"]
    zh = (f"合并四份百科观察清单，按 UTC 统计 {lo} 至 {hi}（含首尾）。只看 14 天每天都有访问记录的页面。"
          "用任意两天访问量之差除以间隔天数，取全部 91 个斜率的中位数作为每日增速。"
          f"列增速为正的前 {k} 页，按增速降序，同速按页号升序，给出页号和增速的精确分数。")
    en = (f"Combine the four encyclopedia watchlists from {lo} through {hi} inclusive in UTC. "
          "Only consider pages observed on all 14 days. Estimate daily growth by the median of all 91 "
          f"pairwise changes in views per day. List the top {k} positive trends by descending slope, "
          "breaking ties by page ID ascending. Show each page ID and its slope as an exact fraction.")
    if tool==REVIEW:
        zh += ("再按原序核查各页，首日记为第 0 天。每天的访问量减去日序号乘以上述增速，以其 14 天中位数作截距。"
               "找出实际访问量超出趋势线最多的一天，并列取最早。列出日期和实测访问量，给出截距和超出量的精确分数，"
               "以及当天和前一天各有几次修订。前一天越出窗口则留空。")
        en += (" In that order, index days from zero and set the intercept to the median of views minus "
               "day index times the reported slope. For each page find the earliest date with the largest "
               "excess over the trend line. Show the date and views, give the intercept and excess as exact fractions, "
               "and count revisions that day and the previous day. Leave the previous count blank if outside the window.")
    return dict(zh=zh,en=en)


def detail_args(bounds,first):
    if not first:
        return None
    _require(all(num>0 and den==SCALE for _,num,den in first),"Invalid trend slope")
    return dict(start=bounds["start"],stop=bounds["stop"],clock=bounds["clock"],
                page_ids=[r[0] for r in first],slope_nums=[r[1] for r in first])


def rank(values):
    """Independent upper-triangle enumeration by earlier day, then full sort."""
    slopes = [(values[j]-v)*(SCALE//(j-i)) for i,v in enumerate(values[:-1])
              for j in range(i+1,len(values))]
    slopes.sort()
    return slopes[45]


def review(position,p,values,slope,lo,edits):
    adjusted = [v*SCALE-j*slope for j,v in enumerate(values)]
    highest = max(adjusted)
    i = adjusted.index(highest)
    day = lo+i*DAY
    ordered = sorted(adjusted)
    baseline = ordered[6]+ordered[7]
    return (position,p,day,values[i],baseline,2*highest-baseline,2*SCALE,
            edits[p,day],edits[p,day-DAY] if i else None)


def _read(db,path,fields):
    result = db.execute("SELECT "+fields+" FROM read_parquet(?)",[path])
    while batch := result.fetchmany(8192):
        yield from batch


class Reference:
    """Compact, date-indexed raw inputs, no SQL aggregate or ranking reused."""
    def __init__(self,db,groups,paths):
        self.edits = Counter()
        self.ids,self.coverage,self.counts = [],[],{}
        self.values = array("i",[-1])*(sum(ROSTERS.values())*41)
        ids,rev_ids = set(),set()
        release = {base.FIRST_DAY+j*DAY:datetime.combine(base.FIRST_DAY+(j+2)*DAY,datetime.min.time())
                   for j in range(41)}
        for name,size in ROSTERS.items():
            group = groups[name]
            _require(len(group)==size and group==sorted(set(group)) and ids.isdisjoint(group)
                     and min(group)>0,"Bad or overlapping watchlists")
            ids.update(group)
            columns = {p:len(self.ids)+j for j,p in enumerate(group)}
            self.ids.extend(group)
            self.coverage.extend([0]*size)
            traffic_count = edit_count = 0
            for p,d,ready,visits in _read(db,paths[name]["traffic"],"page_id,day_utc,ready,visits"):
                _require(p in columns and d in release and release[d]==ready and 0<=visits<2**31,
                         "Bad visit or visibility time")
                idx,offset = columns[p],(d-base.FIRST_DAY).days
                loc = idx*41+offset
                _require(self.values[loc]==-1,"Repeated page-day")
                self.values[loc] = visits
                self.coverage[idx] |= 1<<offset
                traffic_count += 1
            for p,r,t in _read(db,paths[name]["edits"],"page_id,rev,ts"):
                _require(p in columns and r not in rev_ids and t is not None,"Invalid revision")
                self.edits[p,t.date()] += 1
                rev_ids.add(r)
                edit_count += 1
            self.counts[name] = dict(pages=size,traffic=traffic_count,revisions=edit_count,
                                     page_ids_sha256=_digest(group))
        self.scope_sha = _digest(sorted(ids))
        self.index = {p:i for i,p in enumerate(self.ids)}

    def top(self,args):
        offset = (args["start"]-base.FIRST_DAY).days
        mask = ((1<<14)-1)<<offset
        pages = []
        observed = complete = 0
        for i,coverage in enumerate(self.coverage):
            present = coverage&mask
            observed += present.bit_count()
            if present!=mask:
                continue
            complete += 1
            start = i*41+offset
            slope = rank(self.values[start:start+14].tolist())
            if slope>0:
                pages.append((self.ids[i],slope,SCALE))
        pages.sort(key=lambda r:(-r[1],r[0]))
        return pages[:args["k"]],dict(observed_rows=observed,complete_pages=complete,
                                     pair_slopes=complete*91,positive_pages=len(pages))

    def detail(self,first,lo):
        result = []
        for j,(p,slope,_) in enumerate(first,1):
            start = self.index[p]*41+(lo-base.FIRST_DAY).days
            result.append(review(j,p,self.values[start:start+14],slope,lo,self.edits))
        return result


class Backend:
    def __init__(self):
        inputs = base.Inputs()
        paths = {scope:inputs.sections(scope) for scope in ROSTERS}
        self.inputs = inputs.hashes.copy()
        self.db = db = duckdb.connect(":memory:",config={"threads":1,"memory_limit":MEMORY,
                                                         "max_temp_directory_size":"0B"})
        try:
            self.reference = Reference(db,inputs.groups,paths)
            for name in ("traffic","edits"):
                files = ",".join("'"+Path(v[name]).as_posix().replace("'","''")+"'" for v in paths.values())
                db.execute(f"CREATE VIEW {name} AS SELECT * FROM read_parquet([{files}])")
        except Exception:
            db.close()
            raise

    def close(self):
        self.db.close()

    def _query(self,tool,args):
        start = perf_counter_ns()
        cursor = self.db.execute(SQL[tool],args)
        rows = cursor.fetchall()
        duration = perf_counter_ns()-start
        base.check_rows(SCHEMA[tool],cursor.description,rows)
        return rows,duration

    def execute(self,tool,params,at,tenant,scope=SCOPE):
        args = bindings(tool,params,at,tenant,scope)
        first,first_ns = self._query(RANK,args)
        expected,counts = self.reference.top(args)
        _require(first==expected,"Ordered trend mismatch")
        keys = detail_args(args,first) if tool==REVIEW else None
        second,second_ns = [],None
        if keys is not None:
            second,second_ns = self._query(REVIEW,keys)
            _require(second==self.reference.detail(expected,args["start"]),"Peak review mismatch")
        rows = [list(row) for row in first]
        status = "empty_parent_skipped" if tool==REVIEW and not first else "verified"
        return dict(tool=tool,scope=scope,scope_sha256=self.reference.scope_sha,
                    snapshot=f"daily/{scope}/{args['clock'].date()}",at=at,tenant=tenant,
                    bounds={k:_wire(v) for k,v in args.items()},
                    bindings=None if keys is None else {k:_wire(v) for k,v in keys.items()},
                    first=rows,second=[list(map(_wire,r)) for r in second],parent_sha256=_digest(rows),
                    first_ns=first_ns,second_ns=second_ns,sql_calls=1+(keys is not None),
                    verified=True,status=status,counts=counts)


def _summary(numbers):
    seq = sorted(numbers)
    return dict(n=len(seq),minimum=seq[0],median=median(seq),p95=seq[ceil(len(seq)*0.95)-1],
                maximum=seq[-1],total=sum(seq))


def evaluate():
    results = []
    params = dict(k=20)
    with closing(Backend()) as backend:
        inputs = backend.inputs
        counts = backend.reference.counts
        for day in range(28):
            at = _wire(START+day*DAY)
            row = backend.execute(REVIEW,params,at,"alpha")
            row["text"] = {tool:text(tool,params,at,"alpha") for tool in TOOLS}
            results.append(row)
            print(at,row["counts"]["complete_pages"],len(row["first"]),row["first_ns"],row["second_ns"],flush=True)
    for path in [Path(__file__),Path(base.__file__),HISTORY/"expanded/wiki.py",*SQL_PATHS.values()]:
        inputs[path.relative_to(HISTORY).as_posix()] = base._sha(path)
    timing = {key:_summary(row[key] for row in results if row[key] is not None)
              for key in ("first_ns","second_ns")}
    days = {key:_summary(row["counts"][key] for row in results) for key in results[0]["counts"]}
    report = dict(
        scope=SCOPE,scope_sha256=results[0]["scope_sha256"],rosters=counts,
        totals={k:sum(x[k] for x in counts.values()) for k in ("pages","traffic","revisions")},
        disjoint=True,columns=COLUMNS,sql_sha256=SQL_HASHES,params=params,allowed_k=[10,20],
        days=len(results),daily_counts=days,query_ns=timing,
        sql_calls=sum(r["sql_calls"] for r in results),
        first_rows=sum(len(r["first"]) for r in results),second_rows=sum(len(r["second"]) for r in results),
        distinct_ranked_pages=len({p for r in results for p,_,_ in r["first"]}),
        prior_day_outside=sum(x[-1] is None for r in results for x in r["second"]),
        edited_peak_days=sum(x[-2]>0 for r in results for x in r["second"]),
        window="UTC [day-15, day-1), day is the date of arrival. Release is 48 h after the start of a visit day.",
        trend="Median of 91 pairwise daily slopes, exact denominator 360360. Only fully observed pages are ranked.",
        peak="Largest residual from the supplied slope and median intercept. Both numerators use denominator 720720.",
        visibility="Revision days are bounded to the same window. No causal interpretation of co-occurrence.",
        counts_note="The same page or page-day can contribute to multiple daily windows.",
        verification="Python ordered sort on raw page days and independently counted edits. Both tables checked in full.",
        measurement="One timed execution per day in chronological order, local DuckDB execute through fetchall. "
                    "Source checks, Python recomputation, contract checks and packaging excluded. "
                    "Source reading for verification precedes timing. No cold-cache control or isolated host. "
                    "Nearest rank p95, median averages the two central times.",
        duckdb=duckdb.__version__,threads=1,memory_limit=MEMORY,temp_limit="0B",
        cache_measured=False,requests_generated=False,
        purpose="Daily contract checks on the signed watchlists, outside the historical stream. No full-site claim.")
    return report,results,inputs


def _semantic(results):
    return [{k:v for k,v in row.items() if k not in ("first_ns","second_ns")} for row in results]


def write(report,results,inputs):
    daily = "daily.jsonl.gz"
    blobs = {"report.json":base._blob(report),daily:gzip.compress(b"".join(map(base._blob,results)),mtime=0)}
    files = {name:hashlib.sha256(data).hexdigest() for name,data in blobs.items()}
    manifest = OUT/"manifest.json"
    if manifest.exists():
        saved = json.loads(manifest.read_bytes())
        _require(saved["inputs"]==inputs and files.keys()==saved["files"].keys(),"Changed input or layout")
        for name in files:
            _require(base._sha(OUT/name)==saved["files"][name],"Changed evidence")
        with gzip.open(OUT/daily) as stream:
            old = [json.loads(line) for line in stream]
        _require(_semantic(old)==_semantic(results),"Different observations on replay")
        print("Rechecked all results. Stored timings preserved.")
        return
    blobs["manifest.json"] = base._blob(dict(inputs=inputs,files=files))
    OUT.mkdir(exist_ok=True)
    _require(not any(OUT.iterdir()),"Partial output exists")
    for name,data in blobs.items():
        with (OUT/name).open("xb") as stream:
            stream.write(data)
        _require((OUT/name).read_bytes()==data,"Output mismatch")


if __name__=="__main__":
    report,results,inputs = evaluate()
    write(report,results,inputs)
    print(json.dumps(report["query_ns"]))
