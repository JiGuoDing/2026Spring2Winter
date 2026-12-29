"""Sign the timestamp, cohort, and tool checks for the same release on both hosts."""
from base import D,R,P,sha
from jan_ranges import read
from archive_frame29 import bundle
import sys

def run(write):
    assert __debug__
    marker=P/'grow29/verified.json'
    signed=R/'grow29_storage.json'
    files=[D/'repeat_store29.py',signed]
    assert sha(signed)=='c6807c4250fc3abe376e220ee00b8a840de4b750b0911e50d7c64dcf2bfc122a'
    release=read(signed)
    assert release['verification']==read(marker) and set(release['hosts'])=={'gpu04','gpu05'}
    for name,h in [('track29_w12','53bb464456a11b3d581d37cd2660bd936e0f2626b5676310580c5b400f95116b'),
                   ('grow29','1f41f75abb34c307d66eb8af5c93c635a0d259a94b66b3d4d4c88a060559c4f8')]:
        a=R/('stability29_'+name+'.json');b=R/('stability29_steps_'+name+'.json')
        files.extend([a,b])
        assert sha(b)==h and read(b)['first_report_sha256']==sha(a)
        assert read(b)['release_summary']==read(a)['release_summary']==sha(R/name/'summary.json')
        assert read(b)['script']==sha(D/'stability29_steps.py') and read(a)['script']==sha(D/'stability29.py')
        if name=='grow29':assert read(b)['receipt']==read(a)['receipt']==sha(marker)
    prev=read(files[-3])['results']['literal']['groups']['all/all']
    full=read(b)['results']['literal']['groups']
    assert prev==full['cumulative/12/all'] and full['all/all']==full['cumulative/23/all']
    c=R/'stability29_added_grow29.json';gap=R/'repeat_gap29.json'
    assert sha(c)=='6ec5bc897015109cbaae86ebc2ef1e90f5f73461441392eb9bde803dda6ab9a8'
    assert read(c)['step_report_sha256']==read(gap)['verification']==sha(b)
    assert all(sha(D/f)==sig for f,sig in read(c)['scripts'].items())
    assert sha(gap)=='252a948e961d9b05bd314b3f67edd51284178e5ffbac71c356a5ef92e6008c65'
    assert read(gap)['script']==sha(D/'repeat_gap29.py') and read(gap)['storage']==sha(signed)
    files.extend([c,gap])
    files.extend(D/(k+'.py') for k in ['stability29','stability29_steps','stability29_added','repeat_gap29',
                     'test_stability29','test_stability29_steps','test_repeat_gap29'])
    print(bundle('repeat_growth29',{p.name:p for p in files},write,R/'repeat_growth29_storage.json'))
if __name__=='__main__':run(sys.argv[1:]==['--publish'])
