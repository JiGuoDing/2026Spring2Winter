"""Recompute clock boundaries with the audited SQL. Synthetic checks use isolated in-memory views."""
from contextlib import closing
from copy import copy
from datetime import date, datetime, timedelta
from hashlib import sha256
import argparse
import re

from continuation.finance import Backend
from filing_equiv30 import (D,START,END,FilingKeys,PARENTS,ROLLING,PROGRAMS,digest,need,fp,utc)
from filing_equiv30_audit import write
from unified.sec import _json_cell,_columns,duckdb

TOP = "filings/working_capital"
LATEST = "filings/latest_report"
T0,T1 = "2025-02-27T00:00:00Z","2025-02-27T23:59:59Z"


def args(tool, prior=None):
    if tool==ROLLING:
        return {"days":7}
    if tool in (TOP,"filings/ranked_evidence"):
        return dict(k=10,report_day="2023-12-31")
    if tool not in PARENTS:
        return {}
    rows = prior["rows"]
    if tool=="filings/coverage_exceptions":
        return dict(periods=[row[0] for row in rows if row[2] or min(row[3:])<row[1]])
    if tool=="filings/questions_to_review":
        return dict(reports=[row[:2] for row in rows if row[2] or not row[3]])
    if tool=="filings/notice_items":
        return dict(batches=[row[:2] for row in rows])
    if tool=="filings/share_alignment":
        return dict(pairs=[[c,u,v,str((n>0)-(n<0))] for c,u,v,n,_ in rows])
    params = dict(reports=[row[:2] for row in rows])
    if tool=="filings/capital_retention":
        params.update(args(TOP),next_day="2024-12-31")
    return params


def call(index,db,tool,at,params,group="all",tenant="alpha",query=None):
    r = dict(scope="filings",mode="filings",at=at,object=group,tenant=tenant)
    bound = dict(params,clock=at,tenant=tenant)
    p = index.prepare(r,tool,bound)
    sql = query or (index.sql if group=="all" else index.scoped)[tool]
    actual = dict(bound,clock=utc(at))
    if group!="all":
        actual["members"] = index.rosters[group]
    if tool in (TOP,"filings/ranked_evidence"):
        actual["report_day"] = date.fromisoformat(actual["report_day"])
    cur = db.execute(sql,actual)
    rows = [[_json_cell(v) for v in row] for row in cur.fetchall()]
    columns,types = _columns(cur.description),[str(x[1]) for x in cur.description]
    return dict(pre=p,rows=rows,digest=fp([columns,types,rows]).hex())


def compare(index,db,tool,at,after,params,group="all",tenant="alpha",query=None):
    a,b = (call(index,db,tool,t,params,group,tenant,query) for t in (at,after))
    keys = {k:a["pre"].keys[k]==b["pre"].keys[k] for k in a["pre"].keys} if a["pre"] and b["pre"] else {}
    return dict(tool=tool,at=[at,after],group=group,tenant=tenant,rows=[len(a["rows"]),len(b["rows"])],
                equal_output=a["digest"]==b["digest"],equal_keys=keys,
                authorized=[bool(a["pre"]),bool(b["pre"])],outputs=[a["digest"],b["digest"]])


def synthetic(index,event):
    # A copy, never the signed input. The caller also feeds the same altered event
    # to its isolated SQL fixture. All real workload metrics use the original.
    other = copy(index)
    other.events = tuple(sorted(index.events+(event,)))
    other.times = tuple(e[0] for e in other.events)
    return other


def check():
    index = FilingKeys()
    same_day,edges,catalog = {},{},{}
    with closing(Backend()) as engine:
        db = engine.db
        stats = dict(
            reports=db.execute("SELECT count(*),count(distinct cik),sum((ready=date_trunc('day',received)+interval '1 day')::int) FROM filing").fetchone(),
            corrections=db.execute("SELECT count(*),sum((ready=date_trunc('day',accepted)+interval '1 day')::int) FROM amendment").fetchone(),
            questions=db.execute("SELECT count(*),count(distinct accession),cast(max(ready) AS VARCHAR) FROM question_ref JOIN filing USING(accession)").fetchone(),
            facts=db.execute("SELECT count(*) FROM fact").fetchone()[0],
            month_events={name:sum(START<=t<END and kind==name for t,kind,*rest in index.events)
                          for name in ("annual","amendment")},portfolios=len(index.rosters))
        need(stats["reports"][0]==stats["reports"][2] and stats["corrections"][0]==stats["corrections"][1],
             "release calendar")
        for tool,sql in sorted(index.sql.items()):
            accepted = [r"f\.ready<=\$clock::TIMESTAMP",r"a\.ready<=\$clock::TIMESTAMP",
                        r"p\.valid_from<=\$clock::TIMESTAMP",r"p\.valid_until>\$clock::TIMESTAMP"]
            if tool==ROLLING:
                accepted.append(r"ready>\$clock::TIMESTAMP-\(\$days::INTEGER\*INTERVAL '1 day'\)")
            rest = sql
            for pattern in accepted:
                rest = re.sub(pattern,"",rest)
            need("$clock" not in rest,"new clock operation "+tool)
            catalog[tool] = dict(sha256=index.hashes[tool],arguments=sorted(index.parameters[tool]),
                parent=PARENTS.get(tool),clock_references=sql.count("$clock"),
                checks_correction="a.ready<=$clock" in sql,rolling_expiry=tool==ROLLING,
                uses_facts="JOIN fact " in sql,uses_questions="question_ref" in sql)
            # Bind each child separately to its own contemporaneous parent call, never yesterday's answer.
            pair = []
            for at in (T0,T1):
                parent = PARENTS.get(tool)
                prior = call(index,db,parent,at,args(parent)) if parent else None
                record = call(index,db,tool,at,args(tool,prior))
                need(record["pre"] and record["rows"],"missing witness "+tool)
                pair.append(record)
            a,b = pair
            need(a["digest"]==b["digest"] and a["pre"].keys["verified"]==b["pre"].keys["verified"]
                 and a["pre"].keys["literal"]!=b["pre"].keys["literal"],"same-day conflict "+tool)
            same_day[tool] = dict(rows=len(a["rows"]),sha256=a["digest"])
        edges["report_becomes_visible"] = compare(index,db,LATEST,"2025-02-07T23:59:59Z",
                                                  "2025-02-08T00:00:00Z",{},"company_unp")
        edges["rolling_exit_without_release"] = compare(index,db,ROLLING,"2025-02-01T23:59:59Z",
                                                        "2025-02-02T00:00:00Z",{"days":1},"company_tmus")
        edges["no_change_across_midnight"] = compare(index,db,LATEST,"2025-02-01T23:59:59Z",
                                                     "2025-02-02T00:00:00Z",{},"company_tmus")
        edges["authorization_ends"] = compare(index,db,LATEST,"2025-02-21T23:59:59Z",
                                               "2025-02-22T00:00:00Z",{},"company_tmus","beta")
        edges["authorized_empty"] = compare(index,db,ROLLING,"2025-02-02T00:00:00Z",
                                             "2025-02-02T23:59:59Z",{"days":1},"company_tmus")
        # Real release dates in February are midnight-only. Stress a midday notice
        # and amendment in SQL CTEs without writing to any table.
        new_acc = "synthetic"
        stock = "0001283699"
        shift = "2025-02-02T12:00:00Z"
        shifted = synthetic(index,(utc(shift),"annual",new_acc,stock,"2024-12-30"))
        q = index.scoped[ROLLING].replace("FROM filing f",
            "FROM (SELECT accession,cik,symbol,period,ready FROM filing UNION ALL "
            "SELECT 'synthetic','0001283699','TMUS',DATE '2024-12-30',TIMESTAMP '2025-02-02 12:00:00') f")
        edges["fixture_intraday_expiry"] = compare(shifted,db,ROLLING,"2025-02-03T11:59:59Z",
                                                  "2025-02-03T12:00:00Z",{"days":1},"company_tmus",query=q)
        corrected = synthetic(index,(utc(shift),"amendment","0001283699-25-000012","synthetic",""))
        q = index.scoped[LATEST].replace("FROM amendment a",
            "FROM (SELECT original,ready FROM amendment UNION ALL "
            "SELECT '0001283699-25-000012',TIMESTAMP '2025-02-02 12:00:00') a")
        edges["fixture_intraday_correction"] = compare(corrected,db,LATEST,"2025-02-02T11:59:59Z",
                                                       shift,{},"company_tmus",query=q)
    for label,row in edges.items():
        if label=="authorization_ends":
            need(row["authorized"]==[True,False] and row["rows"]==[1,0],label)
            continue
        accepted = label in ("no_change_across_midnight","authorized_empty")
        need(row["equal_output"]==accepted==row["equal_keys"]["event"],label)
        need(row["equal_keys"]["verified"]==(label=="authorized_empty"),label)
    need(edges["fixture_intraday_expiry"]["equal_keys"]["same_snapshot"],"unsafe fixture")
    return dict(source=stats,programs=PROGRAMS,script=digest(__file__),keys=digest(D/"filing_equiv30.py"),
                duckdb=duckdb.__version__,single_thread=True,sql=catalog,same_day=same_day,
                same_day_times=[T0,T1],edges=edges,notes=[
                    "Source report fields: total, distinct issuers, ready at first UTC midnight following received.",
                    "Correction fields: total, ready at first UTC midnight following accepted.",
                    "Question fields: total, reports linked, most recent linked release; static links, no question arrival time.",
                    "All programs run for a single all-issuer boundary pair. Separate scoped edge calls use the original queries except explicitly marked fixture substitutions in isolated read-only SELECT statements.",
                    "Fixture checks are SQL contract counterexamples. They do not augment the workload or its denominators."])


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save",action="store_true")
    result = check()
    print(result["source"],len(result["same_day"]))
    for k,v in result["edges"].items():
        print(k,v["rows"],v["equal_output"],v["equal_keys"])
    write(result,"filing_equiv30_boundaries.json",parser.parse_args().save)
