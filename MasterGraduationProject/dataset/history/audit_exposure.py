"""Validate final exposure receipts separately from preliminary role decisions."""
from audit_identity import verify,get,sha,R,csv,io,math,Fraction,Counter,now,js
import sys,time

def audit(n):
    status=verify(n)
    prev=get(f'reframe{n}')['report']
    first=get(f'integrate{n}')['report']
    rec=get(f'exposure{n}')
    v=rec['report']
    inp=v['inputs']
    assert inp['n']==n and inp['script']==sha(R.parent/'node_exposure.py')
    assert not v['draw_allowed'] and not v['sample_drawn'] and not v['full_history']
    for tag,key in [('prelim','combined'),('extra','additions'),('decisions','decisions'),('final','reviewed')]:
        assert inp[tag]==first[key+'_sha256']
    for key in ('held','combined','reviewed','subset','audit','design'):
        assert inp[key]==first['inputs'][key]
    for key in ('bodies','age','disputes','changes','by_stage','ties','rows','added','days','baseline'):
        assert v[key]==first[key]
    assert v['initial_visits']==first['added_visits']
    assert v['traffic']==[x+y for x,y in zip(prev['traffic'],v['added_visits'])]
    tally=Counter(first['quality'])
    t=v['transitions']
    assert sum(line[2] for line in t)==v['added']
    for old,new,count,days,changed,before,after,lost in t:
        assert 0<=changed<=days<=count and 0<=after<=before and 0<=lost<=60*days
        tally[old]-=count
        tally[new]+=count
    assert tally==v['quality'] and sum(tally.values())==v['rows']
    assert sum(line[5] for line in t)==v['initial_visits'][0]
    assert sum(line[6] for line in t)==v['added_visits'][0]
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
    path=R/f'exposure{n}_preview.csv'
    encoded=buf.getvalue().encode('utf-8-sig')
    if not path.exists():
        with path.open('xb') as f:f.write(encoded)
    assert path.read_bytes()==encoded
    status.update({k:v[k] for k in ('quality','combined_sha256','heat_unassigned_preview',
        'expected_checked_if_uniform','traffic','groups','quota_sum')})
    status.update(utc=now(),manifest=rec['manifest'],identity_manifest=get(f'integrate{n}')['manifest'],
        initial_inversions=v['inverted'],days_changed=sum(x[3] for x in t),
        excluded_visits=v['initial_visits'][0]-v['added_visits'][0],
        preview_csv=path.name,preview_sha256=sha(path),full_history=False)
    print('PASS exposure',n,v['quality'],status['excluded_visits'],flush=True)
    return status

if __name__=='__main__':
    if '--follow' in sys.argv:
        from run_held import retry
        for _ in range(1440):
            if (R/'postaudit252.json').is_file():
                if not (R/'exposure252.json').is_file():retry('exposure','exposure252',252)
                break
            time.sleep(90)
        else:raise TimeoutError('identity review pending for 252')
    for n in [228,252]:
        if (R/f'exposure{n}.json').is_file():status=audit(n)
    js(R/'exposure_status.json',status)
