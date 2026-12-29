"""Check whether the January extraction clocks agree, without inferring visibility from a batch label."""
from collections import Counter
from datetime import datetime
import csv,gzip,json
from base import D,P,R,sha
from tail_stage import save

def build():
    roster=R/'jan23/roster_verified.json'
    qr=R/'tail_recovery3108.json'
    ids=P/'tail3108/january_targets.csv.gz'
    assert sha(ids)==json.loads(qr.read_bytes())['files'][ids.relative_to(D).as_posix()]
    cutoff=json.loads(roster.read_bytes())['dump_footer'].removeprefix('-- Dump completed on ')
    datetime.fromisoformat(cutoff)
    with gzip.open(ids,'rt',encoding='utf8') as stream:
        rows=list(csv.DictReader(stream))
    assert len(rows)==len(set(r['page_id'] for r in rows))==30997
    out={}
    for reason in sorted({r['title_check'] for r in rows}):
        ts=[r['jan_ts'] for r in rows if r['title_check']==reason]
        out[reason]=dict(n=len(ts),first=min(ts),last=max(ts),after_footer=sum(x>cutoff for x in ts))
    return dict(page_dump_footer=cutoff,rows=len(rows),by_title_check=out,
        after_footer=sum(v['after_footer'] for v in out.values()),root_revisions=sum(r['jan_parent']=='0' for r in rows),
        note="Compare timestamp strings as exported. A page-table footer does not define a common instant for the XML, stub and page exports. No inferred earlier visibility or changed eligibility.",
        pins={p.relative_to(D).as_posix():sha(p) for p in (roster,ids,qr,D/'tail_clock.py')},integrated=False,draw_allowed=False)

if __name__=='__main__':
    out=build()
    save(R/'tail_clock3108.json',json.dumps(out,sort_keys=True,indent=2).encode())
    print(out['by_title_check'])
