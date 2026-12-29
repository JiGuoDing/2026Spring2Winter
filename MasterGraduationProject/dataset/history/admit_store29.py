"""Mirror the small decision tables. The immutable original archives remain sharded."""
from archive_frame29 import bundle
from base import D,R,P,sha
from jan_ranges import read
import sys
HOME=P/'tail3108'
OUT=R/'admit_open29_storage.json'
def run(write):
    assert __debug__
    main=read(R/'admit_open29.json')
    pins=dict(main['inputs'],admit_open29='48b0620bbc0ce3bc9bd02f4da50dae38f4b921154c0ba670294f40e49ee67072',
            conflict_body29='da5a380cd701eb8664ce0f4eebac1ac8f34f4a3c5effef42249039b9b4ce681e',
            missing_follow29='0716525768d92d0717ee913728c3a825e2f6a53d82d007c6f46ccc7eda495d6b',
            prior_role29='a5eec3a9b2bcb469d80879b953b3539b3b55b9c7b98c0a174afed22c6955748b',
            pre_label29='77534e3b8dc54e47a567ede9947d1fac3a5f3c866d9a1003f7805ba087670514',
            history_speed29='ecee10c8bfd58312c70c9b7c836090694a0ab2eeaafc5bfa113756a639970ad2')
    files=[D/'admit_store29.py',D/'history_reuse29.py',D/'test_history_reuse29.py']
    for n in ('admit_open29','prior_role29','pre_label29','countercases29','cross_open29','missing_follow29','conflict_body29','history_speed29'):
        path=R/(n+'.json');doc=read(path)
        assert sha(path)==pins[n] and doc['script']==sha(D/(n+'.py'))
        files.extend([path,D/(n+'.py')])
        if n not in ('prior_role29','pre_label29','history_speed29'):files.append(D/('test_'+n+'.py'))
        if 'details_sha256' in doc:
            p=HOME/(n+'.jsonl.gz')
            assert sha(p)==doc['details_sha256'];files.append(p)
        for fname,key in {'admit_open29':[('admit_open29_additions.jsonl.gz','addition_sha256')],
            'prior_role29':[('prior_role29_source.json.gz','inputs')],
            'cross_open29':[('cross_open29_gpu04.json.gz','source_sha256'),('cross_open29_log.json.gz','log_sha256')],
            'missing_follow29':[('missing_follow29_source.json.gz','source_sha256'),('missing_follow29_page.json.gz','page_sha256')],
            'history_speed29':[('supplement29/speed29.json.gz','rows')]}.get(n,[]):
            p=HOME/fname;assert sha(p)==doc[key],fname
            files.append(p)
    paths={p.name:p for p in files}
    assert len(paths)==len(files)
    print(bundle('admit_open29',paths,write,OUT))
if __name__=='__main__':run(sys.argv[1:]==['--publish'])
