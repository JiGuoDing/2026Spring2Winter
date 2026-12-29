"""Read back the independent evidence for flagged, already listed pages."""
from base import D,R,P,sha
from jan_ranges import read
from archive_frame29 import bundle
import sys,gzip,json
PINS={
 'inside_review29':'113d90313834f250eea230ca3808352c7765de880db834fbe360481eff11e107',
 'inside_extra29':'a5b6aa0557b4bed608f240b049fc5eb33555d70b99d77dee00d0ddd3a9df6bed',
 'inside_path29':'1cf7b0a010b70ea107d26ab23d59b40c494a5d892a75da7692b70c1abca92ba7',
 'missing_directive29':'819b7879a627cae959e63de2f6f3a9673b2bb9861d08905492ff00df2c5d842a',
 'conflict_body29_parents':'71a281dad7a521a20e30db9b56b35df40cd0b46a3672fcb2850ce73ae076dad4'}
HOME=P/'tail3108'
def run(write):
    assert __debug__
    files=[D/'opening_review_store29.py',D/'status_parallel29.py',D/'follow_union29.py']
    ids={}
    for n,h in PINS.items():
        report=R/(n+'.json');details=HOME/(n+'.jsonl.gz')
        assert sha(report)==h
        m=read(report)
        code=D/(('conflict_body29' if n=='conflict_body29_parents' else n)+'.py')
        assert not m['integrated'] and not m['draw_allowed'] and m['script']==sha(code)
        assert sha(details)==m['details_sha256']
        with gzip.open(details) as f:rows=list(map(json.loads,f))
        ids[n]={x['page_id'] for x in rows}
        assert len(rows)==len(ids[n])
        files.extend([report,details,code])
        if n!='inside_extra29':files.append(D/('test_'+code.name))
        if n=='conflict_body29_parents':
            ev=HOME/'conflict_body29_events.json.gz'
            assert sha(ev)==m['source'];files.append(ev)
    assert len(ids['inside_review29'])==265 and len(ids['inside_path29'])==67
    assert ids['inside_path29']==ids['inside_extra29']<ids['inside_review29']
    assert len(ids['missing_directive29'])==132 and len(ids['conflict_body29_parents'])==28
    prior=HOME/'supplement29/opening_late29_010.jsonl.gz'
    assert sha(prior)==read(R/'opening_late29_010.json')['ledger_sha256']
    with gzip.open(prior) as f:unresolved={x['previous']['page_id'] for x in map(json.loads,f) if x['role']=='unresolved'}
    assert len(unresolved)==236 and not unresolved&ids['inside_review29']
    assert len(ids['missing_directive29']|ids['conflict_body29_parents'])==160
    assert (ids['missing_directive29']|ids['conflict_body29_parents'])<unresolved
    print(bundle('opening_review29',{p.name:p for p in files},write,R/'opening_review29_storage.json'))
if __name__=='__main__':run(sys.argv[1:]==['--publish'])
