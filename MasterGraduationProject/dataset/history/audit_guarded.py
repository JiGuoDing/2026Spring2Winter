"""Rebuild a signed-input summary, keeping the fixed review set and additional disputes separate."""
from run_evidence import LAST_MONITORED_BATCH,QUEUE_WAIT_SECONDS
from audit_exposure import audit,get,sha,R,csv,io,math,Fraction,Counter,now,js
from run_held import retry,time,sys
def check(n):
    base=audit(n)
    def read(kind):
        obj=get(f'{kind}{n}')['report']
        assert sha(R.parent/f'node_{kind}.py')==obj['inputs']['script']
        assert obj['inputs']['n']==n and not obj['draw_allowed'] and not obj['sample_drawn']
        return obj
    g,post,v,late=map(read,['bridgegap','checkgap','childguard','childcheck'])
    assert g['inputs']['combined']==base['combined_sha256']
    assert g['inputs']['reviewed']==get(f'integrate{n}')['report']['reviewed_sha256']
    assert g['inputs']['fixed']==get('integrate228')['report']['reviewed_sha256']
    assert g['before_opening_only'] and v['pre_cutoff'] and not post['used_for_selection'] and not late['used_for_selection']
    assert post['inputs']['verdicts']==v['inputs']['decisions']==g['decisions_sha256']
    assert post['inputs']['final']==v['inputs']['reviewed']==g['reviewed_sha256']
    assert v['inputs']['combined']==g['combined_sha256'] and late['inputs']['final']==v['combined_sha256']
    assert late['inputs']['blocked']==v['blocked_sha256'] and late['inputs']['comparison']==post['sha256']
    assert sum(g['changes'].values())==base['disputes']['unresolved']==post['tested']+post['withheld']
    assert sum(g['fixed'].values())==sum(v['fixed'].values())==2348
    assert sum(v['disputes'].values())==sum(g['disputes'].values())==4994
    assert v['disputes']['unresolved']+v['other_unresolved']==v['audit_queue']
    assert v['rows']==g['rows']-v['removed']==base['rows']+g['added']-v['removed']
    assert sum(v['removed_body'].values())==v['removed']==sum(v['removed_quality'].values())
    assert v['traffic']==[a+b-c for a,b,c in zip(base['traffic'],g['added_visits'],v['loss'])]
    assert Counter(v['quality'])==Counter(base['quality'])+Counter(g['added_quality'])-Counter(v['removed_quality'])
    assert sum(v['bodies'].values())==sum(v['quality'].values())==sum(v['age'].values())==v['rows']
    for state in ['not_covered','text_checked']:
        assert v['bodies'][state]==base['bodies'][state]+g['changes'].get(state,0)-v['removed_body'].get(state,0)
    assert sum(r[2] for r in late['groups'] if r[0])==v['removed']
    assert sum(r[2] for r in late['groups'] if r[1])==g['added']
    assert not late['flagged'] and not post['conflicts'], 'audit before publishing'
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
    path=R/f'childguard{n}_preview.csv'
    encoded=buf.getvalue().encode('utf-8-sig')
    if not path.exists():
        with path.open('xb') as f:f.write(encoded)
    assert path.read_bytes()==encoded
    status={k:v[k] for k in ['fixed','disputes','other_unresolved','audit_queue','rows','bodies','traffic','quality','combined_sha256',
        'groups','quota_sum','heat_unassigned_preview','expected_checked_if_uniform','draw_allowed','sample_drawn','full_history']}
    status.update(utc=now(),continuous=n,additional=base['additional'],manifest=get(f'childguard{n}')['manifest'],
       check=get(f'childcheck{n}')['manifest'],preview_csv=path.name,preview_sha256=sha(path),
       conflicts=post['conflicts'],version_paths_unexplained=late['flagged'])
    print('PASS childguard',n,status['rows'],status['fixed'],status['audit_queue'],flush=True)
    return status

def follow(n):
    for _ in range(QUEUE_WAIT_SECONDS//45 if n>1908 else 1440):
        if n==252 and (R/'exposure252.json').is_file():break
        if n>252 and (R/f'xml{n}_months18_storage.json').is_file():
            from follow_identity import publish
            publish(n)
            if not (R/f'exposure{n}.json').is_file():retry('exposure',f'exposure{n}',n)
            break
        time.sleep(45)
    else:raise TimeoutError(n)
    for k in ('bridgegap','checkgap','childguard','childcheck'):
        if not (R/f'{k}{n}.json').is_file():retry(k,f'{k}{n}',n)
    js(R/'guarded_status.json',check(n))

if __name__=='__main__':
    if '--follow' in sys.argv:
        for n in (252,276,300):follow(n)
    else:
        for n in range(228,LAST_MONITORED_BATCH+1,24):
            if (R/f'childcheck{n}.json').is_file():latest=check(n)
        js(R/'guarded_status.json',latest)
