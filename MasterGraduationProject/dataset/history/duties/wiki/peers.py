"""Absolute volumes and relative changes of the original peak IDs and their peers.

Run python -B -m duties.wiki.peers --capture once from dataset/history.
Omit --capture to verify existing local receipts only.
"""
import argparse
from datetime import date
from fractions import Fraction
from statistics import median

from duties.wiki import capture as source,worker
from expanded.wiki import _digest
from followup import peak_context as prior
from longscan.site_run import DAY,ROOT,RESULTS,digest,remote
from longscan.web import read,write
from seasonal.peak_worker import check

OUT = source.OUT
WEEKS,SCOPE,RANK = prior.WEEKS,prior.SCOPE,prior.RANK
latest,calendar = prior.latest,prior.calendar
TOOL = REVIEW = worker.TOOL
TOOLS = (RANK,TOOL)
COLUMNS = {RANK:prior.COLUMNS[RANK],TOOL:worker.COLUMNS}
SQL_HASHES = {RANK:prior.SQL_HASHES[RANK],TOOL:digest(source.SQL)}
OUTPUTS = [s+".json" for s in WEEKS]+["report.json"]
CATALOG = RESULTS/"followup_catalog.json"


def bindings(tool,params,at,tenant,scope=SCOPE):
    check(tool in TOOLS,"Unknown peak service")
    return prior.bindings(RANK,params,at,tenant,scope)


def text(tool,params,at,tenant,scope=SCOPE):
    span = bindings(tool,params,at,tenant,scope)
    prompt = prior.text(RANK,params,at,tenant,scope)
    if tool==RANK:
        return prompt
    start = date.fromisoformat(span["start"])
    prompt["zh"] += (f"再按原序看同期变化。用 {start-7*DAY} 至 {start-DAY} 的网页访问总量选对照，"
                     "该周每天都要有记录。给每个上榜页号选总量绝对差最小的另外 20 个页号，同差按小页号优先。"
                     "按目标峰值日统一对齐，比较峰前七天与峰后第 8 至 14 天。列峰值日、目标与对照页号及三段访问总量。"
                     "列入选数、两期齐全数和上涨、持平、下降数。再列可比较增幅的对照数及目标增幅超过、等于、低于"
                     "对照的个数。仅七天齐全时给总量，增幅要求双方峰前总量均为正。选组周缺测不入选，后续缺测不换页。"
                     "无可比样本时保留零样本量，比较结果留空。")
    prompt["en"] += (f" In rank order compare concurrent changes. Match on total web views from {start-7*DAY} "
                     f"through {start-DAY} with all seven days observed. Select the 20 other logged IDs with "
                     "the smallest absolute gaps, breaking ties by smaller ID. Use the target's peak date for "
                     "all comparisons. Compare the seven days before it with days +8 to +14. Show peak date, "
                     "IDs and all three totals per ID. Count peers selected, complete, up, flat and down. "
                     "Give the number with comparable growth rates and how many rates the target exceeded, "
                     "matched or trailed. Require seven days per total and positive pre-peak totals on both "
                     "sides for rates. Exclude incomplete matching weeks, never replace peers for later gaps, "
                     "and show zero sample size with blank comparisons when none are possible.")
    return prompt


def _inputs():
    files = [source.HERE/"peers.py",source.HERE/"capture.py",source.WORKER,source.SQL,CATALOG,source.SOURCE,
             *[prior.OUT/name for name in ("measurements.json","report.json","manifest.json")]]
    return {**prior._inputs(),**{f.relative_to(ROOT).as_posix():digest(f) for f in files}}


def _check(row,w,rank,history):
    result = row["tools"][TOOL]
    expected_days = [d.strftime("%Y%m%d") for d in worker.days(date.fromisoformat(w["start"]),rank)]
    check(row["span"]==w and row["config"]==worker.CONFIG and row["days"]==expected_days
          and result["ns"]>0 and result["sql_calls"]==1 and result["status"]=="verified"
          and len(result["rows"])==len(rank)==len(history)==20,"Changed clock or structure")
    for i,(r,head,old) in enumerate(zip(result["rows"],rank,history,strict=True),1):
        check(r[:3]==old[:3]==[i,*head[:2]] and r[4:6]==old[6:8],"Different target or window")
        ids,volumes,before,second = r[15:]
        n = r[6]
        check(0<=n<=20 and n==len(ids)==len(set(ids))==len(volumes)==len(before)==len(second)
              and r[1] not in ids and (r[3] is not None or n==0),"Unexpected peer count")
        order = [(abs(v-r[3]),p) for p,v in zip(ids,volumes)]
        check(order==sorted(order) and all(p>0 for p in ids),"Incorrect peer order")
        changes = [b-a for a,b in zip(before,second) if a is not None and b is not None]
        rates = [r[5]*a-r[4]*b for a,b in zip(before,second)
                 if r[4] and r[5] is not None and a and b is not None]
        check(r[7:11]==[len(changes),*worker.signed_counts(changes)]
              and r[11:15]==[len(rates),*worker.signed_counts(rates)],"Wrong comparison denominator")
    return result


def _summary(rows):
    available = [r for r in rows if r[11]]
    gaps = [Fraction(abs(r[16][-1]-r[3]),r[3]) for r in rows if r[3] and r[6]]
    return dict(positions=len(rows),distinct_targets=len({r[1] for r in rows}),
                missing_match_week=sum(r[3] is None for r in rows),
                selected=sum(r[6] for r in rows),distinct_peer_ids=len({p for r in rows for p in r[15]}),
                complete=sum(r[7] for r in rows),comparable=sum(r[11] for r in rows),
                target_growth_ahead_of_majority=sum(r[12]*2>r[11] for r in available),
                target_growth_behind_majority=sum(r[14]*2>r[11] for r in available),
                neither_majority=sum(max(r[12],r[14])*2<=r[11] for r in available),
                no_rates=len(rows)-len(available),
                peers_majority_down=sum(bool(r[7]) and r[10]*2>r[7] for r in rows),
                target_down_but_ahead_of_majority=sum(r[5]<r[4] and r[12]*2>r[11] for r in available),
                target_up_but_behind_majority=sum(r[5]>r[4] and r[14]*2>r[11] for r in available),
                farthest_peer_relative_gap=None if not gaps else dict(
                    n=len(gaps),median=float(median(gaps)),maximum=float(max(gaps))))


def _report(data):
    catalog = read(CATALOG)
    check(catalog["business_sql"]==108 and TOOL not in catalog["paths"] and RANK in catalog["paths"],
          "Previous service inventory changed")
    earlier = prior.verify()
    known = read(source.SOURCE)["inputs"]
    summaries,rows,disagreements = [],[],[]
    views = {}
    for start,parent,old,record in zip(WEEKS,earlier["parents"],earlier["windows"],data["windows"],strict=True):
        w = calendar(start)
        rank = parent["first"]
        history = old["tools"][prior.TOOL]["reference"]
        pins = source.pins(source.payload(w,rank,True))
        check(record["host"]=="gpu04" and record["pins"]==pins,"Input drift")
        obs = record["record"]
        result = _check(obs,w,rank,history)
        check(obs["duckdb"]==old["duckdb"] and result["rows"]==result["reference"]
              and result["eligible_ids"]>=21,"Reference or engine drift")
        views.update(pins["sources"])
        batch = result["rows"]
        rows.extend(batch)
        # This partition is applied to already computed results, never to the query.
        disagreements.extend(r for r,h in zip(batch,history,strict=True)
                             if h[9] is not None and h[10] is not None and h[9]*h[10]<0)
        selection = date.fromisoformat(start)-7*DAY
        summaries.append(dict(**w,selection_start=str(selection),selection_stop=start,
                           parent_snapshot=parent["snapshot"],parent_sha256=_digest(rank),
                           eligible_ids=result["eligible_ids"],second_ns=result["ns"],
                           source_rows=sum(known[d]["rows"] for d in obs["days"]),summary=_summary(batch),
                           examples=text(TOOL,dict(week_start=start),start_time(w),"alpha")))
    return dict(windows=summaries,totals=_summary(rows),prior_sign_disagreement=_summary(disagreements),
                views=views,scope=SCOPE,config=worker.CONFIG,columns=COLUMNS,sql_sha256=SQL_HASHES,
                distinct_source_rows=sum(known[k]["rows"] for k in views),previous_business_sql=108,
                sql_calls=len(summaries),median_ns=median(w["second_ns"] for w in summaries),
                timing="One detail query per saved rank. DuckDB execute through fetch, excluding transport, hashes "
                       "and independent verification. No isolated host or cold-cache control.",
                selection="Positive logged IDs with seven observed desktop or mobile web days during the calendar "
                          "week before ranking. Match absolute volume differences, then smaller ID. Exclude only "
                          "the target itself. Observed targets lacking selection evidence have no peers.",
                outcome="Seven days preceding the target peak and days +8 through +14. Require a complete period for "
                        "each total. Compare relative growth only for two complete series with positive denominators.",
                interpretation="Nearest volumes can still be far apart. No topic, user identity or causal matching. "
                               "Counts are ranking positions, with possible overlap of pages and time periods. "
                               "The sign-disagreement subset is descriptive only.",
                latest_by_arrival=read(prior.OUT/"report.json")["latest_by_arrival"],
                requests_generated=False,cache_measured=False)


def start_time(w):
    return w["detail_asof"]+"T00:00:00Z"


def _load():
    return dict(windows=[read(OUT/(s+".json")) for s in WEEKS])


def verify():
    manifest = read(OUT/"manifest.json")
    check(manifest["inputs"]==_inputs() and set(manifest["files"])==set(OUTPUTS),
          "Changed inputs or evidence files")
    for name,pin in manifest["files"].items():
        check(digest(OUT/name)==pin,"Changed result")
    data = _load()
    check(_report(data)==read(OUT/"report.json"),"Different summary")
    return data


def release():
    if (OUT/"manifest.json").exists():
        return verify()
    pins = _inputs()
    data = _load()
    report = _report(data)
    check(pins==_inputs(),"Inputs changed during verification")
    write(OUT/"report.json",report)
    write(OUT/"manifest.json",dict(inputs=pins,files={name:digest(OUT/name) for name in OUTPUTS}))
    return verify()


def execute(tool,params,at,tenant,scope=SCOPE):
    w = bindings(tool,params,at,tenant,scope)
    parent = prior.execute(RANK,params,at,tenant,scope)
    if tool==RANK:
        return parent
    if not parent["first"]:
        return dict(parent,status="empty_parent_skipped",detail_asof=w["detail_asof"])
    i = WEEKS.index(w["start"])
    proof = verify()["windows"][i]
    check(proof["pins"]["parent_sha256"]==_digest(parent["first"]),"Unexpected parent")
    observed, = remote(source.WORKER,source.payload(w,parent["first"],False))
    history = read(prior.OUT/"measurements.json")["windows"][i]["tools"][prior.TOOL]["reference"]
    result = _check(observed,w,parent["first"],history)
    check(result["rows"]==proof["record"]["tools"][TOOL]["reference"] and
          observed["duckdb"]==proof["record"]["duckdb"],"Unverified result")
    return dict(parent,second=result["rows"],second_ns=result["ns"],sql_calls=parent["sql_calls"]+1,
                detail_asof=w["detail_asof"],detail_days=observed["days"])


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture",action="store_true")
    args = parser.parse_args()
    if args.capture:
        source.capture()
        release()
    else:
        verify()
    print(read(OUT/"report.json")["totals"])
