"""Reconcile visible content and later page events without adjudicating identity."""
from dispute_trace import D,R,query,sha,report,json,Path,Counter

SQL="""
import duckdb
c=duckdb.connect(config={'threads':1,'memory_limit':'512MB','temp_directory':''})
for table,(name,pin) in payload.items():
    f=Path(name+'.parquet')
    assert sha(f)==pin
    c.execute(f"create view {table} as from '{f}'")
assert c.execute("select count(*) from ledger where ts>='2025-02-01' or ts is null").fetchone()==(0,)
c.execute('''create temp table active as
select f.page_id,f.rev,f.quality,x.ts,x.parent,x.nbytes,x.digest,x.kind,x.ties,
       h.prior_code,h.jan_rev,h.last_space
from newflags f join held h using(page_id)
join xml x on x.page_id=f.page_id and x.rev=f.rev and x.quality=f.quality
where f.quality is not null''')
rows=c.execute('''select a.page_id,a.rev,a.quality,a.kind,a.ties,a.prior_code,
  a.jan_rev=a.rev as same_january_revision,a.last_space,
  countif(l.entity='revision' and a.rev=l.rev) as has_revision,
  countif(l.entity='revision' and a.rev=l.rev and a.ts=l.ts and a.parent=l.parent
          and a.nbytes=l.nbytes and a.digest=l.content_hash) as exact,
  countif(l.entity='revision' and l.ts>a.ts) as later_edits,
  countif(l.entity='page' and l.ts>a.ts) as later_events,
  countif(l.entity='page' and l.ts=a.ts) as tied_events
 from active a left join ledger l on a.page_id=l.page_id
 group by all order by 1''').fetchall()
assert c.execute("select count(*) from newflags where quality is not null").fetchone()[0]==len(rows)
print(json.dumps(rows))
"""

def audit(n):
    followed=report('dispute_trace_follow'+str(n))
    pins=followed['source_tables']
    payload={k:pins[k] for k in ('ledger','newflags','held')}
    payload['xml']=[f'population/xml{n}_months18',report(f'xml{n}_months18')['opening_sha256']]
    rows=query('gpu04',SQL,payload)
    assert len({r[0] for r in rows})==len(rows)
    changed={r[0] for r in followed['changed'] if r[3]=='unresolved' and r[4]!='no_xml'}
    avail=[r for r in rows if r[2]=='ok']
    exact=[r for r in avail if r[4]==1 and r[8]==r[9]==1]
    counts=dict(visible=len(avail),same_rev=sum(r[8]>0 for r in avail),exact_unique=len(exact),
        with_later_page_event=sum(r[11]>0 for r in exact),with_later_edit=sum(r[10]>0 for r in exact),
        with_same_second_page_event=sum(r[12]>0 for r in exact),same_january=sum(r[6] is True for r in exact))
    result=dict(checkpoint=n,tables=payload,script=sha(Path(__file__)),
        columns='page rev quality kind ties prior_reason same_january last_space rev_matches exact_matches later_edits later_page_events same_second_page_events'.split(),
        counts=counts,prior=Counter(r[5] for r in exact),quality=Counter(r[2] for r in rows),
        new_evidence=[x for x in rows if x[0] in changed],eligibility_changed=False,sample_drawn=False)
    assert len(result['new_evidence'])==len(changed)
    out=R/f'dispute_trace_matches{n}.json'
    if out.exists():assert result==report(out.stem)
    else:
        with out.open('x',encoding='utf8') as f:json.dump(result,f,indent=2)
    print(counts,result['prior'])
    for r in result['new_evidence']:print(r)

if __name__=='__main__':audit(756)
