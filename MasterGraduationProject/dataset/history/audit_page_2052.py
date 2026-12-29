"""Reconcile the two status changes in the fixed list at package 2052, read only."""
import json
from pathlib import Path

from dispute_trace import FETCH, R, query, report, routes, sha

TARGET = R/"page_review_2052.json"


def build():
    pins = {}
    for tag,n in (("old_review",2028),("new_review",2052)):
        stamp = report(f"exclusion{n}")
        assert stamp["fixed"]==report(f"review_status{n}")["fixed_2348"]
        pins[tag] = [f"exclusion{n}/reviewed_safe",stamp["reviewed_safe_sha256"]]
    life = report("lifecross2052")
    delta = report("guarddelta2052")
    assert life["inputs"]["archive"]==delta["inputs"]["current"]==report("xml2052_months18")["opening_sha256"]
    pins.update(held=["heldIdentity72/held",life["inputs"]["held72"]],
                lost=["guarddelta2052/removed",delta["sha256"]],
                history=["population/xml2052_months18",life["inputs"]["archive"]],
                flags=["lifecross2052/flags",life["tables"]["flags"]],
                pending=["exclusion2052/todo_safe",report("review_status2052")["todo_sha256"]])
    statement = FETCH.split("c.execute('''create temp table frozen")[0]+"""
c.execute('''create temp table changes as
 select a.page_id,a.finding previous_status,b.finding new_status,h.dec_rev,h.jan_rev,
        h.prior_code,l.reason,f.history_edits,t.page_id is not null as pending
 from old_review a join new_review b using(page_id)
 left join held h using(page_id) left join lost l using(page_id)
 left join flags f using(page_id) left join pending t using(page_id)
 where a.in_fixed and b.in_fixed and a.finding<>b.finding''')
def records(sql):
    result=c.execute(sql)
    return [dict(zip([k[0] for k in result.description],r)) for r in result.fetchall()]
a=records("select * from changes order by page_id")
b=records('''select page_id,rev,ts,quality,kind,ties from history
 where page_id in (select page_id from changes) or rev in (select jan_rev from changes)
 order by page_id,ts,rev''')
print(json.dumps([a,b],default=str))
"""
    changes,opening = query("gpu04",statement,pins)
    assert len(changes)==2 and len(opening)==3
    previous = next(x for x in changes if x["new_status"]=="unresolved")
    other = next(x for x in changes if x["new_status"]=="text_checked")
    assert previous["pending"] and previous["jan_rev"]==previous["dec_rev"]
    assert not other["pending"] and all(x["previous_status"]=="not_covered" for x in changes)
    local = {r["page_id"]:r for r in opening}
    assert local[other["page_id"]]["rev"]==other["jan_rev"]
    assert local[previous["page_id"]]["rev"]!=previous["jan_rev"]
    match, = [r for r in opening if r["rev"]==previous["jan_rev"]]
    assert match["page_id"]!=previous["page_id"]
    routing = routes(2052,[(k,) for k in local])
    for row in opening:
        status,route = routing[row["page_id"]]
        assert status=="ordinary" and row["ts"]<"2025-02-01"
        row.update(host=route["host"],shard=Path(route["directory"]).name,
                   archive_sha256=route["source_sha256"])
    return dict(inputs=pins,script_sha256=sha(Path(__file__)),catalog_sha256=sha(R/"catalog_xml2052_months18.json"),
                changes=changes,opening=opening,eligibility_changed=False,
                note="The later archive groups the January revision under another ID. No title or identity transfer inferred.")


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Evidence checks require assertions")
    result = build()
    if TARGET.exists():
        assert json.loads(TARGET.read_bytes())==result
    else:
        with TARGET.open("x",encoding="utf8",newline="\n") as f:
            json.dump(result,f,ensure_ascii=False,indent=2)
            f.write("\n")
    print(result["changes"])
