"""Independent acceptance of the full matrix, repeat samples and the legacy input lock."""
from .pairs import *
from ..run import files
from decimal import Decimal
import hashlib
def aggregate(rows):
    count=lambda k:sum(int(r.get(k) or 0) for r in rows)
    gate=sum(r['case']=='gate' for r in rows)
    assert gate==63 and len(rows)==351
    assert count('n')==len(rows)*15000
    assert count('audit_miss')==count('sql')==count('audit_sql')
    assert count('audit_rag')==count('rag')
    assert count('audit_write')+count('audit_refresh')+count('audit_reject')+count('audit_invalidated')==count('sql')
    assert count('audit_bypass')==0
    return dict(gates=gate,scheduler=len(rows)-gate,requests=count('n'),sql=count('sql'),rag=count('rag'),
          **{k:count('audit_'+k) for k in ['hit','miss','write','refresh','reject','invalidated','drop','snapshot','capacity']})
def audit():
    assert files()==PROTOCOL['inputs']
    assert check_history()==read(OUT/'historical.json')
    assert len(readcsv(OUT/'historical.csv'))==279
    assert len(read(D/'fixtures.json'))==4 and len(readcsv(D/'wording.csv'))==2400
    result={}
    for label,streams in [('original',TEST_STREAMS),('independent',NEW)]:
        rows=readcsv(OUT/(label+'.csv'))
        c=result[label]=aggregate(rows)
        metrics=readcsv(D/(label+'_metrics.csv'))
        pairs=readcsv(D/(label+'_pairs.csv'))
        assert len(metrics)==4*len(load(streams)) and len(pairs)==4*len(list(contrasts(load(streams))))
        selected=[r for r in metrics if r['sample']==label and not r['case'].startswith('old_')]
        assert len(selected)==117
        assert sum(int(r['tool_hits']) for r in selected)==c['hit']
        assert sum(int(r['sql']) for r in selected)==c['sql']
        c['cross_wording']=sum(int(r['cross_wording']) for r in selected)
        for r in pairs:
            assert int(r['bad_change'])==int(r['new_bad'])-int(r['removed_bad'])
            if r['sample']==label:
                for size in PROTOCOL['blocks']:
                    for k in ('saved_pct','delta_ms','safe100','risk100'):
                        assert float(r[f'{k}_{size}_lo'])<=float(r[f'{k}_{size}_hi'])
    assert len(readcsv(OUT/'repeat.csv'))==16
    for folder,jobs in [('runs',JOBS),('repeat',PROTOCOL['repeats'])]:
        assert {p.stem for p in (OUT/folder).glob('*.pass')}=={stem(j) for j in jobs}
        for j in jobs:
            p=OUT/folder/stem(j)
            assert read(p.with_suffix('.json'))['job']==list(j)
            if folder=='repeat':
                ref=OUT/'runs'/p.name
                old.identical(p,ref)
                assert gzip.open(str(p)+'.events.gz').read()==gzip.open(str(ref)+'.events.gz').read()
                if j[2]!='gate':assert np.array_equal(np.load(str(p)+'.space.npz')['space'],np.load(str(ref)+'.space.npz')['space'])
    assert not list(OUT.rglob('*.failure'))
    return dict(status='PASS',time=fc.now(),matrix=result,repeat=16,grid=30,smoke=8,historical=279,
       safety='checked on every SQL hit using raw SQL, permission, snapshot, live generation, write completion, tool billing and offline result values',
       sources=stamps((ROOT/'sim/rekey').rglob('*')))
if __name__=='__main__':
    if 'verify' in sys.argv:
        assert fc.manifest(OUT)==(OUT/'SHA256SUMS').read_text(encoding='utf8')
        assert audit()['matrix']==read(OUT/'acceptance.json')['matrix']
    else:
        report=audit()
        print(report['matrix'],flush=True)
        dump(OUT/'acceptance.json',report)
        fc.seal(OUT)
    print(digest(OUT/'SHA256SUMS'),flush=True)
