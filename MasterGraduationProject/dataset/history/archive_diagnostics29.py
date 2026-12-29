"""Sign the fixed offline evidence, apart from the still changing online queues."""
from archive_frame29 import bundle
from jan_ranges import sha,D,R,P,read
from jan_download29 import lock
import sys

def archive(publish):
    assert __debug__
    home=P/'tail3108'
    result=R/'opening_diagnostics29_storage.json'
    modules=['frame_birth29','opening_range29','opening_redirect29','queue_map29','queue_bridge29','bridge_index29',
             'queue_jan_targets29','queue_jan_targets29_index','queue_jan_evidence29','queue_jan_read29',
             'build_status29','archive_diagnostics29','stub_index']
    tests=['opening_range29','opening_redirect29','queue_bridge29','queue_jan_targets29','queue_jan_evidence29','build_status29']
    names=['frame_birth29','opening_range29','opening_redirect29','queue_map29','queue_bridge29',
           'bridge_index29','queue_jan_evidence29','queue_jan_targets29']
    items=[D/(k+'.py') for k in modules]+[D/('test_'+k+'.py') for k in tests]+[R/(k+'.json') for k in names]
    more=['birth_review29.jsonl.gz','queue_map29.jsonl.gz','queue_bridge29.jsonl.gz','queue_bridge29_sources.json.gz',
          'bridge_index29.json.gz','queue_jan29/targets.json.gz','queue_jan29/index.json.gz','queue_jan29/evidence.jsonl.gz']
    paths={p.name:p for p in items}
    assert len(paths)==len(items)
    paths.update({k:home/k for k in more})
    assert sha(R/'queue_jan_evidence29.json')=='ba74283806f5d73eef992864a672f9e9982749b9bab730976d0c0cfc001b3f04'
    assert sha(R/'opening_redirect29.json')=='58c187892e7fe78ae218fbb72b27f5692012902688b05c53d63baf3ba2c768a9'
    assert sha(R/'bridge_index29.json')=='4cf486a0f2e1ae9103553d4eb2676e5b1e2458b99c6ca7b42096067b7ea5d022'
    proof=read(R/'queue_jan_evidence29.json')
    assert sha(home/more[-1])==proof['details_sha256'] and sha(D/'queue_jan_evidence29.py')==proof['script']
    assert sha(home/more[4])==read(R/'bridge_index29.json')['sha256']
    tables={**{f'stub{int(n):02}':v for n,v in proof['stub_sources'].items()},**proof['event_sources']}
    assert len(tables)==78
    for n,entry in tables.items():
        k='queue_jan29/evidence/'+n+'.json'
        assert sha(home/k)==entry['sha256']
        paths[k]=home/k
    print(len(paths),bundle('opening_diagnostics29',paths,publish,result))
if __name__=='__main__':
    with lock('archive_diagnostic'):archive(sys.argv[1:]==['--publish'])
