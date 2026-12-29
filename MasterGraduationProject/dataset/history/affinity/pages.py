"""Verify follow-up analyses without adding requests to the sealed v5 workload.

Run from dataset/history with python -B -m affinity.pages.
"""
from array import array
from collections import Counter,defaultdict
from datetime import date,datetime,timedelta
import gzip
import hashlib
import json
from pathlib import Path

from continuity import pages as base
from expanded.wiki import DAY, ENTRIES, HISTORY, _bind, _digest, _instant, _require, _wire, duckdb
from live.daily import _bindings as daily_bind

HERE = Path(__file__).resolve().parent
OUT = HISTORY/"results/affinity_pages"
EDIT,GAP = "rolling/edit_neighbors","extended/unmatched_runs"
FOLLOW = {EDIT:"pages_edit_followup",GAP:"pages_gap_evidence"}
STATES = ("other_id","other_title","missing_id_only","no_row")
COLUMNS = {
    FOLLOW[EDIT]:"list_position page_id edit_day days_observed subsequent_edits first_subsequent_utc followup_state".split(),
    FOLLOW[GAP]:("list_position page_id beginning last_day other_id_days other_title_days "
                 "missing_id_days no_row_days edited_days edits").split(),
}
TYPES = {FOLLOW[EDIT]:"BIGINT BIGINT DATE BIGINT BIGINT TIMESTAMP VARCHAR".split(),
         FOLLOW[GAP]:"BIGINT BIGINT DATE DATE BIGINT BIGINT BIGINT BIGINT BIGINT BIGINT".split()}
SCHEMA = {k:dict(outputs=[dict(name=n,sql_name=n,type=t) for n,t in zip(COLUMNS[k],TYPES[k],strict=True)])
          for k in COLUMNS}
SQL = {k:(HERE/"sql"/(k+".sql")).read_text(encoding="utf8") for k in COLUMNS}
SQL_HASHES = {k:hashlib.sha256(v.encode()).hexdigest() for k,v in SQL.items()}


def text(parent,scope,bounds):
    _,zh,en = base.EXTRA[scope] if scope in base.EXTRA else base.WIKI[scope]
    start,stop = bounds["start"],str(date.fromisoformat(bounds["stop"])-DAY)
    cn = f"在{zh}内，按 UTC 统计 {start} 至 {stop}，含首尾两天。"
    eng = f"For {en}, use {start} through {stop} inclusive in UTC. "
    if parent == EDIT:
        cn += ("请按页号列出窗口内有修订的页面、各页首次修订日、前后一天的访问量及后减前的差额。"
               "窗外或缺测的访问量留空，缺任一侧时不算差额。再按原序查该日后两个完整自然日内有无复修。"
               "只看窗内，列可观察天数、该期间修订次数和首次复修时间。一天也看不到时次数留空。"
               "区分已复修、完整两日未复修、尚未观察满两日且未见复修。")
        eng += ("For every edited page in page ID order, give its first edit date in the window, views on the "
                "previous and following days and the latter minus the former. Leave unavailable or out-of-window "
                "values blank and compare only known pairs. In that order check the next two full calendar days "
                "after the edit date. Within the window report days observed, revision count and first new edit "
                "time. Leave the count blank for zero days. Distinguish edited again, no edit in two complete "
                "days and incomplete observation without another edit.")
    else:
        _require(parent==GAP,"Unknown task")
        k,n = bounds["k"],bounds["min_days"]
        cn += (f"找出同页号同标题的访问记录连续缺失至少 {n} 天的最长 {k} 段，列页号、起日和天数。"
               "等长按页号再按起日升序。逐段核查缺口，按同标题异页号、同页号异标题、仅缺页号记录、无记录"
               "的优先顺序每天只归一类。按原序列各类天数、段内有修订的天数及修订次数。")
        eng += (f"List the {k} longest intervals of at least {n} days without views matched by both page ID and "
                "title. Give page ID, start date and length, breaking ties by page ID then start date ascending. "
                "For each interval in order count days by first applicable evidence: same title with another ID, "
                "same ID with another title, only records without an ID, or no record. Include edited days and "
                "revision counts during each interval.")
    return dict(zh=cn,en=eng)


def detail_args(parent,bounds,rows):
    if not rows:
        return None
    args = dict(start=bounds["start"],stop=bounds["stop"],page_ids=[r[0] for r in rows])
    if parent==EDIT:
        args.update(edit_days=[r[1] for r in rows])
    else:
        _require(parent==GAP,"Unknown parent")
        args.update(beginnings=[r[1] for r in rows],lengths=[r[2] for r in rows])
    return args


class Inputs(base.Inputs):
    def __init__(self):
        super().__init__()
        self.queries = {t:self.signed(HISTORY/"business"/(t+".sql")).read_text(encoding="utf8") for t in FOLLOW}

    def sections(self,scope):
        result = super().sections(scope)
        if scope not in base.EXTRA:
            result["cells"] = str(self.signed(HISTORY/"results/live_sources/daily_cells.parquet"))
        return result

    def examples(self):
        paths = [self.signed(base.V5/name) for name in ("requests.jsonl.gz","bindings.jsonl.gz","dual/trace.jsonl.gz")]
        by_scope = defaultdict(list)
        for pos,(raw,plan,line) in enumerate(zip(*map(base._records,paths),strict=True),1):
            b = json.loads(plan)
            if b["action"]!="independent" or b["intent"] not in FOLLOW:
                continue
            r,t = json.loads(raw),json.loads(line)
            _require(r["id"]==t["id"]==b["id"] and r["at"]==t["at"] and r["parent"] is None
                     and b["scope"]=="wiki" and b["steps"]==[b["intent"]] and len(t["steps"])==1,
                     "Invalid v5 join")
            step = t["steps"][0]
            # The ordered rows are bound by the signed trace and reference digest.
            # Keep no second monthly copy of these large page lists in memory.
            _require(_digest(step.pop("rows"))==step["reference_sha256"],"Trace digest mismatch")
            by_scope[b["object"]].append((pos,r,b,step))
        _require(pos==50101,"Incomplete v5 stream")
        return by_scope


def _gaps(series,lo,hi,minimum):
    d = lo
    while d<hi:
        if not series(d):
            d += DAY
            continue
        begin = d
        while d<hi and series(d):
            d += DAY
        if (d-begin).days >= minimum:
            yield str(begin),(d-begin).days


def _followup(times,d,hi):
    n = min(2,(hi-d).days-1)
    later = [t for t in times if 1 <= (t.date()-d).days <= n]
    status = "edited_again" if later else ("right_censored" if n<2 else "none_in_two_days")
    return n,len(later) if n else None,min(later,default=None),status


class Evidence:
    """Independent reads from signed Parquet, bounded to a single scope."""
    def __init__(self,db,paths,ids):
        self.ids = {p:j for j,p in enumerate(ids)}
        self.edits = defaultdict(list)
        for p,ts in db.execute("SELECT page_id,ts FROM read_parquet(?)",[paths["edits"]]).fetchall():
            if p in self.ids:
                self.edits[p].append(ts)
        # The first task only needs visits for pages that have a revision.
        self.views = {p:array("q",[-1])*41 for p in self.edits}
        cur = db.execute("SELECT page_id,day_utc,visits,ready FROM read_parquet(?)",[paths["traffic"]])
        while batch := cur.fetchmany(4096):
            for p,d,n,ready in batch:
                if p in self.views:
                    off = (d-base.FIRST_DAY).days
                    _require(0<=off<41 and self.views[p][off]==-1 and n>=0 and
                             ready==datetime.combine(d+2*DAY,datetime.min.time()),"Invalid traffic")
                    self.views[p][off] = n
        if "cells" in paths:
            self.cells = {p:bytearray([255])*41 for p in ids}
            cur = db.execute("SELECT * FROM read_parquet(?)",[paths["cells"]])
            while batch := cur.fetchmany(4096):
                for p,d,ready,n,noid,other,alias,state in batch:
                    if p not in self.ids:
                        continue
                    off = (d-base.FIRST_DAY).days
                    _require(0<=off<41 and self.cells[p][off]==255 and
                             ready==datetime.combine(d+2*DAY,datetime.min.time()),"Duplicate or invalid cell")
                    # Derive the priority from raw columns, independently of the SQL state.
                    code = (0 if n is not None else 1 if other is not None else 2 if alias is not None
                            else 3 if noid is not None else 4)
                    _require(state==(STATES[code-1] if code else "direct_positive" if n else "direct_zero"),
                             "Unconfirmed observation state")
                    self.cells[p][off] = code
            _require(all(255 not in row for row in self.cells.values()),"Incomplete daily cells")

    def parent(self,name,args):
        lo,hi = (date.fromisoformat(args[k]) for k in ("start","stop"))
        if name==GAP:
            runs = [(p,d,n) for p,v in self.cells.items()
                    for d,n in _gaps(lambda day: v[(day-base.FIRST_DAY).days],lo,hi,args["min_days"])]
            return sorted(runs,key=lambda r:(-r[2],r[0],r[1]))[:args["k"]]
        rows = []
        for p,times in sorted(self.edits.items()):
            d = min((t.date() for t in times if lo<=t.date()<hi),default=None)
            if d is None:
                continue
            def view(day):
                if lo<=day<hi:
                    n = self.views[p][(day-base.FIRST_DAY).days]
                    return n if n>=0 else None
            a,b = view(d-DAY),view(d+DAY)
            rows.append((p,str(d),a,b,None if None in (a,b) else b-a))
        return rows

    def detail(self,name,args):
        hi = date.fromisoformat(args["stop"])
        rows = []
        for j,p in enumerate(args["page_ids"]):
            times = self.edits.get(p,[])
            if name==EDIT:
                day = date.fromisoformat(args["edit_days"][j])
                rows.append((j+1,p,day,*_followup(times,day,hi)))
            else:
                start = date.fromisoformat(args["beginnings"][j])
                n = args["lengths"][j]
                end = start+(n-1)*DAY
                offset = (start-base.FIRST_DAY).days
                counts = Counter(self.cells[p][offset:offset+n])
                _require(not counts[0] and sum(counts.values())==n,"Invalid gap")
                edits = [ts.date() for ts in times if start<=ts.date()<=end]
                rows.append((j+1,p,start,end,*(counts[x] for x in range(1,5)),len(set(edits)),len(edits)))
        return rows


class Backend(base.Backend):
    def __init__(self,inputs,scope):
        self.scope,self.inputs = scope,inputs
        ids = inputs.groups[scope]
        _require(ids and ids==sorted(set(ids)),"Unexpected cohort")
        self.scope_sha = _digest(ids)
        paths = inputs.sections(scope)
        self.db = db = duckdb.connect(":memory:",config={"threads":1,"memory_limit":"96MB",
                                                        "max_temp_directory_size":"0B"})
        try:
            self.reference = Evidence(db,paths,ids)
            db.execute("SET VARIABLE clock = TIMESTAMP '2025-02-01'")
            db.execute("CREATE TABLE chosen AS SELECT unnest(?::BIGINT[]) AS page_id",[ids])
            for table,path in paths.items():
                field = "ts" if table=="edits" else "ready"
                path = path.replace("'","''")
                db.execute(f"""CREATE VIEW {table} AS SELECT s.* FROM read_parquet('{path}') s
                            SEMI JOIN chosen USING(page_id) WHERE {field}<=getvariable('clock')""")
        except Exception:
            db.close()
            raise

    def execute(self,parent,params,at,tenant,signed_step=None):
        _require(parent in FOLLOW,"Bad parent")
        when = _instant(at)
        if parent==GAP:
            _require(self.scope not in base.EXTRA and params.get("min_days")==2 and params.get("k") in (10,20),
                     "Gap evidence unavailable or invalid arguments")
            clock,bounds = daily_bind(parent,params,when,tenant,self.inputs.rules)
        else:
            clock,bounds = _bind(parent,params,when,tenant,self.inputs.rules)
        self.db.execute("SET VARIABLE clock = ?",[clock])
        rows = self.query(self.inputs.queries[parent],bounds,ENTRIES[parent],self.reference.parent(parent,bounds))
        snap = f"daily/{self.scope}/{clock.date()}"
        fingerprint = _digest(rows)
        if signed_step is not None:
            expected = dict(tool=parent,bindings=bounds,reference_sha256=fingerprint,as_of=_wire(clock),
                            host="gpu04",verified=True,scope=self.scope,scope_sha256=self.scope_sha,
                            snapshot=snap,sql_calls=1,status="ok" if rows else "empty",
                            sql_sha256=ENTRIES[parent]["sql_sha256"])
            _require(all(signed_step.get(k)==v for k,v in expected.items()),"Signed first step mismatch")
        detail = FOLLOW[parent]
        args = detail_args(parent,bounds,rows)
        values = [] if args is None else self.query(SQL[detail],args,SCHEMA[detail],self.reference.detail(parent,args))
        _require(len(values)==len(rows),"Missing or repeated follow-up")
        return dict(parent=parent,detail=detail,scope=self.scope,snapshot=snap,scope_sha256=self.scope_sha,
                    bounds=bounds,bindings=args,rows=rows,values=values,sql_calls=1+(args is not None),
                    parent_sha256=fingerprint,status="verified" if rows else "empty_parent_skipped")


def validate():
    inputs = Inputs()
    groups = inputs.examples()
    checks,stats,examples = [],{k:Counter() for k in FOLLOW},{}
    for scope,items in sorted(groups.items()):
        backend = Backend(inputs,scope)
        try:
            for pos,r,b,s in items:
                name = b["intent"]
                info = backend.execute(name,b["params"],r["at"],r["tenant"],s)
                rows,values,keys = info.pop("rows"),info.pop("values"),info.pop("bindings")
                c = stats[name]
                c["parents"] += 1
                c["empty_skipped"] += not rows
                c["detail_calls"] += bool(rows)
                c["detail_rows"] += len(values)
                if name==EDIT:
                    c["missing_neighbor_delta"] += sum(x[4] is None for x in rows)
                    for v in values:
                        c[v[-1]] += 1
                        c[f"observed_{v[3]}_days"] += 1
                else:
                    for v in values:
                        c["intervals_with_edits"] += v[-1]>0
                        c["intervals_with_alternate_evidence"] += any(v[4:7])
                        for field,n in zip(STATES,v[4:8]):
                            c[field+"_days"] += n
                checks.append(dict(info,v5_row=pos,id=r["id"],detail_sha256=_digest(values),
                                   ordered_bindings_sha256=_digest(keys),detail_rows=len(values)))
                if rows and (name not in examples or examples[name]["v5_row"]>pos):
                    examples[name] = dict(v5_row=pos,id=r["id"],scope=scope,at=r["at"],
                        original_text=r["text"],proposed_text=text(name,scope,info["bounds"]),parameters=b["params"],
                        row_count=len(rows),first_parent_rows=rows[:5],first_detail_rows=values[:5])
        finally:
            backend.close()
            del backend
        print(scope,len(items),"checked",flush=True)
    _require(len({c["id"] for c in checks})==len(checks)==461,"Eligibility disagreement")
    checks.sort(key=lambda x:x["v5_row"])
    contracts = {}
    for name,tool in FOLLOW.items():
        slots = dict(width_days=[3,7])
        keys = dict(start="DATE",stop="DATE",page_ids="BIGINT[]")
        if name==EDIT:
            keys["edit_days"] = "DATE[]"
        else:
            keys.update(beginnings="DATE[]",lengths="INTEGER[]")
            slots.update(k=[10,20],min_days=[2])
        contracts[name] = dict(inputs=slots,detail=tool,detail_bindings=keys,columns=SCHEMA[tool]["outputs"],
                               parent_sha256=ENTRIES[name]["sql_sha256"],detail_sha256=SQL_HASHES[tool])
    report = dict(inputs=inputs.hashes,builder_sha256=base._sha(Path(__file__)),duckdb=duckdb.__version__,
                  support_sha256=base._sha(Path(base.__file__)),contracts=contracts,counts=stats,
                  scope_counts={k:len(v) for k,v in groups.items()},examples=examples,
                  requests_generated=False,cache_measured=False,
                  purpose="Only first steps existed in v5. Follow-ups test contracts on all independent inputs.",
                  window="UTC [arrival date - 1 - 2*width_days, arrival date - 1), with a 48-hour release lag.",
                  order="Follow the parent output, including multiple gaps for the same page. Empty input skips SQL.",
                  gap_priority=list(STATES),sample_rule="First nonempty v5 input per tool, first five rows only.")
    return report,checks


def main():
    report,checks = validate()
    blobs = {"report.json":base._blob(report),
             "checks.jsonl.gz":gzip.compress(b"".join(map(base._blob,checks)),mtime=0)}
    manifest = {name:dict(bytes=len(data),sha256=hashlib.sha256(data).hexdigest()) for name,data in blobs.items()}
    blobs["manifest.json"] = base._blob(manifest)
    OUT.mkdir(exist_ok=True)
    for key,data in blobs.items():
        p = OUT/key
        if not p.exists():
            with p.open("xb") as f:
                f.write(data)
        _require(p.read_bytes()==data,"Output differs, not overwriting "+str(p))
    print(json.dumps(report["counts"]))


if __name__ == "__main__":
    main()
