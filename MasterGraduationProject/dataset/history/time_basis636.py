"""Freeze archive inventory and elapsed times. No forecast of unmeasured Agent steps."""
from base import *
from statistics import mean,median

def estimate():
    def get(k):return json.loads((R/(k+'.json')).read_bytes())
    dst=R/'time_basis636.json'
    if dst.exists():
        stamps={int(n):datetime.fromisoformat(v) for n,v in get('time_basis636')['timestamps_utc'].items()}
    else:
        stamps={n:datetime.fromtimestamp((R/f'xml{n}_months18_storage.json').stat().st_mtime,timezone.utc)
                for n in range(348,637,24)}
    intervals={str(n):round((stamps[n]-stamps[n-24]).total_seconds()/60,3) for n in range(372,637,24)}
    normal=[intervals[str(n)] for n in range(372,589,24)]
    cat=get('catalog_xml636_months18')
    source=R/'annual_archive_routes.csv'
    assert sha(source)==get('route_coverage612')['inventory_sha256']
    taken={v['file'] for v in cat['routes']}
    planned=[v for start in range(637,878,24) for v in get(f'ranges_{start}_{start+23}')]
    assert len(taken)==638 and len(set(v['file'] for v in planned)-taken)==264
    left={'normal':[],'overlap':[],'split':[]}
    for r in rows(source):
        if r['file'] in taken:continue
        if r['kind']!='range':group='split'
        elif any(int(r['start_page'])<=p<=int(r['end_page']) for p in cat['revision_pieces_pending']):group='overlap'
        else:group='normal'
        left[group].append(int(r['source_bytes']))
    logs=(P/'logs/resume756d27.out').read_text(encoding='utf8').splitlines()
    def stamp(key):
        return datetime.fromisoformat(next(s for s in logs if key in s).split()[0])
    seconds=(stamp(planned[5]['file'])-stamp('published 636')).total_seconds()
    speed=sum(x['bytes'] for x in planned[:6])/seconds
    processing=(stamps[636]-stamp('source_p613 inputs/enwiki')).total_seconds()/60
    total=sum(x['bytes'] for x in planned)
    return dict(checkpoint=636,timestamps_utc={str(k):v.isoformat() for k,v in stamps.items()},
        interval_minutes=intervals,reference='372 through 588',mean_minutes=mean(normal),
        median_minutes=median(normal),interrupted_end=612,inventory_sha256=sha(source),
        remaining={k:[len(v),sum(v)] for k,v in left.items()},queue_bytes=total,
        first_six_seconds=seconds,first_six_bytes_per_second=round(speed),
        processing_minutes=round(processing,2),queue_hours_reference=round(11*mean(normal)/60,2),
        queue_hours_slow=round(total/speed/3600+processing*11/60,2),
        normal_days_reference=round(len(left['normal'])/24*mean(normal)/1440,2),
        normal_days_slow=round((sum(left['normal'])/speed/60+len(left['normal'])/24*processing)/1440,2),
        automatic_through=900)

if __name__=='__main__':
    obj=estimate()
    dest=R/'time_basis636.json'
    if not dest.exists():js(dest,obj)
    assert obj==json.loads(dest.read_bytes())
    print({k:v for k,v in obj.items() if k!='timestamps_utc'})
