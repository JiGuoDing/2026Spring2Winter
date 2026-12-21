"""Trace the old 16 added misuses through the old-equivalent control and risk policy."""
from collections import defaultdict
from bisect import bisect_left
import csv,gzip,sys
from .trial import HERE,old,TEST_STREAMS,ENV,A,G,C,locked,read,manifest,digest,write_rows
from sim.contracts import parse_iso_ts
from sim.review_costs import lines,loads,V12_DIR

def verify(root,review):
    assert locked()==read(root/'protocol.json')['lock']
    for folder in (root,review):
        assert manifest(folder)==(folder/'SHA256SUMS').read_text(encoding='utf8')
    audit=read(review/'audit.json')
    assert audit['source']==digest(HERE/'audit.py') and audit['batch']==digest(root/'SHA256SUMS')
    with (review/'changes.csv').open(encoding='utf8') as f:
        changes=list(csv.DictReader(f))
    found=[]
    for s in TEST_STREAMS:
        times={q['req_id']:parse_iso_ts(q['timestamp']) for q in loads(V12_DIR/f'streams/{s}.jsonl')}
        for e in ENV:
            key=f'{s}__{e}__main__'
            src=root/'diagnostics'
            for ext in ['csv','evictions','tools']:
                with gzip.open(src/f'{key}{A}.{ext}.gz') as x,gzip.open(old.HERE/f'v1/primary/{key}{C}.{ext}.gz') as y:
                    assert x.read()==y.read()
            lookup={}
            for folder,m in [(src,A),(root/'primary',G)]:
                candidates=defaultdict(list)
                for a in lines(folder/f'{key}{m}.decisions.gz'):
                    for v in a['ordinary']:
                        if 'req' in v:
                            candidates[v['req']].append(a['t'])
                lookup[m]=candidates
            for r in changes:
                if r['stream']!=s or r['env']!=e or r['combined']!='1' or r['full']!='0':
                    continue
                i=r['request']
                o=r['combined_source']
                found.append(dict(stream=s,env=e,request=i,prior_source=o,risk_source=r['guard_source'],
                                  still_unsafe=r['guard'],**{m+'_prior_mentions':bisect_left(lookup[m][o],times[i])
                                                            for m in [A,G]}))
    for e in ENV:
        part=[r for r in found if r['env']==e]
        print(e,len(part),sum(int(x['still_unsafe']) for x in part),[sum(x[m+'_prior_mentions'] for x in part) for m in [A,G]])
    return found

if __name__=='__main__':
    assert __debug__ and all(s.isalnum() for s in sys.argv[1:]) and len(sys.argv)==4
    write_rows(HERE/(sys.argv[3]+'.csv'),verify(HERE/sys.argv[1],HERE/sys.argv[2]))
