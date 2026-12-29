"""Store the immutable record, supporting checks, and read-only status code on both hosts."""
from base import R,P,D,sha
from jan_ranges import read
from archive_frame29 import bundle
import sys
def run(write):
    assert __debug__
    files=[D/'IDENTITY_AND_TRACKING29.md',D/'archive_identity_track29.py',D/'status_late29.py',
           D/'history_ahead29.py',D/'test_history_ahead29.py',D/'test_identity_move29.py',D/'track/test_overlap.py']
    pins={'identity_move29_005':('identity_move29.py','script','ea25f1204b1d319c71a906196aaef8d10e1af0ce2a9a21e9d4fed337a43ab90c'),
          'identity_seven29':('identity_seven29.py','script','7b9598af0b70c6433d4178663bd18a88664b904d0cdfb029ac8ef809bb856740'),
          'track29_overlap':('track/overlap.py','audit_sha256','7710e5cc48ea591c012f43bc537567a2218fedfe9b18743cfb3140229e6d7af7')}
    for name,(script,key,h) in pins.items():
        path=R/(name+'.json')
        assert sha(path)==h and read(path)[key]==sha(D/script)
        files.extend([path,D/script])
    src=P/'tail3108/identity_seven29_source.json.gz'
    assert sha(src)==read(R/'identity_seven29.json')['source']
    files.append(src)
    assert read(R/'track29_overlap.json')['summary_sha256']==sha(R/'track29_w12/summary.json')
    assert read(R/'identity_move29_005.json')['checkpoint']==sha(R/'opening_late29_005.json')
    assert read(R/'identity_heat29.json')['reference']==sha(R/'opening_late29_005.json')
    assert read(R/'opening_late29_010.json')['strata']==read(R/'opening_late29_005.json')['strata']
    for name in ['identity_matrix29','identity_bracket29','identity_changes29','identity_heat29','sampling_audit29',
                 'track29_w12','anchor_restore29','opening_late29_005','opening_late29_010']:
        path=R/(name+'_storage.json')
        assert sorted(read(path)['hosts'])==['gpu04','gpu05']
        files.append(path)
    paths={p.name:p for p in files};assert len(paths)==len(files)
    print(bundle('identity_track29',paths,write,R/'identity_track29_storage.json'))
if __name__=='__main__':run(sys.argv[1:]==['--publish'])
