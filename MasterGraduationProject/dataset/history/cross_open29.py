"""Independent, date-bounded replay of a previously enumerated 1,625-ID review group.

No use of the February page table, traffic, post-cutoff edits or cache outcomes.
A recorded historical ID is not necessarily its owner at a particular instant.
"""
from collections import Counter,defaultdict
from pathlib import Path
import gzip,hashlib,json,sys
from base import D,P,R,sha
from jan_ranges import read,encoded,digest,save
from tail_frame_store29 import execute
HOME=P/'tail3108'
SRC=HOME/'cross_open29_gpu04.json.gz'
LOGS=HOME/'cross_open29_log.json.gz'
ROWS=HOME/'cross_open29.jsonl.gz'
OUT=R/'cross_open29.json'
START='2024-12-01 00:00:00'
STOP='2025-02-01 00:00:00'
PINS={
'queue_map29':'8ad244351aa3252ff3bd3615bf84bffa554bba347bf19049a104c511c51ef8e8',
'identity_matrix29':'75c33140c2d97139eb5e6c9c8f258565965625ceee63d17a58cd5406f59f7fb4',
'identity_projection29':'2a5dc61998929ac627bbfffee4bf2e79a418dad0cd2229b172562a019970c2ae',
'queue_jan_read29':'5068d3390f84300a6fdab337cac2007d19e54cc2eea9a414c5cea098a679a2ff',
'queue_jan_evidence29':'ba74283806f5d73eef992864a672f9e9982749b9bab730976d0c0cfc001b3f04',
'anchor_restore29':'b8253a12fd483d02a07fc225af763fce208cde54648bee7b747d8fd46b8140f7',
'stable_identity29_parents':'8febc033de9a5b5ef85ff1673dc17f60ac86d299c61b1565079dc32b02dc959a',
'moves27':'be6f83dd6c7ca8d9b58feb66ac814c684a8dd047ca1c25aa7adfa1eb86ef9700'}
def byid(rows):
    result={}
    for x in rows:
        assert x['page_id'] not in result
        result[x['page_id']]=x
    return result

def load(name,path,key='details_sha256'):
    assert sha(path)==read(R/(name+'.json'))[key]
    with gzip.open(path) as f:return byid(map(json.loads,f))

def inputs():
    assert __debug__
    for k,h in PINS.items():assert sha(R/(k+'.json'))==h
    matrix=load('identity_matrix29',HOME/'identity_matrix29.jsonl.gz')
    base=load('queue_map29',HOME/'queue_map29.jsonl.gz','data_sha256')
    selection={(k,x['classification']) for k,x in matrix.items()
        if (x['prior']=='stable_rosters_different_opening' and x['classification']=='aligned_identity_annual_body_missing')
        or (x['prior']=='different_or_absent_december' and x['classification'] in ('monthly_payload_incomplete','annual_body_unavailable'))}
    assert len(selection)==1625 and base.keys()==matrix.keys() and len(base)==3869
    old=load('queue_jan_read29',HOME/'queue_jan29/checked.jsonl.gz')
    moved=load('anchor_restore29',HOME/'anchor_restore29/checks.jsonl.gz')
    assert len(old)==1329 and len(moved)==516 and not old.keys()&moved.keys()
    jan=old|moved
    proof=HOME/'identity_projection29.json.gz'
    assert sha(proof)==read(R/'identity_projection29.json')[proof.name]
    annual=byid(json.loads(gzip.decompress(proof.read_bytes())))
    prior=load('stable_identity29_parents',HOME/'stable_identity29_parents.jsonl.gz')
    older=load('queue_jan_evidence29',HOME/'queue_jan29/evidence.jsonl.gz')
    refs={}
    for k,group in sorted(selection):
        q=base[k];b=jan[k];x=annual[k]
        assert b['rev']==q['jan_rev']==q['opening_rev']==x['rev']
        assert q['jan_bytes']==b['nbytes'] and b['ts']==x['ts']<STOP and b['parent']==x['parent']
        assert x['quality']=='missing' and x['nbytes']==-1 and x['ties']==1
        e=None
        if k in old:
            e,=older[k]['events'];p=prior[k]
            assert k==e['page_id'] and e['rev']==b['rev'] and p['parent_role']=='same_owner'
            assert not p['child_rows'] and p['parent']==b['parent']
        refs[k]=dict(page_id=k,dec_rev=q['dec_rev'],rev=b['rev'],title=q['jan_title'],prior=group,
            old_flag=q['identity_check'],fixed=q['in_fixed'],nbytes=b['nbytes'],ts=b['ts'],parent=b['parent'],
            jan_sha1=b['digest'],jan_verified=b['verified'],role=b['kind'],old_event=e)
    assert len({t['title'] for t in refs.values()})==len({t['rev'] for t in refs.values()})==1625
    return refs

QUERY=r"""
sys.path.insert(0,'runtime/python313')
import duckdb
for f,h in args['pins'].items():assert digest(root/f)==h
q=duckdb.connect(config={'threads':2,'memory_limit':'5GB','temp_directory':''}).execute
def fetch(sql,params=[]):
    c=q(sql,params);labels=[t[0] for t in c.description]
    return [dict(zip(labels,t)) for t in c.fetchall()]
q('''create temp table requested as select unnest(?)::bigint page_id,unnest(?)::bigint rev,
      unnest(?)::bigint dec_rev,unnest(?)::bigint parent,unnest(?)::varchar title''',
      [list(c) for c in zip(*args['refs'])])
q('''create temp table keys as select rev from requested union select dec_rev from requested union select parent from requested;
  create temp table audit as select * from read_parquet(['partitions/events/2024-12.parquet','partitions/events/2025-01.parquet'])
   where ts>=timestamp '2024-12-01' and ts<timestamp '2025-02-01';
  insert into keys select distinct rev from audit semi join requested using(page_id) where rev>0;
  create temp table event_subset as select * from audit where page_id in (select page_id from requested)
   or (ns=0 and title in (select title from requested))
   or rev in (from keys) or parent in (from keys)''')
output=dict()
output['events']=fetch('''select page_id,source_month,source_row,ts::varchar ts,entity,action,ns,title,rev,parent,nbytes,content_hash
    from event_subset order by source_month,source_row''')
output['months']=fetch('''select source_month,min(ts)::varchar earliest,max(ts)::varchar latest,count(*) n,
 countif(source_month is distinct from strftime(ts,'%Y-%m')) mismatch from audit group by 1 order by 1''')
q('drop table audit')
for n in ('dec01','jan23'):
    path=root/'rosters'/n
    meta=json.loads((path/'roster_verified.json').read_bytes())
    assert meta['complete']
    files=[]
    for f,h in meta['parts'].items():
        assert digest(path/f)==h
        files.append(str(path/f))
    output[n+'_footer']=meta['dump_footer']
    output[n]=fetch('''select page_id,rev,title,ns,is_redirect,is_wikitext,nbytes from read_parquet(?)
       where page_id in (select page_id from requested) or rev in (from keys)
       or (ns=0 and title in (select title from requested)) order by page_id,rev''',[files])
output['active']=fetch('''select page_id,rev,title from 'childguard3108/combined.parquet'
    where page_id in (select page_id from requested) or rev in (from keys)
       or title in (select title from requested) order by page_id''')
output['logs']=fetch('''select log_id,at_utc::varchar stamp,kind,op,src,dst,associated
    from read_json_auto('log27/log.jsonl.gz',format='newline_delimited',columns={log_id:'BIGINT',at_utc:'VARCHAR',
    kind:'VARCHAR',op:'VARCHAR',src:'VARCHAR',dst:'VARCHAR',associated:'BIGINT'})
    where src in (select title from requested) or dst in (select title from requested)
    or associated in (from keys) order by log_id''')
print(json.dumps(output,separators=(',',':')))
"""
def extract(refs,write):
    files=read(R/'queue_map29.json')['sources']
    pins={n:h for n,h in files.items() if n.startswith(('rosters/','partitions/events/','childguard3108/combined'))}
    assert len(pins)==5
    pins['log27/log.jsonl.gz']=read(R/'moves27.json')['sha256']
    args=dict(pins=pins,refs=[[x[z] for z in ('page_id','rev','dec_rev','parent','title')] for x in refs.values()])
    bound=dict(query=digest(QUERY.encode()),refs=digest(encoded(args['refs'])),pins=pins)
    if not SRC.exists() or write=='remote':
        assert write
        result=execute('gpu04',QUERY,args)
        body=gzip.compress(encoded(dict(bound=bound,data=result)),mtime=0)
        if write=='remote':assert SRC.read_bytes()==body
        else:save(SRC,body)
    blob=json.loads(gzip.decompress(SRC.read_bytes()))
    assert blob['bound']==bound
    return blob['data']

def revision_logs(refs,source,write):
    """Reopen only pre-cutoff revision actions. Never emit contributors, comments or revision text."""
    assert sha(D/'stable_identity29.py')=='e9d114fdae79693b45d254656beae1ef0f68a97dff5903f6f023a50a74eeb68f'
    from stable_identity29 import revision_action
    import xml.etree.ElementTree as ET
    targets={v for r in refs.values() for v in (r['rev'],r['dec_rev'],r['parent']) if v}
    targets.update(r['rev'] for r in source['events'] if r['rev'])
    names={r['title'] for r in refs.values()}
    meta=read(R/'moves27.json')
    check=dict(refs=digest(encoded(sorted(targets))),titles=digest(encoded(sorted(names))),
        archive=meta['source_sha256'],start=START,exclusive=STOP)
    if not LOGS.exists():
        assert write
        path=P/'moves27'/'enwiki-20250201-pages-logging27.xml.gz'
        assert sha(path)==meta['source_sha256']
        total=0;actions=0;unparsed=0;found=[]
        with gzip.open(path,'rb') as f:
            rest=b''
            while chunk:=f.read(1<<20):
                parts=(rest+chunk).split(b'</logitem>')
                rest=parts.pop()
                total+=len(parts)
                for v in parts:
                    if b'<action>revision</action>' not in v or b'<type>delete</type>' not in v:continue
                    stamp=v.split(b'<timestamp>',1)[1][:19].decode().replace('T',' ')
                    if not START<=stamp<STOP:continue
                    actions+=1
                    node=ET.fromstring(v[v.index(b'<logitem>'):]+b'</logitem>')
                    title=(node.findtext('logtitle') or '').replace(' ','_')
                    changes=revision_action((node.findtext('params') or '').encode())
                    if not changes:unparsed+=1
                    hits=sorted(targets.intersection(changes))
                    if hits or title in names:
                        found.append(dict(log_id=int(node.findtext('id')),stamp=stamp,title=title,
                                          target_revisions=hits,decoded_ids=len(changes)))
        assert total==meta['raw_rows'] and actions==meta['counts']['delete/revision']
        save(LOGS,gzip.compress(encoded(dict(check=check,total=total,actions=actions,
            ids_unavailable=unparsed,found=sorted(found,key=lambda r:r['log_id']))),mtime=0))
    obj=json.loads(gzip.decompress(LOGS.read_bytes()))
    assert obj['check']==check
    return obj

def assess(x,dec,jan,events,flags,logrows,revrows):
    def ordinary(z):return z['ns']==0 and z['is_wikitext'] and not z['is_redirect'] and z['nbytes']>0
    conflicts=set(flags)
    k=x['page_id'];v=x['rev'];a=x['dec_rev'];name=x['title']
    for r,expected in [(dec,a),(jan,v)]:
        if (r['page_id'],r['rev'],r['title'])!=(k,expected,name) or not ordinary(r):
            conflicts.add('roster')
    if jan['nbytes']!=x['nbytes'] or (a==v and dec['nbytes']!=jan['nbytes']):conflicts.add('roster_size')
    if x['ts']>=STOP or (a==v and x['ts']>'2024-12-03 16:12:45') or x['ts']>'2025-01-23 13:51:21':
        conflicts.add('outside_roster_clock')
    own={}
    for e in events:
        if not START<=e['ts']<STOP or e['ts'][:7]!=e['source_month']:raise ValueError('event outside window')
        if e['entity']!='revision' or e['action']!='create':conflicts.add('lifecycle');continue
        if (e['page_id'],e['title'],e['ns'])!=(k,name,0):conflicts.add('event_label')
        if e['rev'] in own:conflicts.add('duplicate_revision')
        own[e['rev']]=e
    head=own.get(v) if x['ts']>=START else x['old_event']
    if not head:conflicts.add('source_absent')
    if head and x['old_event'] and any(head[z]!=x['old_event'][z] for z in ('source_month','source_row',
             'page_id','rev','ts','parent','title','ns','nbytes','content_hash')):conflicts.add('local_source_disagrees')
    match=bool(head) and head['ns']==0 and all(head[z]==x[z] for z in ('page_id','rev','ts','parent','title'))
    if not match:conflicts.add('head_metadata')
    payload=None
    if head and head['nbytes'] is not None and head['content_hash'] is not None:
        payload=(head['nbytes'],head['content_hash'])==(x['nbytes'],x['jan_sha1'])
        if not payload:conflicts.add('payload')
    elif head and (head['nbytes'] is not None or head['content_hash'] is not None):
        conflicts.add('one_payload_field_missing')
    path=[];cur=v;prior=STOP
    while cur in own and cur not in path:
        edge=own[cur]
        if edge['ts']>prior:conflicts.add('time_inversion')
        if cur==a and edge['ts']>'2024-12-03 16:12:45':conflicts.add('december_after_footer')
        prior=edge['ts'];path.append(cur);cur=edge['parent']
    if cur in path or a not in path+[cur] or len(path)!=len(own):conflicts.add('chain_not_unique')
    if not x['jan_verified'] or x['role']!='no_directive':conflicts.add('january_anchor')
    hits=set();ids=set();unclear=[]
    for row in revrows:
        if not START<=row['stamp']<STOP:raise ValueError('log outside window')
        found=set(row['target_revisions']) & (set(path)|{v,a,x['parent']})
        if found or row['title']==name:
            ids.add(row['log_id']);hits.update(found)
            if not row['decoded_ids']:unclear.append(row['log_id'])
            if v in found:conflicts.add('revision_action_on_head')
    for row in logrows:
        if not START<=row['stamp']<STOP:raise ValueError('log outside window')
        if name in (row['src'],row['dst']) or row['associated'] in (set(path)|{v,a,x['parent']}):
            if row['kind']!='delete' or row['op']!='revision':conflicts.add('title_log')
            elif row['log_id'] not in ids:conflicts.add('log_not_checked')
            ids.add(row['log_id'])
    if unclear:conflicts.add('log_revision_unknown')
    return dict(page_id=k,rev=v,parent=x['parent'],ns=0,title=name,ts=x['ts'],dec_rev=a,
        nbytes=x['nbytes'],jan_sha1=x['jan_sha1'],metadata_match=match,payload_match=payload,
        chain='stable' if a==v else 'same_page_path',path_newest_first=path,event_count=len(events),
        evidence_month=head['source_month'] if head else None,evidence_row=head['source_row'] if head else None,
        earlier_source=x['ts']<START,old_flag=x['old_flag'],fixed=x['fixed'],prior=x['prior'],
        last_event=max((e['ts'] for e in events),default=None),log_ids=sorted(ids),
        revision_action_hits=sorted(hits),conflicts=sorted(conflicts))

def derive(refs,source,log):
    dec=byid(source['dec01']);jan=byid(source['jan23'])
    assert refs.keys()<=dec.keys() and refs.keys()<=jan.keys()
    index=defaultdict(list);owners=defaultdict(set);titles=defaultdict(set);flags=defaultdict(set)
    assert len({(e['source_month'],e['source_row']) for e in source['events']})==len(source['events'])
    for k,x in refs.items():
        for r in (x['rev'],x['dec_rev'],x['parent']):
            if r:owners[r].add(k)
        titles[x['title']].add(k)
    for e in source['events']:
        k=e['page_id']
        if k in refs:
            index[k].append(e)
            if e['rev']:owners[e['rev']].add(k)
    for r in source['events']+source['dec01']+source['jan23']+source['active']:
        k=r['page_id']
        if r.get('ns',0)==0:
            for i in titles[r['title']]-{k}:flags[i].add('other_title_owner')
        for i in owners[r['rev']]-{k}:flags[i].add('other_revision_owner')
        if r.get('parent'):
            for i in owners[r['parent']]-{k}:flags[i].add('child_of_other_page')
    for r in source['active']:
        if r['page_id'] in refs:flags[r['page_id']].add('already_in_frame')
    return [assess(refs[k],dec[k],jan[k],index[k],flags[k],source['logs'],log['found']) for k in sorted(refs)]

def run(write=False):
    refs=inputs();source=extract(refs,write);log=revision_logs(refs,source,write)
    assert sha(SRC)=='e0d0cceb237a3b5baa68d1097ab94bf7ebc6c638951325256e781a2d3d26a406'
    assert sha(LOGS)=='72a3cd55ff6aec2e1c13e809ed9a0ebff30151a70268e0c0aa0f74aab80919e8'
    assert source['dec01_footer'].endswith('2024-12-03 16:12:45') and source['jan23_footer'].endswith('2025-01-23 13:51:21')
    assert [m['source_month'] for m in source['months']]==['2024-12','2025-01'] and not any(m['mismatch'] for m in source['months'])
    rows=derive(refs,source,log)
    assert len(rows)==1625 and all(r['evidence_month']==r['ts'][:7] for r in rows)
    raw=gzip.compress(b''.join(encoded(x) for x in rows),mtime=0)
    result=dict(targets=len(rows),metadata_match=sum(x['metadata_match'] for x in rows),
        payload_match=Counter(str(x['payload_match']) for x in rows),chain=Counter(x['chain'] for x in rows),
        metadata_fields=['page_id','rev','ts','parent','ns','title'],earlier_source=sum(x['earlier_source'] for x in rows),
        december_january_events=len(source['events']),monthly=source['months'],prior_flags=sum(x['old_flag'] for x in rows),
        conflict_pages=[x['page_id'] for x in rows if x['conflicts']],conflicts=Counter(k for x in rows for k in x['conflicts']),
        log_pages=[x['page_id'] for x in rows if x['log_ids']],revision_log=log,after_january_footer=sum(
        t['ts']>'2025-01-23 13:51:21' for t in source['events']),month_source_by_prior={
        k:dict(targets=sum(r['prior']==k for r in rows),head_payload_matches=sum(
        r['prior']==k and r['payload_match'] is True for r in rows)) for k in sorted({r['prior'] for r in rows})},
        details_sha256=digest(raw),source_sha256=sha(SRC),log_sha256=sha(LOGS),script=sha(D/'cross_open29.py'),
        source_reports=PINS,draw_allowed=False,integrated=False,membership_changed=False,after_opening_used=False,
        limitations=['Review of previously scoped IDs only. Does not establish exhaustive site coverage or change any holds.',
        'December and January partition hashes, roster manifests and parts, and the filtered log were checked on gpu04. Older monthly observations reuse a separately archived extraction.',
        'Creation timestamps are historical. Event ownership can be reconstructed retrospectively. The annual row and event export are not assumed independent.',
        'Page-table export footers are outer bounds. Body evidence belongs to the January snapshot. A missing payload is not an independent digest check.',
        'No inference about deleted text, publication rights, or continuous survival between observations follows from missing records.'])
    if write is True:save(ROWS,raw);save(OUT,encoded(result))
    assert ROWS.read_bytes()==raw and OUT.read_bytes()==encoded(result)
    print(sha(OUT),result['metadata_match'],result['payload_match'],result['chain'],result['conflicts'],result['log_pages'])
if __name__=='__main__':
    if sys.argv[1:] not in [['--save'],['--check'],['--remote']]:raise ValueError('choose --save, --check or --remote')
    run({'--save':True,'--check':False,'--remote':'remote'}[sys.argv[1]])
