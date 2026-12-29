"""Recompute totals, quotas, scope and evidence links. Output aggregate checks only."""
from run_evidence import LAST_MONITORED_BATCH
from audit_adjusted import validate,get,sha,R,Fraction,csv,io,math
from base import js,now
def check(n):
    assert n in range(180,LAST_MONITORED_BATCH+1,24)
    b=validate(n)
    def report(k,num):
        f=get(k+str(num))['report']
        assert not f['sample_drawn'] and not f['draw_allowed']
        source='reframe252' if k=='reframe' and num>=252 else k
        from run_evidence import evidence_source,hashlib
        assert hashlib.sha256(evidence_source(R.parent/('node_'+source+'.py'),num)).hexdigest()==f['inputs']['script']
        return f
    fixed=report('incident',156)
    stage=report('closeout',156)
    result=report('reframe',n)
    hold=report('compareframe',n)
    assert fixed['rows']==stage['fixed']==sum(stage['scope'].values())==sum(result['detail'].values())==2994
    assert stage['inputs']['incident']==fixed['sha256'] and result['inputs']['closeout']==stage['sha256']
    assert result['inputs']['combined']==b['combined_sha256'] and result['inputs']['reviewed']==b['reviewed_sha256']
    assert hold['inputs']['final']==result['reviewed_sha256'] and hold['inputs']['detail']==result['detail_sha256']
    assert sum(z[2] for z in hold['roles'])==2994 and not hold['used_for_selection']
    assert result['inputs']['priority']==get('priority_evidence')==stage['inputs']['priority']
    for i,spec in enumerate(get('ranges_229_252')[:2],229):
        p,=[v for v in result['inputs']['priority'].values() if v['job']==spec['job']]
        assert p['source']==spec['sha256'] and spec['job']=='p'+str(i)
        assert p['sha256']==sha(R.parent/'private'/'expansion'/f'p{i}.tsv.gz')
    expected=b['disputes'].copy()
    for prev,cur,num in result['held_extra']:
        expected[prev]-=num
        expected[cur]+=num
    assert result['disputes']==expected and sum(expected.values())==4994
    assert b['rows']==result['baseline'] and result['rows']==b['rows']-result['removed']+result['added']
    assert result['rows']==sum(result['bodies'].values())==sum(result['quality'].values())==sum(result['age'].values())
    assert result['removed']==sum(result['checks'].values())-result['checks']['text_checked']
    assert result['bodies']['text_checked']==b['bodies']['text_checked']+result['checks']['text_checked']+result['added']
    assert result['traffic']==[x-y+z for x,y,z in zip(b['traffic'],result['loss'],result['added_visits'])]
    assert result['days']==60 and result['full_history'] is False
    cells=result['preview']
    assert result['groups']==len(cells)==len(set(tuple(z[:3]) for z in cells))
    assert sum(z[3] for z in cells)==result['rows'] and sum(z[4] for z in cells)==result['bodies']['text_checked']
    assert sum(z[5] for z in cells)==result['quality']['sensitive'] and sum(z[6] for z in cells)==result['traffic'][0]
    assert sum(z[3] for z in cells if z[2]==-1)==sum(result['quality'][k] for k in ('partial','title_conflict','anchor_uncertain'))
    assert sum(z[-1] for z in cells if z[2]==-1)==result['heat_unassigned_preview']
    target=get('sampling_design')['target']
    raw=[Fraction((target-len(cells))*x[3],result['rows']) for x in cells]
    quota=[int(a)+1 for a in raw]
    for i in sorted(range(len(cells)),key=lambda i:raw[i]%1,reverse=True)[:target-sum(quota)]:quota[i]+=1
    assert [z[-1] for z in cells]==quota and sum(quota)==target==1000000
    assert math.isclose(float(sum(Fraction(z[-1]*z[4],z[3]) for z in cells)),result['expected_checked_if_uniform'])
    buf=io.StringIO(newline='')
    out=csv.writer(buf,lineterminator='\n')
    out.writerow(result['columns'])
    out.writerows(cells)
    path=R/f'reframe{n}_preview.csv'
    if not path.exists():
        with path.open('xb') as f:f.write(buf.getvalue().encode('utf-8-sig'))
    assert path.read_bytes()==buf.getvalue().encode('utf-8-sig')
    print('PASS reframe',n,result['rows'],result['bodies'],expected,'role conflicts',hold['contradictions'])
    return {k:result[k] for k in ['rows','bodies','disputes','detail','groups','quota_sum','heat_unassigned_preview',
        'expected_checked_if_uniform','combined_sha256','sample_drawn','draw_allowed']}
if __name__=='__main__':
    for n in (180,204,228,252):
        if (R/f'compareframe{n}.json').exists():check(n)
