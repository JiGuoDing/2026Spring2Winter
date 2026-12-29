"""Independent arithmetic and provenance checks on the full-index population. Export cell totals only."""
from audit_108 import R,get,sha
import math,csv,io
from fractions import Fraction
def validate(n):
    def load(kind):
        x=get(kind+str(n))['report']
        source=kind+'132' if kind in ('paircheck','adjust') and n==132 else kind
        assert x['inputs']['script']==sha(R.parent/f'node_{source}.py') and x['inputs']['n']==n
        assert not x['sample_drawn']
        return x
    base,clock,pair,diff,v=map(load,['refresh','timeline','paircheck','superseded','adjust'])
    assert v['inputs']['updated']==base['sha256'] and all(t['inputs']['updated']==base['sha256'] for t in [clock,pair,diff])
    assert v['inputs']['changed']==diff['sha256'] and v['inputs']['timeline']==clock['moved_sha256']
    assert v['inputs']['pair']==pair['sha256'] and sum(pair['decisions'].values())==pair['same_name']
    assert pair['priority_rows']==sum(pair['priority'].values())+pair.get('priority_other_routes',0)
    tied=len(v['inputs'].get('ties',{}))
    assert tied==len(v.get('resolved',[]))
    assert sum(pair['verified'].values())+tied==v['added']
    assert v['days']==60 and sum(v['disputes'].values())==4994 and not v['draw_allowed']
    assert v['rows']==sum(v['age'].values())==sum(v['quality'].values())==sum(v['bodies'].values())
    assert 'unknown' not in v['age'] and v['rows']==base['rows']+v['added']-v['removed']
    assert v['removed']==sum(row[1] for row in v['excluded'])
    assert v['traffic'][0]==base['traffic'][0]-sum(row[2] for row in v['excluded'])+v['added_visits'][0]
    assert v['bodies']['text_checked']==base['bodies']['text_checked']-sum(row[3] for row in v['excluded'])+pair['verified'].get('text_checked',0)+tied
    assert sum(diff['differences'].values())+diff['same_version_size_role']==base['rows']
    assert diff['main']==get('snapshot_storage')['main']==get('snapshot_index')['main']
    raw=get('jan_stubs_storage')['files']
    assert len(raw)==len(v['inputs']['files'])==27
    for key,part in get('snapshot_index')['parts'].items():
        a=v['inputs']['files'][key]
        assert a['sha256']==part['sha256'] and a['source']==raw[part['original']]['sha256']==part['source']
    cells=v['preview']
    assert v['groups']==len(set(tuple(row[:3]) for row in cells))==len(cells)
    assert sum(z[3] for z in cells)==v['rows'] and sum(z[4] for z in cells)==v['bodies']['text_checked']
    assert sum(z[6] for z in cells)==v['traffic'][0] and sum(z[5] for z in cells)==v['quality']['sensitive']
    assert sum(z[3] for z in cells if z[2]==-1)==v['rows']-v['quality']['robust']-v['quality']['sensitive']
    target=get('sampling_design')['target']
    frac=[Fraction(row[3]*(target-len(cells)),v['rows']) for row in cells]
    seats=[1+int(x) for x in frac]
    for i in sorted(range(len(cells)),key=lambda i:frac[i]%1,reverse=True)[:target-sum(seats)]:seats[i]+=1
    assert seats==[z[-1] for z in cells] and sum(seats)==target==1000000
    assert math.isclose(float(sum(Fraction(z[-1]*z[4],z[3]) for z in cells)),v['expected_checked_if_uniform'])
    data=io.StringIO(newline='')
    writer=csv.writer(data,lineterminator='\n')
    writer.writerow(v['columns'])
    writer.writerows(cells)
    encoded=data.getvalue().encode('utf-8-sig')
    path=R/f'adjust{n}_preview.csv'
    if not path.exists():
        with path.open('xb') as f:f.write(encoded)
    assert path.read_bytes()==encoded
    print('PASS',n,v['rows'],v['groups'],v['quota_sum'],v['bodies'],flush=True)
    return v
if __name__=='__main__':
    for n in range(132,229,24):
        if (R/f'adjust{n}.json').is_file():validate(n)
