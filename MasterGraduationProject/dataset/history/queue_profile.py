"""Compare complete, contiguous batches using signed counts and separate elapsed times."""
import json,re
from datetime import datetime
from base import P,R,D,sha

def read(key):return json.loads((R/(key+'.json')).read_bytes())
def elapsed(a,b):
    seconds=(datetime.fromisoformat(b)-datetime.fromisoformat(a)).total_seconds()
    assert seconds>0
    return round(seconds,3)

def profile(log,first):
    end=first+23
    def stamp(pattern):
        matches=[m for line in log if (m:=re.fullmatch(r'(\S+) '+pattern,line))]
        if len(matches)!=1:raise ValueError(f'expected one log entry: {pattern}')
        return matches[0].groups()
    start,capacity=stamp(f'dispatch {first} {end} workers_per_host '+r'(\d+)')
    prior,=stamp(f'published {first-1}')
    finished,=stamp(f'published {end}')
    tag=f'ranges_{first}_{end}'
    plan=read(tag)
    progress=read(tag+'_progress')
    result=read(f'xml{end}_months18')
    base=read(f'xml{first-1}_months18')
    storage=read(f'xml{end}_months18_storage')
    assert len(storage)==3 and [o['host'] for o in storage]==['gpu04','gpu05','gpu04']
    receipt=json.loads((P/'logs'/f'gpu04_xml{end}_months18_evidence.json').read_bytes())
    assert all(receipt[k]==v for k,v in storage[-1].items())
    assert receipt['hashes'][f'phase2_20261225/population/xml{end}_months18.parquet']==result['opening_sha256']
    assert progress['verified']==len(plan)==24 and not progress['failures'] and not progress['remaining']
    assert sorted(x['job'] for x in plan)==sorted(progress['jobs'])
    c=progress['counts']
    assert all(result['counts'][k]-base['counts'].get(k,0)==n for k,n in c.items())
    assert c['total']==sum(c[k] for k in ('ok','empty','future','inconsistent','missing'))
    seconds=elapsed(start,progress['utc'])
    return dict(first=first,last=end,worker_limit_per_host=int(capacity),dispatch_utc=start,
        prior_publication_utc=prior,last_receipt_utc=progress['utc'],publication_utc=finished,
        to_last_receipt_seconds=seconds,pre_dispatch_seconds=elapsed(prior,start),
        after_last_receipt_seconds=elapsed(progress['utc'],finished),
        between_publications_seconds=elapsed(prior,finished),revisions=c['total'],
        raw_text_bytes=c['raw_text'],archive_bytes=sum(x['bytes'] for x in plan),
        revisions_per_second=round(c['total']/seconds,2),
        progress_sha256=sha(R/(tag+'_progress.json')),
        publication_sha256=sha(R/f'xml{end}_months18_storage.json'))

def report():
    log=(P/'logs'/'resume756d27.out').read_text('utf8',errors='replace').splitlines()
    a,b=[profile(log,k) for k in (661,685)]
    return dict(batches=[a,b],script=sha(D/'queue_profile.py'),
                reduction_to_last_receipt=round(1-b['to_last_receipt_seconds']/a['to_last_receipt_seconds'],6),
                reduction_between_publications=round(1-b['between_publications_seconds']/a['between_publications_seconds'],6),
                controlled_comparison=False,scope='Operational timing, two different batches. Does not measure joint eligibility review or dataset completion.')

if __name__=='__main__':
    result=report()
    path=R/'queue_profile708.json'
    if not path.exists():
        with path.open('x',encoding='utf8') as f:json.dump(result,f,indent=2)
    assert result==read(path.stem)
    print(json.dumps(result,indent=2))
