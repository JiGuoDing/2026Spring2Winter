"""Clock and identity diagnostics for two exceptions. No names, text or hidden log fields are exported."""
import gzip,json,sys,hashlib
from collections import Counter
from datetime import datetime
from base import P,D,R,sha,db
T1='2025-01-25 21:08:24'
T2='2025-01-28 17:55:55'
CUT='2025-02-01'
A=78992993
B=81719834
DRAFT=79036963
HERE=P/'tail3108'
OUT=R/'exception30.json'
SRC=HERE/'exception30_source.json.gz'
DETAIL=HERE/'exception30.jsonl.gz'
PART=HERE/'role_bridge30_sources.json.gz'
MONTH='60222498cdd78d41425d27ae40522770a76f8f162d1a70cb2c181fa0185650b6'
ROLE='bb1805b459feb4f1cc6dc7cbf65bb52357e26b5294e0c231b5fad901a1e273aa'
MAN='34db6f0416535c8200be651501339ab0da8222170a90d949810d3547a33ad08a'
VIS='bae1f9f5302973d4a76680cbd6be9ee666070fcab652de09c2a9647d90bbca5a'
LOG='be6f83dd6c7ca8d9b58feb66ac814c684a8dd047ca1c25aa7adfa1eb86ef9700'
def read(path):return json.loads(path.read_bytes())
def enc(x):return (json.dumps(x,sort_keys=True,ensure_ascii=True,separators=(',',':'))+'\n').encode()
def gz(data):return gzip.compress(data,mtime=0)
def digest(data):return hashlib.sha256(data).hexdigest()
def store(path,buf,check=False):
    if not check and not path.exists():
        with path.open('xb') as stream:stream.write(buf)
    assert path.read_bytes()==buf
def extract():
    files={}
    def bound(path,h):
        assert sha(path)==h
        files[path.relative_to(D).as_posix()]=h
        return str(path)
    assert __debug__
    month=bound(P/'events/2025-01.parquet',MONTH)
    meta=read(bound_json:=R/'roster_verified.json')
    bound(bound_json,MAN)
    root=P/'roster'
    latest=root/read(root/'verified_directory.json')['directory']/'pages_067.parquet'
    assert latest.resolve().parent.parent==root
    last=bound(latest,meta['parts'][latest.name])
    with db(threads=1,limit='420MB') as c:
        def query(sql,params):
            res=c.execute(sql,params)
            fields=[f[0] for f in res.description]
            return [dict(zip(fields,values,strict=True)) for values in res.fetchall()]
        # Small metadata-only window. Retain local row ordinals for rechecking with no row names or payload.
        rows=query("""select page_id,ts::varchar as ts,entity,action,source_row,ns,
               case when entity='revision' then parent=0 end as is_root
          from read_parquet(?) where ts>='2025-01-01' and ts<'2025-02-01' and (
          ((ts between ?::timestamp - interval 300 second and ?::timestamp + interval 300 second
          or ts between ?::timestamp - interval 300 second and ?::timestamp + interval 300 second)
          and (entity='page' or (entity='revision' and parent=0)))
          or (entity='page' and action in ('create-page','create') and
              (page_id between ? and ? or page_id between ? and ? or page_id between ? and ?)))
          order by ts,source_row""",[month,T1,T1,T2,T2,A-10,A+10,DRAFT-10,DRAFT+10,B-10,B+10])
        summary=query("""select min(page_id) lo,max(page_id) hi,count(*) pages
                   from read_parquet(?)""",[last])[0]
        roster=query("""select page_id,ns,is_redirect from read_parquet(?) where
                   page_id between ? and ? or page_id between ? and ? or page_id between ? and ?
                   order by page_id""",[last,A-10,A+10,DRAFT-10,DRAFT+10,B-10,B+10])
    assert summary['lo']<=A-10<DRAFT+10<=summary['hi']<B-10
    assert len(rows)==len({r['source_row'] for r in rows})
    assert len(roster)==len({r['page_id'] for r in roster})
    store(SRC,gz(enc(dict(inputs=files,nearby=rows,roster=roster,last_part=summary))))
    print('contexts',len(rows),len(roster),sha(SRC),flush=True)

def seconds(a,b):
    return int((datetime.fromisoformat(a)-datetime.fromisoformat(b)).total_seconds())

def allocation(rows,pid,stamp):
    """Use local create-page events as an empirical time comparison, never as a global counter."""
    if stamp>=CUT or any(x['ts']>=CUT for x in rows):raise ValueError('post-opening event')
    records=[x for x in rows if x['entity']=='page' and x['action']=='create-page' and x['page_id']]
    same=[x for x in rows if x['ts']==stamp]
    windows={}
    for width in [30,60,300]:
        seq=[x for x in records if abs(seconds(x['ts'],stamp))<=width]
        ids=sorted({x['page_id'] for x in seq})
        windows[width]=dict(rows=len(seq),distinct=len(ids),minimum=ids[0] if ids else None,
            maximum=ids[-1] if ids else None,within_range=bool(ids and ids[0]<=pid<=ids[-1]))
    neighbors={}
    for offset in (-1,0,1):
        neighbors[offset]=sorted(seconds(x['ts'],stamp) for x in records if x['page_id']==pid+offset)
    return dict(page_id=pid,stamp=stamp,create_page_windows_seconds=windows,adjacent_id_delta_seconds=neighbors,
        same_second=dict(creation_events=sum(e['entity']=='page' and e['action']=='create' for e in same),
             creation_logs=sum(e['entity']=='page' and e['action']=='create-page' for e in same),
             root_revisions=sum(e['entity']=='revision' and bool(e['is_root']) for e in same),
             deletions=sum(e['entity']=='page' and e['action']=='delete' for e in same),
             other_creations=sum(e['entity']=='page' and e['action']=='create-page' and e['page_id']!=pid for e in same)))

def chain(rows,pid,stamp):
    own=[r for r in rows if r['page_id']==pid]
    if not own or any(r['ts']>=CUT for r in rows):raise ValueError('not a pre-opening chain')
    births=[e for e in own if e['entity']=='page' and e['action']=='create']
    if len(births)!=1 or births[0]['ts']!=stamp:raise ValueError('unexpected creation')
    revisions=[e for e in own if e['entity']=='revision']
    if not revisions or len(revisions)!=len({e['rev'] for e in revisions}):raise ValueError('revision unavailable')
    if any(e['ns']!=0 or e['title']!=births[0]['title'] for e in own):raise ValueError('title or namespace')
    children={r['parent']:r for r in revisions}
    if len(children)!=len(revisions) or 0 not in children:raise ValueError('unlinked or branching chain')
    node=0;result=[]
    while node in children:
        r=children.pop(node)
        if r['ts']<(result[-1]['ts'] if result else stamp):raise ValueError('order')
        result.append(r)
        node=r['rev']
    if result[0]['ts']!=stamp or children:raise ValueError('detached')
    return result

def relations(sheet,pid,target):
    labels={v['title'] for v in target}
    revs={v['rev'] for v in target}
    events=sheet['events'];roster=sheet['roster']
    return dict(same_title_other_ids_main=len({r['page_id'] for r in events
                      if r['page_id']!=pid and r['ns']==0 and r['title'] in labels}),
        other_revision_owners=len({r['page_id'] for r in events if r['page_id']!=pid and r['rev'] in revs}),
        other_children=sum(r['page_id']!=pid and r['parent'] in revs for r in events),
        same_title_main_roster=sum(e['ns']==0 and e.get('title') in labels for e in roster),
        target_on_roster=sum(e['page_id']==pid for e in roster),
        head_on_roster=[dict(page_id=r['page_id'],ns=r['ns'],is_redirect=r['is_redirect'],
              size_equal=r['nbytes']==target[-1]['nbytes'],has_title=r['title'] is not None)
           for r in roster if r['rev']==target[-1]['rev']])

def log_state(logs,stamp):
    # Use only time, public action type and a linkage-present flag. Never infer an obscured row's parties.
    seq=[r for r in logs if r['at_utc']==stamp]
    return dict(actions=Counter(r['kind']+'/'+r['op'] for r in seq),
        unlinked_move_count=sum(r['kind']=='move' and not r['src'] and not r['dst'] and not r['associated'] for r in seq),
        inferred_link=False)

def pre_opening(rows,raw,logs):
    assert all(r['ts']<CUT for r in raw['events'])
    evidence={}
    for p,ts,head in [(A,T1,1271811052),(B,T2,1272522595)]:
        seq=chain(raw['events'],p,ts)
        assert seq[-1]['rev']==head
        same=[x for x in raw['events'] if x['ts']==ts and x['entity']=='page' and x['action']=='create-page']
        draft=[x for x in same if x['ns']==118 and x['title']==seq[0]['title'] and x['page_id']==DRAFT]
        scope=allocation(rows,p,ts)
        own=[r for r in raw['events'] if r['page_id']==p]
        evidence[p]=dict(local_context=scope,head=head,first_rev=seq[0]['rev'],last_time=seq[-1]['ts'],
             unique_chain_length=len(seq),same_id_create_page=sum(r['entity']=='page' and r['action']=='create-page' for r in own),
             same_second_same_name_draft=len(draft),january=relations(raw,p,seq),
             simultaneous_actions=log_state(logs,ts),opening_owner_confirmed=False,role_confirmed=False)
    assert evidence[B]['same_second_same_name_draft']==1 and evidence[A]['same_second_same_name_draft']==0
    assert not evidence[A]['same_id_create_page'] and not evidence[B]['same_id_create_page']
    evidence[DRAFT]=dict(local_context=allocation(rows,DRAFT,T2),
         same_id_revisions=sum(r['entity']=='revision' and r['page_id']==DRAFT for r in raw['events']),
         same_second_main_revision_other_id=B,opening_owner_confirmed=False,role_confirmed=False)
    return evidence

def audit(check):
    assert __debug__
    assert sha(SRC)=='0ddfdf98352c254dcd7df256b27af18f3d7aba811f5a16e857d1e1250ea263d9'
    assert sha(PART)==ROLE and sha(R/'visibility30.json')==VIS and sha(R/'moves27.json')==LOG
    projection=json.loads(gzip.decompress(SRC.read_bytes()))
    data=json.loads(gzip.decompress(PART.read_bytes()))
    assert data['jan']['event_source']==MONTH and data['feb']['manifest']==MAN
    assert {A,B,DRAFT}<=set(data['config']['ids'])
    assert data['config']['window']==['2025-01-01 00:00:00','2025-02-01 00:00:00','2025-03-01 00:00:00']
    logs=P/'moves27/log.jsonl.gz'
    assert sha(logs)==read(R/'moves27.json')['sha256']
    with gzip.open(logs,'rb') as src:
        minimal=[r for r in map(json.loads,src) if r['at_utc'] in (T1,T2)]
    pre=pre_opening(projection['nearby'],data['jan'],minimal)
    vis=HERE/'public_recheck30/visibility30.jsonl.gz'
    assert sha(vis)==read(R/'visibility30.json')['details_sha256']
    with gzip.open(vis,'rb') as f:answers={r['page_id']:r for r in map(json.loads,f) if r['page_id'] in (A,B)}
    post={}
    for p,ts in ((A,T1),(B,T2)):
        seq=chain(data['jan']['events'],p,ts)
        assert answers[p]['rev']==seq[-1]['rev']
        post[p]=dict(anonymous_revision_status=answers[p]['public_result'],february=relations(data['feb'],p,seq),
                     later_events_on_id=sum(r['page_id']==p for r in data['feb']['events']),
                     used_for_selection=False)
    post[DRAFT]=dict(later_events_on_id=sum(e['page_id']==DRAFT for e in data['feb']['events']),
                     seen_in_roster=any(e['page_id']==DRAFT for e in projection['roster']),used_for_selection=False)
    assert len(post[B]['february']['head_on_roster'])==1
    row=post[B]['february']['head_on_roster'][0]
    assert row['page_id']==DRAFT and row['ns']==118 and row['size_equal']
    assert not post[A]['february']['head_on_roster']
    observations=[dict(page_id=p,pre_opening=pre[p],post_only=post[p]) for p in (A,B,DRAFT)]
    payload=gz(b''.join(enc(v) for v in observations))
    doc=dict(script=sha(D/'exception30.py'),context_sha256=sha(SRC),details_sha256=digest(payload),
        role_source_sha256=ROLE,visibility_report=VIS,log_report=LOG,opening_exclusive_utc=CUT,
        fixed_missing_targets=2,distinct_context_ids=3,pre_opening=pre,post_only=post,
        february_final_roster_part_diagnostic=projection['last_part'],changed_candidates=False,draw_allowed=False,
        recovered_texts=0,integrated=False,eligibility_changed=False,
        limits=[
         'Three IDs only. The draft is a related page, not a third missing target. All three identities remain held.',
         'Only observed create-page events bracket numbering. ID order is not guaranteed and no absent ID is inferred.',
         'Creation timestamps and event attribution may be retrospective. The draft bears the same revision in a later roster, '
         'but neither a merge nor a change of ownership nor the exact opening namespace can be inferred from that alone.',
         'No name, text or hidden log component exported. Same-second events are not attributed without a directly linked ID.',
         'Public badrevids does not prove deletion. No post-opening observation is used to assign membership. '
         'Exact-name competition is assessed on projected main-namespace names only.'])
    store(DETAIL,payload,check);store(OUT,enc(doc),check)
    print(sha(OUT),sha(DETAIL),flush=True)
    for p in [A,B,DRAFT]:
        print(p,pre[p]['local_context']['create_page_windows_seconds'],post[p])
if __name__=='__main__':
    if sys.argv[1:]==['--extract']:extract()
    elif sys.argv[1:] in ([],['--check']):audit(bool(sys.argv[1:]))
    else:raise ValueError('unknown mode')
