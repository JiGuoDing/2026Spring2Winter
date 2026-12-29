"""Ordered, independently verified follow-ups to two existing page analyses.

Run from dataset/history with python -B -m relations.pages. Old requests and
results stay untouched. No follow-up is inserted into the historical stream.
"""
from collections import Counter, defaultdict
from datetime import date, datetime
import gzip
import hashlib
import json
from pathlib import Path

from business.catalog.contract import bind
from continuity import pages as base
from expanded.wiki import DAY, ENTRIES, HISTORY, _digest, _instant, _require, _wire, duckdb

HERE = Path(__file__).resolve().parent
OUT = HISTORY/"results/relations_pages"
PEAK = "rolling/peak_overlap"
CITATION = "revisions/citation_transitions"
FOLLOW = {PEAK:"pages_peak_context",CITATION:"pages_citation_check"}
TOOLS = tuple(FOLLOW.values())
COLUMNS = {
    FOLLOW[PEAK]:("list_position page_id peak_days edited_peak_days other_days other_edited_days "
                  "diff_numerator diff_denominator").split(),
    FOLLOW[CITATION]:"list_position page_id change_at direction rev next_at next_rev next_refs outcome".split(),
}
TYPES = {FOLLOW[PEAK]:["BIGINT"]*8,
         FOLLOW[CITATION]:"BIGINT BIGINT TIMESTAMP VARCHAR BIGINT TIMESTAMP BIGINT INTEGER VARCHAR".split()}
SCHEMA = {k:dict(outputs=[dict(name=n,sql_name=n,type=t) for n,t in zip(COLUMNS[k],TYPES[k],strict=True)])
          for k in TOOLS}
SQL = {k:(HERE/"sql"/(k+".sql")).read_text(encoding="utf8") for k in TOOLS}
SQL_HASHES = {k:hashlib.sha256(v.encode()).hexdigest() for k,v in SQL.items()}


def bindings(parent,params,when,tenant,rules):
    _require(parent in FOLLOW and type(params) is dict and params.keys()=={"width_days"}
             and type(params["width_days"]) is int and params["width_days"] in (3,7),
             "Expected a three- or seven-day half window")
    day = datetime.combine(when.date(),datetime.min.time())
    stop = day.date()-DAY
    values = dict(start=stop-2*params["width_days"]*DAY,stop=stop)
    args = bind(dict(ENTRIES[parent],time_profile="daily"),values,tenant=tenant,
                arrival=when,as_of=day,rules=rules)
    return day,{k:_wire(v) for k,v in args.items()}


def text(parent,scope,bounds):
    _require(parent in FOLLOW and (scope in base.WIKI or (scope in base.EXTRA and parent==PEAK)),
             "Scope not supported by this tool")
    _,zh,en = base.EXTRA[scope] if scope in base.EXTRA else base.WIKI[scope]
    lo,hi = bounds["start"],str(date.fromisoformat(bounds["stop"])-DAY)
    cn = f"在{zh}内，按 UTC 统计 {lo} 至 {hi}，含首尾两日。"
    eng = f"For {en}, use {lo} through {hi} inclusive in UTC. "
    if parent==PEAK:
        cn += ("仅看每天有访问记录的页面，按页号列各页达到本页最高访问量的天数、其中发生修订的天数，"
               "并列峰值日全部计入。再按原序列出非峰值天数及其中有修订的天数。"
               "比较峰值日与非峰值日各自的修订日占比，给出前者减后者的分子、分母。"
               "同日多次修订只算一天。若没有非峰值日，差值两项留空。")
        eng += ("For pages observed every day, list each page’s number of days at its own maximum views and "
                "how many of those days had edits. Include all ties and order by page ID. In the same order "
                "show nonpeak days and edited nonpeak days. Give the numerator and denominator of the difference "
                "in the fraction of days edited, peak minus nonpeak. Count each day at most once. Leave both "
                "parts of the difference blank if every day was a peak.")
    else:
        cn += ("按页号列出有修订的页面，分别给出显式引注标记首次从零变为正数、从正数变为零的可核时间，"
               "再列不可核的修订对数。逐页按发生时间核查这些转换，给出修订号和窗内紧接的下一次修订号与时间。"
               "仅在直接相连且可核时列后者的标记数，说明有无标记的状态延续还是反转。"
               "分别标明窗内无后续、版本未直接相连或证据不足，不跳过缺证修订。")
        eng += ("For each edited page in ID order, show the first verified switch from zero to positive explicit "
                "reference markers and the first from positive to zero, plus the count of unverifiable revision "
                "pairs. In that order, check each reported switch chronologically within page. Show the revision "
                "ID and the immediate next in-window revision’s time and ID. Report its marker count and whether "
                "the presence of markers persisted or reversed only if the direct link and evidence are verified. "
                "Distinguish no later revision in the window, broken links and missing evidence. Never skip ahead.")
    return dict(zh=cn,en=eng)


def detail_args(parent,bounds,rows):
    _require(parent in FOLLOW,"Unknown parent")
    if not rows:
        return None
    if parent==PEAK:
        return dict(bounds,page_ids=[r[0] for r in rows],peak_days=[r[1] for r in rows],
                    edited_peak_days=[r[2] for r in rows])
    keys = [(i,t,d) for i,a,b,_ in rows for t,d in sorted(
            (t,d) for t,d in ((a,"gained"),(b,"lost")) if t is not None)]
    if not keys:
        return None
    return dict(bounds,page_ids=[k[0] for k in keys],moments=[k[1].removesuffix("Z") for k in keys],
                directions=[k[2] for k in keys])


class Inputs(base.Inputs):
    def __init__(self):
        super().__init__()
        self.queries = {name:self.signed(HISTORY/"business"/(name+".sql")).read_text(encoding="utf8")
                        for name in FOLLOW}
        path = self.signed(HISTORY/"results/rolling_inputs_jan31/pairs.json")
        data = json.loads(path.read_bytes())
        _require(data["columns"]=="page_id rev ts parent status parent_bytes child_bytes parent_refs child_refs".split()
                 and data["rows_sha256"]==_digest(data["rows"]), "Invalid revision pair evidence")
        self.raw = data["rows"]
        self.pairs = [(i,r,datetime.fromisoformat(t),p,s,b,a) for i,r,t,p,s,_,_,b,a in self.raw]
        _require(len(self.pairs)==len({(i,t) for i,r,t,*_ in self.pairs})==1893,
                 "Ambiguous timestamp anchor")
        _require(all((s=="paired" and b is not None and a is not None) or
                     (s!="paired" and b is None and a is None) for i,r,t,p,s,b,a in self.pairs),
                 "Partial citation evidence")

    def examples(self):
        names = ("requests.jsonl.gz","bindings.jsonl.gz","dual/trace.jsonl.gz")
        files = [self.signed(base.V5/n) for n in names]
        by_scope = defaultdict(list)
        for pos,(raw,plan,line) in enumerate(zip(*map(base._records,files),strict=True),1):
            b = json.loads(plan)
            if b["action"]!="independent" or b["intent"] not in FOLLOW:
                continue
            r,t = json.loads(raw),json.loads(line)
            _require(r["id"]==b["id"]==t["id"] and r["at"]==t["at"] and r["parent"] is None
                     and b["scope"]=="wiki" and b["steps"]==[b["intent"]] and len(t["steps"])==1,
                     "Unexpected v5 record")
            step = t["steps"][0]
            _require(_digest(step.pop("rows"))==step["reference_sha256"],"Changed v5 trace")
            by_scope[b["object"]].append((pos,r,b,step))
        _require(pos==50101,"Incomplete request history")
        return by_scope


def _change(old,new):
    if old is None or new is None:
        return None
    if old==0<new:
        return "gained"
    if old>0 and new==0:
        return "lost"
    return None


def _review(sequence,index):
    _,rev,t,_,_,old,new = sequence[index]
    head = (t,_change(old,new),rev)
    if index+1==len(sequence):
        return (*head,None,None,None,"no_later_revision")
    _,next_rev,next_at,parent,_,before,after = sequence[index+1]
    if parent!=rev:
        return (*head,next_at,next_rev,None,"unlinked")
    if before!=new or after is None:
        return (*head,next_at,next_rev,None,"unverified")
    state = "retained" if bool(new)==bool(after) else "reversed"
    return (*head,next_at,next_rev,after,state)


class Evidence(base.Evidence):
    def __init__(self,db,paths,ids,pairs):
        super().__init__(db,paths,ids)
        self.pairs = defaultdict(list)
        for event in pairs:
            if event[0] in self.index:
                self.pairs[event[0]].append(event)
        for events in self.pairs.values():
            events.sort(key=lambda v:v[2])
        self.active = {i:{t.date() for t in times} for i,times in self.edits.items()}

    def _peak(self,lo,hi):
        days = [lo+j*DAY for j in range((hi-lo).days)]
        series = [self.visits[d] for d in days]
        for p,idx in self.index.items():
            views = [d[idx] for d in series]
            if -1 in views:
                continue
            high = max(views)
            peaks = [d for d,n in zip(days,views) if n==high]
            active = self.active.get(p,())
            yield p,len(peaks),sum(d in active for d in peaks)

    def parent(self,name,args):
        lo,hi = (date.fromisoformat(args[k]) for k in ("start","stop"))
        if name==PEAK:
            return list(self._peak(lo,hi))
        rows = []
        for p,events in sorted(self.pairs.items()):
            visible = [e for e in events if lo<=e[2].date()<hi]
            if not visible:
                continue
            first = {}
            for _,_,t,_,_,a,b in visible:
                first.setdefault(_change(a,b),t)
            rows.append((p,first.get("gained"),first.get("lost"),sum(e[-1] is None for e in visible)))
        return rows

    def detail(self,name,args):
        lo,hi = (date.fromisoformat(args[k]) for k in ("start","stop"))
        rows = []
        for j,p in enumerate(args["page_ids"]):
            if name==PEAK:
                peaks = args["peak_days"][j]
                active = args["edited_peak_days"][j]
                n = (hi-lo).days-peaks
                edits = sum(lo<=d<hi for d in self.active.get(p,()))-active
                _require(0<=edits<=n and 0<=active<=peaks,"Invalid peak-day counts")
                rows.append((j+1,p,peaks,active,n,edits,active*n-edits*peaks if n else None,
                             n*peaks if n else None))
            else:
                t = datetime.fromisoformat(args["moments"][j])
                events = [e for e in self.pairs[p] if lo<=e[2].date()<hi]
                idx = next(k for k,event in enumerate(events) if event[2]==t)
                detail = _review(events,idx)
                _require(detail[1]==args["directions"][j],"Not the reported marker transition")
                rows.append((j+1,p,*detail))
        return rows


class Backend(base.Backend):
    def __init__(self,inputs,scope):
        self.scope,self.inputs = scope,inputs
        _require(scope in base.WIKI or scope in base.EXTRA,"Unsupported roster")
        ids = inputs.groups[scope]
        _require(ids and ids==sorted(set(ids)),"Unexpected cohort")
        self.scope_sha = _digest(ids)
        paths = inputs.sections(scope)
        self.db = db = duckdb.connect(":memory:",config={"threads":1,"memory_limit":"128MB",
                                                        "max_temp_directory_size":"0B"})
        try:
            self.reference = Evidence(db,paths,ids,inputs.pairs if scope in base.WIKI else ())
            db.execute("SET VARIABLE clock = TIMESTAMP '2025-02-01'")
            db.execute("CREATE TABLE chosen AS SELECT unnest(?::BIGINT[]) AS page_id",[ids])
            for table,path in paths.items():
                field = "ts" if table=="edits" else "ready"
                path = path.replace("'","''")
                db.execute(f"""CREATE VIEW {table} AS SELECT s.* FROM read_parquet('{path}') s
                            SEMI JOIN chosen USING(page_id) WHERE {field}<=getvariable('clock')""")
            if scope in base.WIKI:
                # In particular, do not silently skip a revision missing both texts.
                events = db.execute("SELECT page_id,rev,ts,parent FROM read_parquet(?)",[paths["edits"]]).fetchall()
                _require(sorted(events)==sorted(e[:4] for e in inputs.pairs),"Incomplete citation evidence")
                db.execute("""CREATE TABLE raw_pairs(page_id BIGINT,rev BIGINT,ts TIMESTAMP,parent BIGINT,
                              status VARCHAR,parent_bytes BIGINT,child_bytes BIGINT,parent_refs INTEGER,child_refs INTEGER)""")
                db.execute("INSERT INTO raw_pairs SELECT "+",".join(["unnest(?)"]*9),
                           [list(col) for col in zip(*inputs.raw,strict=True)])
                db.execute("""CREATE VIEW pairs AS SELECT p.* FROM raw_pairs p SEMI JOIN chosen USING(page_id)
                              WHERE ts<=getvariable('clock')""")
        except Exception:
            db.close()
            raise

    def execute(self,parent,params,at,tenant,signed_step=None):
        _require(parent==PEAK or (parent==CITATION and self.scope in base.WIKI),"Unavailable parent evidence")
        clock,bounds = bindings(parent,params,_instant(at),tenant,self.inputs.rules)
        self.db.execute("SET VARIABLE clock = ?",[clock])
        rows = self.query(self.inputs.queries[parent],bounds,ENTRIES[parent],self.reference.parent(parent,bounds))
        snap = f"daily/{self.scope}/{clock.date()}"
        fingerprint = _digest(rows)
        if signed_step is not None:
            expected = dict(tool=parent,bindings=bounds,reference_sha256=fingerprint,as_of=_wire(clock),
                            host="gpu04",verified=True,scope=self.scope,scope_sha256=self.scope_sha,
                            snapshot=snap,sql_calls=1,status="ok" if rows else "empty",
                            sql_sha256=ENTRIES[parent]["sql_sha256"])
            _require(all(signed_step.get(k)==v for k,v in expected.items()) and signed_step.get("rows",rows)==rows,
                     "Signed first step mismatch")
        detail = FOLLOW[parent]
        args = detail_args(parent,bounds,rows)
        values = [] if args is None else self.query(SQL[detail],args,SCHEMA[detail],self.reference.detail(parent,args))
        _require(len(values)==(0 if args is None else len(args["page_ids"])),"Follow-up size mismatch")
        status = "verified" if values else "no_selected_keys" if rows else "empty_parent_skipped"
        return dict(parent=parent,detail=detail,scope=self.scope,snapshot=snap,scope_sha256=self.scope_sha,
                    bounds=bounds,bindings=args,rows=rows,values=values,sql_calls=1+(args is not None),
                    parent_sha256=fingerprint,status=status)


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
                c["parent_rows"] += len(rows)
                c["empty_skipped"] += not rows
                c["no_selected_keys"] += info["status"]=="no_selected_keys"
                c["detail_calls"] += keys is not None
                c["detail_rows"] += len(values)
                if name==PEAK:
                    for v in values:
                        c["edited_nonpeak"] += bool(v[5])
                        num = v[6]
                        c["undefined" if num is None else "positive" if num>0 else "negative" if num<0 else "equal"] += 1
                else:
                    c["unknown_pair_occurrences"] += sum(row[-1] for row in rows)
                    c["both_changes"] += sum(a is not None and b is not None for _,a,b,_ in rows)
                    for v in values:
                        c[v[-1]] += 1
                        c[v[3]] += 1
                checks.append(dict(info,v5_row=pos,id=r["id"],detail_sha256=_digest(values),parent_rows=len(rows),
                                   ordered_bindings_sha256=_digest(keys),detail_rows=len(values)))
                if values and (name not in examples or examples[name]["v5_row"]>pos):
                    selected = rows if name==PEAK else [r for r in rows if r[1] or r[2]]
                    examples[name] = dict(v5_row=pos,id=r["id"],scope=scope,at=r["at"],
                        original_text=r["text"],proposed_text=text(name,scope,info["bounds"]),parameters=b["params"],
                        row_count=len(rows),first_selected_parent_rows=selected[:5],first_detail_rows=values[:5])
                del rows,values,keys
        finally:
            backend.close()
            del backend
        print(scope,len(items),"checked",flush=True)
    _require(len({c["id"] for c in checks})==len(checks)==609 and
             Counter(c["parent"] for c in checks)=={PEAK:289,CITATION:320},"Eligibility disagreement")
    checks.sort(key=lambda x:x["v5_row"])
    contracts = {}
    for name,tool in FOLLOW.items():
        keys = dict(start="DATE",stop="DATE",page_ids="BIGINT[]")
        if name==PEAK:
            keys.update(peak_days="BIGINT[]",edited_peak_days="BIGINT[]")
        else:
            keys.update(moments="TIMESTAMP[]",directions="VARCHAR[]")
        contracts[name] = dict(inputs=dict(width_days=[3,7]),detail=tool,detail_bindings=keys,
                               scopes=sorted(inputs.groups if name==PEAK else base.WIKI),
                               columns=SCHEMA[tool]["outputs"],parent_sha256=ENTRIES[name]["sql_sha256"],
                               detail_sha256=SQL_HASHES[tool])
    report = dict(inputs=inputs.hashes,builder_sha256=base._sha(Path(__file__)),duckdb=duckdb.__version__,
                  support_sha256=base._sha(Path(base.__file__)),contracts=contracts,counts=stats,
                  scope_counts={k:len(v) for k,v in groups.items()},examples=examples,
                  requests_generated=False,cache_measured=False,
                  purpose="Only first steps existed in v5. Follow-ups test contracts on all independent inputs.",
                  window="UTC [arrival date - 1 - 2*width_days, arrival date - 1), with a 48-hour visit release lag.",
                  unit="Counts include repeated occurrences across overlapping windows. They are not distinct pages.",
                  order="Follow parent order. Check up to two actual transitions per page in chronological order.",
                  skipped="Do not run a second query on empty parents or when no transition was selected.",
                  sample_rule="First v5 input per tool with detail keys, first five eligible and detail rows only.")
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
