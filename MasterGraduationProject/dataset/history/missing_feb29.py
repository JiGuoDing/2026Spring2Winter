"""Diagnostic only. Read post-opening page actions once, record scoped evidence, never change a head."""
from base import D,P,R,sha,db,now
from jan_ranges import encoded,read,save,digest
from collections import Counter,defaultdict
import gzip,hashlib,json,re,sys,xml.etree.ElementTree as ET
HOME=P/'tail3108'
LOG=HOME/'missing_feb29_log.json.gz'
ACT=HOME/'missing_feb29_events.json.gz'
DETAIL=HOME/'missing_feb29.jsonl.gz'
OUT=R/'missing_feb29.json'
PINS={'moves27':'be6f83dd6c7ca8d9b58feb66ac814c684a8dd047ca1c25aa7adfa1eb86ef9700',
    'frame_after29':'6b383c6ef2e5163a9a0976516b90451cecdd5fdf466a3ac5014b26e68bfddc76',
    'feb_targets29':'b3bf0aab87ae83b1344c2f4e4d4261ac1353822abc55d82ca32be254dc92e14d',
    'feb_read29':'a7e23b14e102f666d39a20272326758b47e615b141aeea771721cabc0d3e1ceb',
    'feb_successors29':'5f94d8a3f20fb75d73330b4dd7ffbba06e6b40fad9f055328481e77a0a36f7f6'}
START='2025-02-01 00:00:00'
STOP='2025-03-01 00:00:00'
FOOTER='2025-02-01 09:31:21'
def report(name):return read(R/(name+'.json'))
def rows_sha(path,h):
    assert sha(path)==h
    with gzip.open(path) as f:return list(map(json.loads,f))

def targets():
    assert __debug__
    for n,h in PINS.items():assert sha(R/(n+'.json'))==h
    info=report('feb_targets29');checks=report('feb_read29')
    raw=HOME/'feb29/targets.json.gz'
    assert sha(raw)==info['target_sha256']
    refs={r['page_id']:r for r in json.loads(gzip.decompress(raw.read_bytes()))}
    post=report('frame_after29')
    assert post['footer'].endswith('2025-02-01  9:31:21') and sum(post['counts'].values())==6945523
    after=rows_sha(HOME/'post_only29.jsonl.gz',post['details_sha256'])
    changed={r['page_id']:r for r in after}
    assert len(after)==len(changed)==6945523-post['counts']['equal']
    pending={}
    for row in rows_sha(HOME/'feb29/checks.jsonl.gz',checks['rows_sha256']):
        label=row['assessment']
        if label not in ('no_index_entry','title_mismatch','namespace_mismatch'):continue
        p=row['page_id'];t=refs[p]
        assert row['rev']==t['rev'] and t['ts']<START and p not in pending
        entry=changed.get(p,dict(page_id=p,rev=t['rev'],after_rev=t['rev'],after_state='equal'))
        assert entry['rev']==t['rev']
        pending[p]=dict(page_id=p,rev=t['rev'],title=t['title'].replace(' ','_'),prior=label,
            index=t.get('index_title'),early_table=entry,outside_ranges=p in info['outside_ranges'])
    assert Counter(r['prior'] for r in pending.values())==dict(no_index_entry=132,title_mismatch=1,namespace_mismatch=8)
    assert set(info['no_index_entry'])=={p for p,r in pending.items() if r['prior']=='no_index_entry'}
    return pending

def extract_event(items):
    path=P/'events/2025-02.parquet'
    meta=P/'events/2025-02.json'
    assert sha(meta)=='de7222eee9984cdba0b4525349180bda1a753229956568bbac2627d018f00694'
    prev=report('feb_successors29')['months']['2025-02']
    assert prev==report('frame_after29')['inputs']['partitions/events/2025-02.parquet']
    st=path.stat()
    assert st.st_size==read(meta)['bytes'] and st.st_mtime_ns<=(R/'feb_successors29.json').stat().st_mtime_ns
    keys=sorted(set(items)|{r['early_table']['alt'] for r in items.values() if r['early_table'].get('alt')})
    revs=sorted(r['rev'] for r in items.values())
    names=sorted({r['title'] for r in items.values()})
    with db(threads=1,limit='550MB') as c:
        result=c.execute("""select source_row,entity,action,page_id,ts::varchar as ts,ns,title,rev,parent
            from read_parquet(?) where ts>=?::timestamp and ts<?::timestamp and
            (page_id in (select unnest(?)::bigint) or (entity='revision' and parent in (select unnest(?)::bigint))
            or (entity='page' and title in (select unnest(?)::varchar)))
            order by ts,source_row""",[str(path),START,STOP,keys,revs,names])
        fields=[v[0] for v in result.description]
        rows=[dict(zip(fields,r,strict=True)) for r in result.fetchall()]
    new=path.stat()
    assert (new.st_size,new.st_mtime_ns)==(st.st_size,st.st_mtime_ns)
    return dict(prior_file_sha256=prev,prior_receipt=PINS['feb_successors29'],meta_sha256=sha(meta),
        bytes=st.st_size,mtime_ns=st.st_mtime_ns,window=[START,STOP],rows=rows)

class SignedReader:
    def __init__(self,f):
        self.f=f;self.h=hashlib.sha256();self.other=hashlib.sha1()
    def read(self,n=-1):
        b=self.f.read(n);self.h.update(b);self.other.update(b)
        return b

def name(s):
    return s.replace(' ','_') if s else None

def extract_log_item(block,stamp):
    node=ET.fromstring(block)
    raw=(node.findtext('params') or '').encode()
    to=None
    m=re.search(rb'"4::target";s:(\d+):"',raw)
    if m:
        end=m.end()+int(m[1])
        if raw[end:end+2]==b'";':to=raw[m.end():end].decode()
    a=re.search(rb'"associated_rev_id";(?:i:|s:\d+:")(\d+)',raw)
    return dict(log_id=int(node.findtext('id')),ts=stamp[:19].replace('T',' '),kind=node.findtext('type'),
                op=node.findtext('action'),src=name(node.findtext('logtitle')),dst=name(to),
                associated=int(a[1]) if a else None)

def extract_log(items):
    spec=report('moves27');path=P/'moves27/enwiki-20250201-pages-logging27.xml.gz'
    assert path.stat().st_size==spec['source_bytes']
    names={s for r in items.values() for s in [r['title'],'Draft:'+r['title'],r['index']] if s}
    revs={r['rev'] for r in items.values()}
    n=missing=0;lo=hi=None;hits=[];counts=Counter()
    with path.open('rb') as src:
        w=SignedReader(src)
        with gzip.GzipFile(fileobj=w) as f:
            buf=b''
            while chunk:=f.read(2**20):
                rows=(buf+chunk).split(b'</logitem>')
                buf=rows.pop()
                assert len(buf)<32*2**20
                for row in rows:
                    i=row.find(b'<logitem>')
                    assert i>=0
                    n+=1
                    a=row.find(b'<timestamp>',i)
                    if a<0:missing+=1;continue
                    stamp=row[a+11:a+31]
                    assert stamp[19:]==b'Z'
                    if stamp<b'2025-02-01':continue
                    if stamp>=b'2025-03-01':continue
                    lo=min(lo,stamp) if lo else stamp;hi=max(hi,stamp) if hi else stamp
                    if not any(k in row for k in (b'<type>move</type>',b'<type>merge</type>',b'<type>delete</type>',b'<type>import</type>')):continue
                    e=extract_log_item(row[i:]+b'</logitem>',stamp.decode())
                    counts[(e['kind'] or '')+'/'+(e['op'] or '')]+=1
                    if e['src'] in names or e['dst'] in names or e['associated'] in revs:hits.append(e)
        assert w.h.hexdigest()==spec['source_sha256'] and w.other.hexdigest()==spec['source_sha1']
        assert n==spec['raw_rows'] and missing==spec['unknown']
    return dict(raw_sha256=spec['source_sha256'],raw_rows=n,unknown=missing,selected_counts=counts,
             first_post=lo.decode(),last_post=hi.decode(),rows=sorted(hits,key=lambda r:(r['ts'],r['log_id'])))

def extract():
    items=targets()
    for path,fn in [(ACT,extract_event),(LOG,extract_log)]:
        if not path.exists():
            result=fn(items)
            result.update(targets_sha256=digest(encoded(items)),pins=PINS)
            save(path,gzip.compress(encoded(result),mtime=0))
        data=json.loads(gzip.decompress(path.read_bytes()))
        print(now(),path.name,sha(path),len(data['rows']),data.get('last_post'),flush=True)

def full(e):
    if e['ns'] not in (0,118) or not e['title']:return None
    return ('Draft:' if e['ns']==118 else '')+name(e['title'])

def correlate(e,current,logs):
    end=full(e)
    if end is None:return []
    valid=[r for r in logs if r['ts']==e['ts'] and r['kind']==e['action']]
    if e['action']=='delete':
        return [r for r in valid if r['src']==end and r['op'] in ('delete','delete_redir','delete_redir2')]
    if e['action']=='move':
        return [r for r in valid if r['src']==current and r['dst']==end and r['op'] in ('move','move_redir')]
    return []

def trace(ref,events,logs,until):
    p=ref['page_id'];own=[e for e in events if e['page_id']==p and START<=e['ts']<=until]
    page=[e for e in own if e['entity']=='page'];name_now=ref['title']
    moves=[];deletes=[]
    for e in page:
        found=correlate(e,name_now,logs)
        evidence=dict(event=e,from_title=name_now,matched=found)
        if e['action']=='move':
            moves.append(evidence)
            name_now=full(e)
        elif e['action']=='delete':
            evidence['title_follows_path']=full(e)==name_now
            deletes.append(evidence)
    if ref['prior']=='no_index_entry':
        if deletes:
            assert len(deletes)==1
            label='deletion_with_log' if len(deletes[0]['matched'])==1 else 'deletion_event_only'
        elif ref['outside_ranges']:label='outside_range'
        else:label='not_explained'
    elif moves and all(len(m['matched'])==1 for m in moves) and not deletes and name_now==ref['index']:
        label='moved_to_draft' if name_now.startswith('Draft:') else 'changed_title'
    else:label='not_explained'
    return dict(**ref,classification=label,move_steps=moves,delete_steps=deletes,
        by_footer=sum(e['ts']<=FOOTER for e in page),later_page_actions=sum(e['entity']=='page' and e['page_id']==p and e['ts']>until for e in events),
        observed_direct_children=[e['rev'] for e in own if e['entity']=='revision' and e['parent']==ref['rev']])

def summarize(check):
    items=targets()
    pins={ACT.name:'48c83e6efa07ecfa60d112918c03b58d0a32cd72d8714169516f975943a782d8',
          LOG.name:'5283dfecf57271e216c0f5f3121dfeb08c4d0bfb024732bd5d06eaa9f3b693c7'}
    stored=[]
    for path in (ACT,LOG):
        assert sha(path)==pins[path.name]
        d=json.loads(gzip.decompress(path.read_bytes()))
        assert d['pins']==PINS and d['targets_sha256']==digest(encoded(items))
        assert all(START<=e['ts']<STOP for e in d['rows'])
        stored.append(d)
    activity,log=stored
    status=HOME/'supplement29/dumpstatus.json'
    assert sha(status)=='3d438339c61cfcc7c240ea35d740a5a120ac8c1b5a32428856c4135bed78a964'
    job=read(status)['jobs']['articlesmultistreamdump']
    assert job['status']=='done'
    until=job['updated']
    assert log['first_post'][:19].replace('T',' ')==START and log['last_post'][:19].replace('T',' ')>=until
    rows=[trace(t,activity['rows'],log['rows'],until) for _,t in sorted(items.items())]
    noindex=[r for r in rows if r['prior']=='no_index_entry']
    deleted=[r for r in noindex if r['delete_steps']]
    assert all(len(r['delete_steps'])==1 and r['delete_steps'][0]['title_follows_path'] for r in deleted)
    assert len(rows)==len({r['page_id'] for r in rows})==141
    payload=gzip.compress(b''.join(encoded(r) for r in rows),mtime=0)
    report_data=dict(inputs=PINS,extracts=pins,dumpstatus_sha256=sha(status),script=sha(D/'missing_feb29.py'),
            details_sha256=digest(payload),opening_utc=START,roster_footer=FOOTER,job_updated=until,
            event_end_exclusive=STOP,observed_post_log_bounds=[log['first_post'],log['last_post']],
            checked=len(rows),by_prior=Counter(r['prior'] for r in rows),
            counts=Counter(r['classification'] for r in rows),no_index=len(noindex),
            other_ids=[r['page_id'] for r in noindex if not r['delete_steps']],
            deletion_after_move=sum(bool(r['move_steps']) for r in deleted),
            events_with_deletion_before_footer=sum(r['delete_steps'][0]['event']['ts']<=FOOTER for r in deleted),
            preceding_roster_on_deletions=Counter(r['early_table']['after_state'] for r in deleted),
            deleted_by_day=Counter(r['delete_steps'][0]['event']['ts'][:10] for r in deleted),
            last_deletion=max(r['delete_steps'][0]['event']['ts'] for r in deleted),
            log_deletion_actions=Counter(r['delete_steps'][0]['matched'][0]['op'] for r in deleted if r['delete_steps'][0]['matched']),
            matched_move_steps_for_changed_indexes=sum(len(r['move_steps']) for r in rows if r['classification'] in ('moved_to_draft','changed_title')),
            event_metadata=activity['meta_sha256'],previous_event_file_sha256=activity['prior_file_sha256'],
            diagnostic_only=True,draw_allowed=False,integrated=False,eligibility_changed=False,used_for_selection=False,
            limits=['Only post-opening diagnostics. Neither the page-table footer nor the XML job update describes a row-level observation.',
                    'One February event query, using the earlier signed hash with metadata, byte count and mtime checks. No full file rehash.',
                    'Raw logging volume was hashed during one stream. Existing filtered logs stop before February. Only matching original, Draft and index titles or target revision links were extracted.',
                    'A different title after a move can fall outside the scoped log extract. A missing log match does not mean no log exists.',
                    'A same-second and same-name log match corroborates the event but does not establish which exact revision the dump saw.',
                    'No proof of opening survival, ownership, payload, cause of deletion or permissions is inferred from subsequent activity.'])
    if not check:save(DETAIL,payload);save(OUT,encoded(report_data))
    assert OUT.read_bytes()==encoded(report_data) and DETAIL.read_bytes()==payload
    print(report_data['counts'],report_data['events_with_deletion_before_footer'],report_data['log_deletion_actions'],sha(OUT),sha(DETAIL))
if __name__=='__main__':
    if sys.argv[1:]==['--extract']:extract()
    elif sys.argv[1:] in ([],['--check']):summarize(bool(sys.argv[1:]))
    else:raise ValueError('unknown option')
