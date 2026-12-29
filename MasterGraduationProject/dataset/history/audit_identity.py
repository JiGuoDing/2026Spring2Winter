"""Check identity transitions, archived tie sets, strata, coverage and live progress separately."""
from audit_reframe import check,get,R,sha,js,now,csv,math,io,Fraction
from collections import Counter
from pathlib import Path
def verify(n):
    base=check(n)
    prev=get(f'reframe{n}')['report']
    def receipt(kind):
        obj=get(f'{kind}{n}')['report']
        assert obj['inputs']['n']==n and not obj['sample_drawn'] and not obj['draw_allowed']
        assert sha(R.parent/f'node_{kind}.py')==obj['inputs']['script']
        return obj
    a,v,post=map(receipt,['adjudicate','integrate','postaudit'])
    assert a['inputs']['pin']==sha(R/f'ties{n}_sources.json')
    inputs=get(f'ties{n}_sources')
    assert inputs['raw_sha256']==a['inputs']['raw']
    assert [r[0] for r in inputs['sources']]==list(range(1,n+1))+([229,230] if n<229 else [])
    assert a['inputs']['reviewed']==prev['reviewed_sha256'] and v['inputs']['combined']==base['combined_sha256']
    assert a['sha256']==v['inputs']['audit']==post['inputs']['audit']
    assert post['inputs']['verdicts']==v['decisions_sha256'] and post['inputs']['final']==v['reviewed_sha256']
    assert not post['used_for_selection'] and not a['after_opening']
    assert sum(a['summary'].values())==base['disputes']['unresolved']==a['before']==sum(v['changes'].values())
    assert v['changes']['unresolved']==post['withheld'] and post['tested']+post['withheld']==a['before']
    assert sum(row[-1] for row in v['ties'] if row[0]=='tied_xml')==43
    counts=Counter()
    for group,status,amount in v['by_stage']:counts[status]+=amount
    assert counts==v['changes']
    assert all(v['disputes'][k]==base['disputes'][k]+counts[k] for k in ('text_checked','not_covered','outside'))
    assert v['disputes']['unresolved']==counts['unresolved'] and sum(v['disputes'].values())==4994
    assert v['added']==counts['not_covered']+counts['text_checked']
    assert base['rows']+v['added']==v['rows']==sum(v['age'].values())==sum(v['quality'].values())==sum(v['bodies'].values())
    assert v['bodies']['text_checked']==base['bodies']['text_checked']+counts['text_checked']
    assert v['traffic']==[x+y for x,y in zip(prev['traffic'],v['added_visits'])]
    cells=v['preview']
    assert v['groups']==len(set(tuple(row[:3]) for row in cells))==len(cells)
    assert sum(x[3] for x in cells)==v['rows'] and sum(x[4] for x in cells)==v['bodies']['text_checked']
    assert sum(x[5] for x in cells)==v['quality']['sensitive'] and sum(x[6] for x in cells)==v['traffic'][0]
    assert sum(x[-1] for x in cells if x[2]==-1)==v['heat_unassigned_preview']
    assert sum(x[3] for x in cells if x[2]==-1)==sum(v['quality'][k] for k in ('partial','anchor_uncertain','title_conflict'))
    target=get('sampling_design')['target']
    shares=[Fraction((target-len(cells))*x[3],v['rows']) for x in cells]
    seats=[int(x)+1 for x in shares]
    for i in sorted(range(len(cells)),key=lambda j:shares[j]%1,reverse=True)[:target-sum(seats)]:seats[i]+=1
    assert seats==[x[-1] for x in cells] and sum(seats)==target==1000000
    assert math.isclose(float(sum(Fraction(x[-1]*x[4],x[3]) for x in cells)),v['expected_checked_if_uniform'])
    buf=io.StringIO(newline='')
    w=csv.writer(buf,lineterminator='\n')
    w.writerow(v['columns'])
    w.writerows(cells)
    path=R/f'integrate{n}_preview.csv'
    encoded=buf.getvalue().encode('utf-8-sig')
    if not path.exists():
        with path.open('xb') as f:f.write(encoded)
    assert path.read_bytes()==encoded
    print('PASS',n,v['rows'],v['bodies'],v['disputes'],'holdout conflicts',post['conflicts'],flush=True)
    return dict(continuous=n,additional=inputs['extra'],manifest=get(f'integrate{n}')['manifest'],
        holdout_conflicts=post['conflicts'],**{k:v[k] for k in ('rows','bodies','disputes','by_stage','groups','quota_sum',
            'expected_checked_if_uniform','heat_unassigned_preview','combined_sha256','sample_drawn','draw_allowed')})
verified={}
def update(n):
    if n not in verified:verified[n]=verify(n)
    batch=get('ranges_229_252')
    passed=[]
    for m in batch:
        path=R.parent/'private'/'expansion'/(m['job']+'.proof')
        if not path.exists():continue
        import json
        proof=json.loads(path.read_bytes())
        assert all(proof[k]==v for k,v in m.items())
        assert proof['counts']==json.loads(path.with_suffix('.done').read_bytes())['summary']
        passed.append(m['job'])
    progress=get('ranges_229_252_progress')
    hist=get('latest_progress')
    health=get('health')
    item=dict(utc=now(),**verified[n],through=hist['through'],months=hist['months'],health_check=health['utc'],
        health_problems=health['problems'],ranges_229_252=dict(proofs=len(passed),catalog=(R/'xml252_months18_storage.json').is_file(),
        post230_proofs=len([p for p in passed if int(p[1:])>230]),errors=sorted(set(progress['failures'])-set(passed))))
    js(R/'identity_status.json',item)
if __name__=='__main__':
    for n in (204,228,252):
        if (R/f'postaudit{n}.json').is_file():verify(n)
