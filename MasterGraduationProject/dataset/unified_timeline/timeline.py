"""UTC evidence inventory. A file listing alone never certifies data availability."""
from datetime import date, datetime, timedelta
from finance import AUDIT,ARCHIVE,save,read,OUT,PRE,BEGIN,SPLIT,END
from inventory import HERE,RAW,ROOT,URLS,MONTHS,listing,sha
from scan import digest
import collections,json

def entries(name):
    rows=list(listing(name))
    mapping={f:(n,t) for f,n,t in rows}
    if len(mapping)!=len(rows) or any(n<=0 for f,n,t in rows):raise ValueError(name)
    return mapping

def days(start,stop):
    d=date.fromisoformat(start)
    while d.isoformat()<stop:
        yield d
        d+=timedelta(days=1)

def block(day):
    return 'prehistory' if day<BEGIN else 'development' if day<SPLIT else 'holdout'

def traffic_gate(day,stamp):
    # Reproducible simulation using archived timestamps, not an estimate of earliest publication.
    if not stamp:return ''
    modified=datetime.strptime(stamp,'%d-%b-%Y %H:%M').date()
    return max(day+timedelta(days=2),modified+timedelta(days=1)).isoformat()

def main():
    meta=[]
    for k in URLS:
        x=json.loads((RAW/(k+'.meta')).read_bytes())
        assert sha((RAW/k).read_bytes())==x['sha256']
        meta.append(dict(index=k,**x))
    save('directories.csv',meta)
    hashes={s.split()[1]:s.split()[0] for s in (RAW/'checksum').read_text().splitlines() if s}
    listing_map={t:entries(t) for t in URLS if t!='checksum'}
    sources=[]
    for r in read(AUDIT/'wm_files.csv'):
        kind='text' if r['series']=='text' else 'event'
        f=r['file']
        n,t=listing_map[kind][f]
        assert n==int(r['bytes'])
        if kind=='text':assert hashes[f]==r['sha256']
        path=ARCHIVE/f
        valid='listed'
        h=''
        if path.exists() and path.stat().st_size==n:
            h=digest(path)
            assert h==(r['sha256'] or json.loads((ARCHIVE/(f+'.meta')).read_bytes())['sha256'])
            valid='file_hash_checked'
        sources.append(dict(kind=kind,file=f,url=ROOT+URLS[kind]+f,bytes=n,directory_stamp=t,
                            official_sha256=r['sha256'],local_sha256=h,status=valid))
    assert len(sources)==len(hashes)+len(listing_map['event'])
    scans={}; event_days={};archives=[]
    for filename in sorted((HERE/'evidence').glob('*.bz2.json')):
        s=json.loads(filename.read_bytes())
        scans[s['file']]=s
        event_days.update(s.get('days',{}))
    expected={f'2026-11.enwiki.{m}.tsv.bz2' for m in MONTHS}|{'pageviews-20250221-user.bz2'}
    if set(scans)!=expected or not all(d.isoformat() in event_days for d in days(PRE,END)):
        raise ValueError('Missing or unexpected stream scan; check evidence before publishing the calendar')
    for s in sources:
        if s['file'] in scans:
            scan=scans[s['file']]
            assert s['bytes']==scan['bytes']
            s.update(status='full_stream_checked',local_sha256=scan['sha256'])
    save('wiki_sources.csv',sources)
    markers=[]
    for m in MONTHS:
        for kind,filename in [('event',f'2026-11.enwiki.{m}.tsv.bz2'),
                              ('views-'+m,'pageviews-'+m.replace('-','')+'01-user.bz2')]:
            data=(RAW/(filename+'.sample')).read_bytes()
            assert len(data)==4194304
            markers.append(dict(file=filename,offset=0,bytes=len(data),sha256=sha(data),url=ROOT+URLS[kind]+filename))
    save('prefixes.csv',markers)
    fin=read(OUT/'finance.csv')
    amendments=read(OUT/'amendments.csv')
    assert all(f['context_match']=='1' for f in fin)
    manifest=[]
    gates={}
    for d in days(PRE,END):
        key=d.isoformat()
        stamp=d.strftime('%Y%m%d')
        month=key[:7]
        ef=f'2026-11.enwiki.{month}.tsv.bz2'
        data=event_days.get(key,{})
        vf=f'pageviews-{stamp}-user.bz2'
        label=listing_map['views-'+month].get(vf,(0,''))[1]
        gates[key]=traffic_gate(d,label)
        day_keys=[(d-timedelta(days=n)).isoformat() for n in range(2,62)]
        scheduled=sum(bool(gates.get(k)) and gates[k]<=key for k in day_keys)
        listed=0
        for src,name in [('views-'+month,vf)]+[('hour-'+month,f'pageviews-{stamp}-{h:02}0000.gz') for h in range(24)]:
            size,mt=listing_map[src].get(name,(0,''))
            if size and src.startswith('hour'):listed+=1
            archives.append(dict(day=key,source=src,file=name,bytes=size,directory_stamp=mt,
                                 url=ROOT+URLS[src]+name,status='full_stream_checked' if name in scans else 'listed' if size else 'missing',
                                 local_sha256=scans.get(name,{}).get('sha256','')))
        current=[f for f in fin if f['assumed_replay_utc'][:10]<=key]
        new=[f for f in current if f['assumed_replay_utc'][:10]==key]
        received=[f for f in fin if f['accepted_utc'][:10]==key]
        covered=[r for r in amendments if r['accepted'][:10]<key]
        grouped=collections.Counter(f['cik'] for f in current)
        # Expose no content on the basis of an acceptance timestamp alone.
        manifest.append(dict(day_utc=key,phase=block(key),event_file=ef,
            event_rows=data.get('rows',''),revision_rows=data.get('revision',''),page_rows=data.get('page',''),
            event_hours=data.get('hours',''),event_first=data.get('first',''),event_last=data.get('last',''),
            view_file=vf,daily_user_listed=int(vf in listing_map['views-'+month]),hourly_listed=listed,
            view_payload_checked=int(vf in scans),view_directory_stamp=label,
            view_assumed_release_utc=gates[key]+'T00:00:00Z' if gates[key] else '',
            prior_60_scheduled=scheduled,prior_60_start=day_keys[-1],
            prior_60_end_exclusive=(d-timedelta(days=1)).isoformat(),
            sec_received=len(received),sec_assumed_added=len(new),sec_added_accessions='|'.join(x['accession'] for x in new),
            sec_assumed_total=len(current),issuers=len(grouped),two_reports=sum(n>=2 for n in grouped.values()),
            amended_originals=len({r['original'] for r in covered}),sec_cited_questions=sum(int(r['candidate_questions']) for r in current),
            strict_visibility='unknown'))
    save('traffic_sources.csv',archives)
    save('calendar.csv',manifest)
    counts=[]
    for name in ('prehistory','development','holdout','combined'):
        part=[x for x in manifest if x['phase']==name or (name=='combined' and x['phase']!='prehistory')]
        counts.append(dict(phase=name,first=part[0]['day_utc'],last=part[-1]['day_utc'],days=len(part),
            event_days_checked=sum(x['event_hours']==24 for x in part),
            events=sum(x['event_rows'] or 0 for x in part),revisions=sum(x['revision_rows'] or 0 for x in part),
            page_events=sum(x['page_rows'] or 0 for x in part),daily_files=sum(x['daily_user_listed'] for x in part),
            hourly_files=sum(x['hourly_listed'] for x in part),views_days_checked=sum(x['view_payload_checked'] for x in part),
            accepted=sum(x['sec_received'] for x in part),assumed_additions=sum(x['sec_assumed_added'] for x in part),
            end_filings=part[-1]['sec_assumed_total'],end_companies=part[-1]['issuers'],end_pairs=part[-1]['two_reports']))
    save('periods.csv',counts)
    print(counts[-1])
    print('User daily bytes',sum(r['bytes'] for r in archives if r['source'].startswith('views-')))
    print('Hourly bytes',sum(r['bytes'] for r in archives if r['source'].startswith('hour-')))
    print('Checked raw text packages',sum(x['kind']=='text' and x['status']=='file_hash_checked' for x in sources))
    print('Full scans',[(k,v['counts']) for k,v in scans.items()])
if __name__=='__main__':main()
