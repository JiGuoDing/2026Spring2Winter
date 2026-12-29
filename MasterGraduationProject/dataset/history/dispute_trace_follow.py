"""Compare future signed checkpoints with the frozen disputed IDs at 732.

This read-only follow-up fetches just the small summary tables. No snapshot,
event scan, or SQLite lookup is repeated, including when a page is covered.
"""
from collections import Counter
from dispute_trace import R,D,Path,sha,report,read,collect,cases,routes,fingerprint,json,sys

def run(n):
    start=report('dispute_trace732')
    assert start['script_sha256']==sha(D/'dispute_trace.py')
    assert start['receipt_sha256']==sha(R/'review_status732.json')
    pins,rows,entered=collect(n)
    assert fingerprint([r[0] for r in rows])==start['cohort_sha256']
    route=routes(n,rows)
    early,small,isolated=cases(rows)
    assert isolated==early|small
    transitions=Counter()
    changed=[]
    for r in rows:
        pid,old,_,status,_,new=r[:6]
        new=new if status=='unresolved' else 'outside_review'
        group='only_creation' if pid in isolated else 'remaining'
        transitions[group,old,route[pid][0],status,new]+=1
        if new!=old:
            changed.append([pid,group,old,status,new])
    retained=sum(r[3]=='unresolved' for r in rows)
    assert retained+entered==report(f'review_status{n}')['fixed_2348']['unresolved']
    if n==732:
        assert retained==1809 and entered==0 and not changed
        assert sum(k for (g,q,rg,state,v),k in transitions.items() if g=='only_creation')==606
        assert sum(k for (g,q,rg,state,v),k in transitions.items() if q=='no_xml' and rg=='ordinary')==931
    stamp=dict(frozen=732,checkpoint=n,retained=retained,entered=entered,left=1809-retained,
        columns=['group','opening_xml_732','coverage_now','current_status','current_xml_if_unresolved','count'],
        summary=[[*k,v] for k,v in sorted(transitions.items())],changed=changed,
        changed_columns=['page_id','group','opening_xml_732','current_status','current_xml_if_unresolved'],
        cohort_sha256=start['cohort_sha256'],source_tables=pins,input_rows_sha256=fingerprint(rows),
        baseline=sha(R/'dispute_trace732.json'),inventory=sha(R/'annual_archive_routes.csv'),
        catalog=sha(R/f'catalog_xml{n}_months18.json'),review=sha(R/f'review_status{n}.json'),
        script=sha(Path(__file__)),eligibility_changed=False,sample_drawn=False,post_used_for_selection=False)
    print(json.dumps(stamp['summary']))
    dest=R/f'dispute_trace_follow{n}.json'
    if dest.exists():assert read(dest)==stamp
    else:
        with dest.open('x',encoding='utf8',newline='\n') as f:json.dump(stamp,f,indent=2)
if __name__=='__main__':run(int(sys.argv[1]))

