"""Locate a fixed set of missing January revisions in the February dump, never infer membership."""
from base import P,D,R,sha,now,js,ensure_space,db
from jan_ranges import read,encoded,digest,save
from jan_download29 import lock
from tail_index import verify,locate,HEADER
from tail_title_events import decode
from candidate_merge29 import bound,FRAME,REPORT
from jan_reconcile29 import REFERENCE
from tail_january import january_files
import gzip,re,time,sys,json,requests
from collections import Counter

ROOT=P/'tail3108/feb29'
IDX=ROOT/'indexes'
URL='https://wikimedia.bytemark.co.uk/wikimedia.org/dumps/enwiki/20250201/'
LIST=P/'roster/sha1sums.txt'
SUMMARY=R/'feb_targets29.json'
TARGET=ROOT/'targets.json.gz'
PROGRESS=R/'feb_targets29_progress.json'
PIN='d004b50e72518a3fd369401144fe98675b384081a7e5ae1d217dc364c4645216'
AUDIT='6680c1c1a7a50d5c8bf3a84c2efbc5903689c49ba4df1031854b43c8d5a4f002'

def manifest():
    assert __debug__ and sha(LIST)==PIN
    pairs={r.split()[1]:r.split()[0] for r in LIST.read_text().splitlines() if len(r.split())==2}
    seq=[]
    for f,h in pairs.items():
        m=re.fullmatch(r'enwiki-20250201-pages-articles-multistream-index(\d+)\.txt-p(\d+)p(\d+)\.bz2',f)
        if m:
            num,a,b=map(int,m.groups());xml=f.replace(f'-index{num}.txt',f'{num}.xml')
            assert xml in pairs and re.fullmatch('[0-9a-f]{40}',h) and a<=b
            seq.append((a,b,f,h,xml))
    seq.sort()
    assert len(seq)==68 and all(u[1]<v[0] for u,v in zip(seq,seq[1:]))
    return seq

def references():
    assert sha(REPORT)==REFERENCE and sha(FRAME)==read(REPORT)['overlay_sha256']
    assert sha(R/'jan_joint29_storage.json')==AUDIT
    with gzip.open(FRAME,'rb') as f:
        rows={v['page_id']:v for v in map(json.loads,f) if v['assessment'] in
              ('no_opening_record','january_version_not_substitutable','no_january_record')}
    assert len(rows)==615+1987+507
    files={};parts=january_files(files)
    c=db(threads=1)
    try:
        active=[p for p,r in rows.items() if r['assessment']=='no_opening_record']
        prev=c.execute("""select page_id,rev from read_parquet(?) join
            (select unnest(?)::bigint page_id) using(page_id)""",[parts,active]).fetchall()
        assert len(prev)==len(dict(prev))==615
    finally:c.close()
    for pid,rev in prev:
        if rows[pid]['rev']==rev:del rows[pid]
    assert len(rows)==2515
    data=bound()
    targets={}
    for r in data['rows']:
        pid=r[0]
        if pid not in rows:continue
        p=dict(zip(data['columns'],r,strict=True))
        assert p['rev']==rows[pid]['rev'] and p['event_hash'] and p['event_bytes']==p['nbytes']
        assert '2025-01-22'<=p['event_ts']<'2025-02-01' and p['event_parent']>=0 and p['title']
        targets[pid]=dict(page_id=pid,title=p['title'],rev=p['rev'],ts=p['event_ts'],nbytes=p['nbytes'],
                 parent=p['event_parent'],expected_digest=p['event_hash'],prior=rows[pid]['assessment'])
    assert len(targets)==len({x['rev'] for x in targets.values()})==2515
    return targets,files

def fetch(c,name,h):
    p=IDX/name
    if not p.exists():
        ensure_space(180)
        for attempt in range(4):
            try:
                with c.get(URL+name,headers=HEADER,timeout=(12,95)) as resp:
                    if resp.status_code in (403,429):raise RuntimeError('service refusal '+str(resp.status_code))
                    resp.raise_for_status()
                    assert resp.status_code==200
                    raw=resp.content
                import hashlib
                if hashlib.sha1(raw).hexdigest()!=h:raise ValueError('bad index '+name)
                save(p,raw);time.sleep(.25);break
            except requests.RequestException:
                if attempt==3:raise
                time.sleep(5*(attempt+1))
    verify(p,h)
    return p

def run(network=False):
    seq=manifest()
    data,files=references()
    print(now(),len(data),Counter(r['prior'] for r in data.values()),flush=True)
    if network:IDX.mkdir(parents=True,exist_ok=True)
    sources={};seen=set();located=set();blocks={};mismatches=[]
    with requests.Session() as c:
        for num,(lo,hi,name,h,xml) in enumerate(seq,1):
            group={p for p in data if lo<=p<=hi}
            if not group:continue
            assert not group & seen
            seen.update(group)
            if not network and not (IDX/name).exists():raise FileNotFoundError(name)
            f=fetch(c,name,h)
            sources[name]=dict(sha1=h,sha256=sha(f),bytes=f.stat().st_size)
            hits=locate(f,group)
            for pid,(a,b,title) in hits.items():
                r=data[pid];title=decode(title)
                if title!=r['title'].replace(' ','_'):mismatches.append(pid)
                r.update(index_title=title,xml=xml,index=name,start=a,end_inclusive=b,source_no=num)
                assert blocks.setdefault((xml,a),b)==b
                located.add(pid)
            if network:js(PROGRESS,dict(utc=now(),indexes=len(sources),checked=len(seen),located=len(located),
                             intended=len(data),blocks=len(blocks),closed=False))
            print(now(),num,len(seen),len(located),len(blocks),flush=True)
    # Preserve IDs outside the dump ranges as unresolved. A later owner can appear on an older event.
    outside=sorted(data.keys()-seen)
    assert outside==[81719834] and data[outside[0]]['rev']==1272522595 and outside[0]>seq[-1][1]
    assert len(seen)==2514 and not located.difference(seen)
    payload=gzip.compress(encoded([data[k] for k in sorted(data)]),mtime=0)
    report=dict(references=len(data),prior=Counter(r['prior'] for r in data.values()),indexes=sources,
        checked=len(seen),located=len(located),outside_ranges=outside,no_index_entry=sorted(data.keys()-located),
        absent_inside_ranges=sorted(seen-located),different_titles=sorted(mismatches),
        blocks=len(blocks),known_bytes=sum(b-a+1 for (_,a),b in blocks.items() if b is not None),
        open_ends=sum(b is None for b in blocks.values()),target_sha256=digest(payload),sha1sums=PIN,
        january=files,frame=REFERENCE,audit=AUDIT,script=sha(D/'feb_targets29.py'),
        draw_allowed=False,body_checked=False,eligibility_changed=False)
    if network:
        save(TARGET,payload);save(SUMMARY,encoded(report))
        js(PROGRESS,dict(utc=now(),indexes=len(sources),checked=len(seen),located=len(located),
                        intended=len(data),blocks=len(blocks),closed=True))
    else:assert TARGET.read_bytes()==payload and read(SUMMARY)==json.loads(encoded(report))
    print(now(),len(located),report['known_bytes'],len(mismatches),sha(SUMMARY),flush=True)

if __name__=='__main__':
    with lock('feb_target'):run(sys.argv[1:]==['--fetch'])
