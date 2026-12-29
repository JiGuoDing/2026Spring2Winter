"""Revisit the 33 same-second ties and the old-title conflict outside the frame. CPU only."""
import gzip,json,sys,re,hashlib
from collections import defaultdict,Counter
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from base import P,D,R,sha,now
from redirect_source import classify

def encoded(x):
    return (json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(',',':'))+'\n').encode()

def digest(data):
    return hashlib.sha256(data).hexdigest()

def read(path):
    return json.loads(path.read_bytes())

def save(path,data):
    if not path.exists():
        with path.open('xb') as f:f.write(data)
    assert path.read_bytes()==data

BASE=P/'tail3108'
DETAIL=BASE/'ties_identity29_sources.json.gz'
OUT=R/'ties_identity29.json'
PINS={
 'identity_projection29':'2a5dc61998929ac627bbfffee4bf2e79a418dad0cd2229b172562a019970c2ae',
 'queue_map29':'8ad244351aa3252ff3bd3615bf84bffa554bba347bf19049a104c511c51ef8e8',
 'catalog_xml3108_months18':'b250970ba47845d29d4ec6ac8688439a3fc4c8303037035723e8f87be3861486',
 'review_status3108':'2bf2f4b03e383736bfd15ec5e3a31ecf2c64d02571435da727afb9db81fd5973',
 'feb_read29':'a7e23b14e102f666d39a20272326758b47e615b141aeea771721cabc0d3e1ceb',
 'jan_ownership29':'66f001fdccd6325c16150057791d0fbfa97121f79a383e44efae897852d16fae'}
CLASSIFIER='a69549aa93ad96caf1679ad26debbbb199cc97bc9037d69fd06677212e8a9901'
LOG='8bb7382be1e34d842e345a607ba3a386623f0b2d2794b9119283c62a3c466b64'
CLI=r"""
import ctypes as ct,sqlite3
from contextlib import closing
z=ct.CDLL('libzstd.so.1')
z.ZSTD_decompress.argtypes=[ct.c_void_p,ct.c_size_t,ct.c_void_p,ct.c_size_t]
z.ZSTD_decompress.restype=ct.c_size_t
result={}
for job,info in args.items():
    folder=root/'shards'/job
    manifest=root.parent/info['receipt']
    assert digest(manifest)==info['manifest_hash']
    rows={x.split('  ',1)[1]:x.split('  ',1)[0] for x in manifest.read_text().splitlines()}
    ix=folder/'index.sqlite'
    assert ix.resolve()==ix and (folder/'body.zst').resolve()==folder/'body.zst'
    assert digest(ix)==rows[ix.relative_to(root.parent).as_posix()]==info['index_sha256']
    with closing(sqlite3.connect(ix.as_uri()+'?mode=ro&immutable=1',uri=True)) as c,(folder/'body.zst').open('rb') as f:
        c.execute('pragma query_only=ON');c.execute('pragma temp_store=memory');c.execute('pragma cache_size=-30000')
        for p in info['pages']:
            q=c.execute('''select page as page_id,rev,ts,parent,bytes as nbytes,status as quality,digest,kind,block,offset
                from revision where page=? and ts=(select max(ts) from revision where page=? and ts<'2025-02-01')
                order by rev''',[p,p])
            names=[d[0] for d in q.description]
            parts=[dict(zip(names,x)) for x in q.fetchall()]
            assert parts
            for entry in parts:
                assert entry['quality']=='ok'
                addr,n,size,h=c.execute('select addr,compressed,raw,sha256 from block where id=?',[entry['block']]).fetchone()
                f.seek(addr)
                assert 0<n<67108864 and 0<size<67108864
                data=f.read(n);assert len(data)==n
                buf=ct.create_string_buffer(size)
                assert z.ZSTD_decompress(buf,size,data,n)==size
                assert hashlib.sha256(buf.raw).hexdigest()==h
                i=entry['offset'];length=entry['nbytes']
                assert 0<=i<i+length<=size
                body=buf.raw[i:i+length]
                assert int(hashlib.sha1(body).hexdigest(),16)==int(entry['digest'],36)
                assert classify(body.decode())[0]==entry['kind']
                entry['raw_sha256']=hashlib.sha256(body).hexdigest()
                entry['block_sha256']=h
            result[p]=parts
print(json.dumps(result))
"""
COLLISION=r"""
sys.path.insert(0,'runtime/python313')
import duckdb
for name,h in args['files'].items():assert digest(root/name)==h
q=duckdb.connect(config={'threads':1,'memory_limit':'2GB','temp_directory':''}).execute
def rows(sql,params):
    c=q(sql,params)
    fields=[k[0] for k in c.description]
    return [dict(zip(fields,r)) for r in c.fetchall()]
r=rows('''select page_id,rev,title,body,route,nbytes from 'childguard3108/combined.parquet'
where title in ('IHS_Markit','Accuris') or page_id in (19035615,78996144,83567143)
or rev in (1250505504,1271838830,1271838909) order by page_id''',[])
e=rows('''select page_id,ts::varchar as ts,source_month,source_row,entity,action,ns,title,parent,rev,nbytes,content_hash as digest
 from read_parquet(['partitions/events/2024-12.parquet','partitions/events/2025-01.parquet'])
 where ts>='2024-12-01' and ts<'2025-02-01' and (page_id in (19035615,78996144,83567143)
 or (title in ('IHS_Markit','Accuris') and ns=0) or parent=1250505504 or rev in (1271838906,1271838830,1271838909))
 order by ts,source_month,source_row''',[])
print(json.dumps(dict(active=r,events=e),default=str))
"""

def pinned():
    assert __debug__ and sha(D/'redirect_source.py')==CLASSIFIER
    for n,h in PINS.items():assert sha(R/(n+'.json'))==h,n
    q=read(R/'queue_map29.json');src=BASE/'queue_map29.jsonl.gz'
    assert sha(src)==q['data_sha256']
    with gzip.open(src) as f:items=[t for t in map(json.loads,f) if t['next_check'] in ('tied','candidate_collision')]
    assert Counter(x['next_check'] for x in items)==dict(tied=33,candidate_collision=1)
    prior=BASE/'identity_projection29.json.gz'
    assert sha(prior)==read(R/'identity_projection29.json')[prior.name]
    projected={x['page_id']:x for x in json.loads(gzip.decompress(prior.read_bytes()))}
    return {x['page_id']:x for x in items},projected

def routes(items):
    catalog=read(R/'catalog_xml3108_months18.json')
    pins={};plans=defaultdict(dict)
    for p in sorted(items):
        row,=[r for r in catalog['routes'] if r['lo']<=p<=r['hi']]
        host=row['host'];job=row['directory'].split('/')[-1]
        assert host in ('gpu04','gpu05') and re.fullmatch(r'p[0-9]+',job)
        assert row['storage']=='sqlite+zstd' and row['directory']==catalog['root']+'/shards/'+job
        if job not in plans[host]:
            proof,done=[P/'expansion'/(job+'.'+ext) for ext in ('proof','done')]
            info=read(proof);rec=read(done)['ack']
            assert info['sha256']==row['source_sha256'] and rec['host']==host==info['host']
            assert rec['manifest'] in row['manifests'] and info['job']==job
            h=digest(''.join(v+'  '+k+'\n' for k,v in sorted(rec['hashes'].items())).encode())
            assert h==info['proof_sha256']
            key='phase2_20261225/shards/'+job+'/'
            plans[host][job]=dict(pages=[],receipt=rec['manifest'],manifest_hash=h,index_sha256=rec['hashes'][key+'index.sqlite'])
            pins[job]=dict(host=host,proof=sha(proof),done=sha(done),opening=rec['hashes'][key+'opening.tsv.gz'])
        plans[host][job]['pages'].append(p)
    return pins,dict(plans)

def dump():
    from tail_frame_store29 import execute
    items,ix=pinned();receipts,plans=routes(items)
    classifier=(D/'redirect_source.py').read_text(encoding='utf8').split('def scan(')[0]
    assert 'def classify' in classifier
    collision_inputs={k:v for k,v in read(R/'queue_map29.json')['sources'].items()
                      if k.startswith(('childguard3108/combined','partitions/events/'))}
    assert len(collision_inputs)==3
    with ThreadPoolExecutor(max_workers=2) as pool:
        workers={h:pool.submit(execute,h,classifier+CLI,v) for h,v in plans.items()}
        keys={}
        for h,w in workers.items():
            a=w.result()
            assert not a.keys() & keys.keys()
            keys.update(a)
            print(now(),h,len(a),flush=True)
    assert set(map(int,keys))==items.keys()
    col=execute('gpu04',COLLISION,dict(files=collision_inputs))
    spec=dict(receipts=receipts,plans=plans,collision_inputs=collision_inputs,inputs=PINS,classifier=CLASSIFIER,
              cli=digest(CLI.encode()),collision_query=digest(COLLISION.encode()),records=keys,conflict=col)
    raw=gzip.compress(encoded(spec),mtime=0)
    save(DETAIL,raw)
    assert DETAIL.read_bytes()==raw
    print(now(),sha(DETAIL),len(col['events']),col['active'])

SOURCE_HASH='45cdfd19fc900aa9ac4c29d87c431df3c3d1f72acdb476cf1ecf82c958807964'
def tie(t,rows):
    if not (t['stable'] and t['jan_ordinary'] and t['dec_ordinary'] and t['dec_rev']==t['jan_rev']
            and not any(t[x] for x in ['children','other_claims','lifecycle_events','bridge_events','revision_collision','title_collision'])):
        return 'review_anchor'
    if len(rows)!=2 or any(x['page_id']!=t['page_id'] or x['kind']!='no_directive' or x['quality']!='ok' or
                           x['ts']>='2025-02-01' or not x['digest'] for x in rows):return 'review_source'
    a,b=rows
    if a['ts']!=b['ts'] or a['rev']==b['rev']:return 'review_tie'
    if b['rev']!=t['jan_rev']:a,b=b,a
    if b['rev']!=t['jan_rev'] or b['nbytes']!=t['jan_bytes']:return 'review_revision'
    if a['parent'] in (a['rev'],b['rev']) or b['parent']==b['rev']:return 'inconsistent_ancestry'
    if b['parent']==a['rev']:return 'unique_child_anchored'
    if a['parent']==b['parent'] and a['parent'] and a['raw_sha256']==b['raw_sha256'] and a['digest']==b['digest']:
        return 'same_payload_siblings_anchored'
    return 'review_disconnected'

def redirect_target(pid):
    from jan_repair_verify import _decompress,_parse
    root=BASE/'feb29'
    report=read(R/'feb_read29.json')
    assert sha(root/'checks.jsonl.gz')==report['rows_sha256'] and sha(root/'fetch.json')==report['plan']
    with gzip.open(root/'checks.jsonl.gz') as f:r,=[x for x in map(json.loads,f) if x['page_id']==pid]
    assert r['assessment']=='redirect_marker' and r['event_digest_verified'] and r['index_title_matches']
    job,=[j for j in read(root/'fetch.json')['jobs'] if any(pid in x[2] for x in j['blocks'])]
    assert job['number']==r['number']
    path=root/'sources'/f"{job['number']:02d}"/str(job['start'])
    meta=read(path.with_suffix('.json'))
    assert meta['plan']==digest(encoded(job))
    block,=[e for e in meta['entries'] if pid in e['pages']]
    assert block['start']==r['block']
    with path.with_suffix('.bin').open('rb') as src:
        src.seek(block['offset'])
        data=src.read(block['size'])
    assert digest(data)==block['sha256']
    page,=[p for p in _parse(_decompress(data,block['end']==meta['length']-1)) if p.findtext('id')==str(pid)]
    rev,=page.findall('revision')
    text=rev.findtext('text')
    assert page.findtext('ns')=='0' and rev.findtext('id')==str(r['rev']) and digest(text.encode())==r['raw_sha256']
    kind,dest,_=classify(text)
    assert kind==r['kind']=='direct' and page.find('redirect').get('title').replace(' ','_')==dest
    return dict(page_id=pid,rev=r['rev'],kind=kind,destination=dest,title=page.findtext('title').replace(' ','_'),
                digest=r['digest'],raw_sha256=r['raw_sha256'],nbytes=r['nbytes'],ts=r['ts'],block_sha256=block['sha256'])

def verify_move(t,conflict,log,red):
    active,=conflict['active'];events=conflict['events']
    move,=[r for r in events if r['page_id']==t['page_id'] and r['action']=='move']
    assert move['entity']=='page' and move['ns']==0 and move['ts']==log['at_utc']<'2025-02-01'
    assert log['kind']=='move' and not log['no_redirect'] and log['src']==t['jan_title']==red['title']==active['title']
    assert red['destination']==log['dst']==move['title']
    assert active['page_id']==red['page_id']!=t['page_id'] and active['rev']==red['rev']
    created,=[e for e in events if e['page_id']==active['page_id'] and e['entity']=='page' and e['action']=='create']
    revision,=[e for e in events if e['rev']==red['rev']]
    assert all(e['ts']==move['ts'] and e['ns']==0 and e['title']==log['src'] for e in [created,revision])
    assert all(revision[k]==red[k] for k in ('page_id','rev','nbytes','digest','ts')) and revision['parent']==0
    child,=[e for e in events if e['parent']==t['jan_rev']]
    linked,=[e for e in events if e['rev']==log['associated']]
    assert linked['parent']==child['rev'] and linked['page_id']==child['page_id']!=t['page_id']
    assert child['ts']<=linked['ts']<=move['ts'] and linked['ns']==child['ns']==118
    return dict(page_id=t['page_id'],prior=t['jan_rev'],prior_title=t['jan_title'],move=move,log=log,
                old_title_redirect=red,associated_revisions=[child,linked],assessment='old_title_reassigned_later_revision_owner_unresolved',
                used_later_state_for_selection=False)

def report(check):
    items,projected=pinned()
    assert sha(DETAIL)==SOURCE_HASH
    evidence=json.loads(gzip.decompress(DETAIL.read_bytes()))
    assert evidence['inputs']==PINS and evidence['cli']==digest(CLI.encode()) and evidence['collision_query']==digest(COLLISION.encode())
    by_id={int(k):v for k,v in evidence['records'].items()}
    assert by_id.keys()==items.keys()
    all_ties=[];conflict=None
    for p,t in sorted(items.items()):
        records=by_id[p]
        prior,=[r for r in records if r['rev']==t['opening_rev']]
        proj=projected[p]
        assert len(records)==proj['ties'] and all(prior[k]==proj[k] for k in ['page_id','rev','nbytes','parent','ts','digest','kind','quality'])
        if t['next_check']=='tied':
            all_ties.append(dict(page_id=p,prior_rep=t['opening_rev'],roster_rev=t['jan_rev'],in_fixed=t['in_fixed'],
                                  ts=prior['ts'],assessment=tie(t,records),same_text=records[0]['raw_sha256']==records[1]['raw_sha256']))
        else:
            assert t['title_collision'] and not t['revision_collision'] and t['jan_rev']==prior['rev']
            logs=P/'moves27/log.jsonl.gz'
            assert sha(logs)==LOG
            with gzip.open(logs) as src:
                move,=[r for r in map(json.loads,src) if r['src']==t['jan_title'] and '2025-01-22'<=r['at_utc']<'2025-02-01']
            red=redirect_target(evidence['conflict']['active'][0]['page_id'])
            conflict=verify_move(t,evidence['conflict'],move,red)
    assert len(all_ties)==33 and conflict is not None
    summary=dict(pages=len(by_id),by_host={h:sum(len(i['pages']) for i in jobs.values()) for h,jobs in evidence['plans'].items()},
        shards=len(evidence['receipts']),bodies=sum(len(v) for v in by_id.values()),ties=Counter(t['assessment'] for t in all_ties),
        first_row_differs_from_rosters=sum(t['prior_rep']!=t['roster_rev'] for t in all_ties),
        tied_pair_identical_text=sum(t['same_text'] for t in all_ties),title_reassigned=1)
    data=dict(summary=summary,ties=all_ties,collision=conflict,source_sha256=SOURCE_HASH,inputs=PINS,
      classifier_sha256=CLASSIFIER,move_log_sha256=LOG,script=sha(D/'ties_identity29.py'),queue_only=True,integrated=False,
      draw_allowed=False,eligibility_changed=False,
      limits=['Index hashes matched receipts. Only selected compressed blocks were read and verified.',
              'Two dated rosters and observed parent links support the selected heads. No identity decisions or heat reassignment.',
              'A shared parent leaves order unknown even where both bodies agree. A retrospective owner is not an opening alias.'])
    if not check:save(OUT,encoded(data))
    assert OUT.read_bytes()==encoded(data)
    print(now(),summary,sha(OUT))

if __name__=='__main__':
    if sys.argv[1:]==['--extract']:dump()
    elif sys.argv[1:] in ([],['--check']):report(bool(sys.argv[1:]))
    else:raise ValueError('unknown mode')
