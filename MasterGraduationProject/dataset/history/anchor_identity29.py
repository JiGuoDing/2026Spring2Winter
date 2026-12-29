"""Reconcile January roster anchors on 792 held IDs. No eligibility decisions."""
import argparse,gzip,hashlib,json
from collections import Counter,defaultdict
from pathlib import Path
D=Path(__file__).resolve().parent
P=D/'private'
R=D/'results'
WORK=P/'tail3108'

def require(condition,message):
    if not condition:raise ValueError(message)

def digest(file):
    with file.open('rb') as src:return hashlib.file_digest(src,'sha256').hexdigest()

def pin(file,pins,expected=None):
    h=digest(file)
    require(expected is None or h==expected,str(file))
    pins[file.relative_to(D).as_posix()]=h
    return file

def read(file,pins,expected=None):
    return json.loads(pin(file,pins,expected).read_bytes())

MAP='8ad244351aa3252ff3bd3615bf84bffa554bba347bf19049a104c511c51ef8e8'
PROJECTION='51488609fd01fe1bd08abc10ba0c9985e5c0f76e818aadde87fb10f20fd27a67'
MOVES='be6f83dd6c7ca8d9b58feb66ac814c684a8dd047ca1c25aa7adfa1eb86ef9700'
DIFF='different_or_absent_december'
SPECIAL='january_not_regular'
START='2024-12-01'
CUT='2025-02-01'
JAN=WORK/'anchor_identity29_jan.jsonl.gz'
DETAIL=WORK/'anchor_identity29.jsonl.gz'
OUT=R/'anchor_identity29.json'

def encode(obj):
    return (json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(',',':'))+'\n').encode()

def pack(rows):
    return gzip.compress(b''.join(encode(r) for r in rows),mtime=0,compresslevel=4)

def put(file,data,check):
    if not file.exists() and not check:
        with file.open('xb') as f:f.write(data)
    require(file.read_bytes()==data,'source bytes changed '+str(file))

def query(c,sql,args):
    result=c.execute(sql,args)
    columns=[r[0] for r in result.description]
    return [dict(zip(columns,row,strict=True)) for row in result.fetchall()]

def unique(rows,key='page_id'):
    mapped={r[key]:r for r in rows}
    require(len(mapped)==len(rows),'repeated '+key)
    return mapped

def select(pins):
    root=read(R/'queue_map29.json',pins,MAP)
    with gzip.open(pin(WORK/'queue_map29.jsonl.gz',pins,root['data_sha256'])) as f:
        allrows=list(map(json.loads,f))
    require(len(unique(allrows))==3869,'scope')
    held=unique([r for r in allrows if r['next_check'] in (DIFF,SPECIAL)])
    require(Counter(r['next_check'] for r in held.values())=={DIFF:516,SPECIAL:276},'selection')
    return root['sources'],held

def match_event(s,e):
    return dict(owner=e['page_id']==s['page_id'],revision=e['rev']==s['rev'],
                timestamp=e['ts']==s['ts'],parent=(e['parent'] or 0)==(s['parent'] or 0),
                length=e['nbytes']==s['nbytes'] if e['nbytes'] is not None else None,
                has_digest=bool(e['digest']))

def extract(c,pins,check):
    sources,held=select(pins)
    selected={p:r for p,r in held.items() if r['next_check']==DIFF}
    info=read(R/'superseded3108.json',pins,PROJECTION)['report']['inputs']['files']
    parts=[str(pin(P/'jan_all'/f'part{int(i):02}.parquet',pins,entry['sha256'])) for i,entry in sorted(info.items())]
    require(len(parts)==27,'parts')
    stubs=unique(query(c,"""select page_id,rev,ts::varchar as ts,parent,nbytes,redirect,wiki,filename
                from read_parquet(?,filename=true) semi join (select unnest(?)::bigint page_id) using(page_id)
                order by page_id""",[parts,sorted(held)]))
    require(selected.keys()<=stubs.keys(),'missing stub')
    months=[str(pin(P/'events'/(m+'.parquet'),pins,sources['partitions/events/'+m+'.parquet'])) for m in ['2024-12','2025-01']]
    revs=sorted(r['jan_rev'] for r in selected.values())
    events=unique(query(c,"""select page_id,rev,ts::varchar as ts,parent,nbytes,content_hash as digest,
                source_row,source_month,title,ns from read_parquet(?)
                semi join (select unnest(?)::bigint rev) using(rev)
                where entity='revision' and action='create' and ts>='2024-12-01' and ts<'2025-02-01'
                order by rev""",[months,revs]),'rev')
    require(len(events)==len(revs)==516,'missing revision')
    for s in stubs.values():
        s['jan_part']=int(Path(s.pop('filename')).stem[-2:])
        s['parent']=s['parent'] or 0
    targets=[]
    for pid,p in sorted(selected.items()):
        s=stubs[pid];e=events[s['rev']]
        require(s['rev']==p['jan_rev'] and s['nbytes']==p['jan_bytes'] and not s['redirect']
                and s['wiki'] and p['jan_ordinary'] and START<=s['ts']<CUT,'January anchor')
        test=match_event(s,e)
        targets.append(dict(**s,title=p['jan_title'],in_fixed=p['in_fixed'],
            expected_digest=e['digest'] if all(test.values()) else None))
    put(JAN,pack(targets),check)
    print('January rows',len(targets),sum(bool(v['expected_digest']) for v in targets),digest(JAN),flush=True)
    return sources,held,stubs,events,months

XML_HASH='2a5dc61998929ac627bbfffee4bf2e79a418dad0cd2229b172562a019970c2ae'
SOURCES=WORK/'anchor_identity29_sources.json.gz'
PREFIX={0:'',1:'Talk:',2:'User:',3:'User_talk:',4:'Wikipedia:',5:'Wikipedia_talk:',6:'File:',
    7:'File_talk:',8:'MediaWiki:',9:'MediaWiki_talk:',10:'Template:',11:'Template_talk:',12:'Help:',
    13:'Help_talk:',14:'Category:',15:'Category_talk:',100:'Portal:',101:'Portal_talk:',118:'Draft:',
    119:'Draft_talk:',828:'Module:',829:'Module_talk:'}
def name(r):
    return PREFIX[r['ns']]+r['title'] if r and r['ns'] in PREFIX and r['title'] else None

def material(c,pins,check,sources,held,stubs,events,months):
    src=read(R/'identity_projection29.json',pins,XML_HASH)
    require(src['source']==MAP and all(sources[k]==v for k,v in src['files'].items()),'projection inputs')
    with gzip.open(pin(WORK/'identity_projection29.json.gz',pins,src['identity_projection29.json.gz'])) as src:
        xml=unique([r for r in json.load(src) if r['page_id'] in held])
    rosters={}
    for key in ['dec01','jan23']:
        root=P/('roster_'+key)
        folder=root/read(root/'verified_directory.json',pins)['directory']
        meta=read(R/key/'roster_verified.json',pins,sources['rosters/'+key+'/roster_verified.json'])
        require(root in folder.resolve().parents and meta['complete'],'roster source')
        paths=[str(pin(folder/k,pins,h)) for k,h in meta['parts'].items()]
        roster=unique(query(c,"""select * from read_parquet(?)
            semi join (select unnest(?)::bigint page_id) using(page_id) order by page_id""",[paths,sorted(held)]))
        rosters[key]=roster
    dec,jan=rosters['dec01'],rosters['jan23']
    for p,t in held.items():
        x=xml.get(p);d=dec.get(p);j=jan[p]
        require((t['dec_rev'],t['jan_rev'],t['jan_title'],t['jan_ns'],t['jan_redirect'],t['jan_bytes'])==
                 (d and d['rev'],j['rev'],j['title'],j['ns'],j['is_redirect'],j['nbytes']),'roster evidence')
        require(t['opening_rev']==(x and x['rev']) and (not x or
                (x['ts']<CUT and all(x[k]==t[k] for k in ('quality','kind','ties')))),'xml mismatch')
    cols="""page_id,entity,action,rev,parent,ts::varchar as ts,title,ns,nbytes,content_hash as digest,
                    source_row,source_month"""
    # Query both declared and observed owner IDs to recover the entire transition.
    ids=sorted(set(held)|{e['page_id'] for e in events.values() if e['page_id']})
    same=query(c,"""select """+cols+""" from read_parquet(?)
        semi join (select unnest(?)::bigint page_id) using(page_id)
        where ts>='2024-12-01' and ts<'2025-02-01'
        order by ts,source_month,source_row""",[months,ids])
    relevant=[e for e in same if e['page_id'] in held]
    revs=sorted({r['rev'] for r in list(jan.values())+list(dec.values())+relevant if r['rev']})
    names=sorted({r['title'] for r in list(jan.values())+list(dec.values())+relevant if r['ns']==0 and r['title']})
    # Retain title conflicts and foreign children even if they concern IDs we did not request.
    additional=query(c,"""select """+cols+""" from read_parquet(?)
        where ts>='2024-12-01' and ts<'2025-02-01' and
        ((ns=0 and title in (select unnest(?)::varchar)) or (entity='revision' and
            (parent in (select unnest(?)::bigint) or rev in (select unnest(?)::bigint))))
        and (page_id is null or page_id not in (select unnest(?)::bigint))
        order by ts,source_month,source_row""",[months,names,revs,revs,ids])
    all_events=sorted(same+additional,key=lambda e:(e['ts'],e['source_month'],e['source_row']))
    require(len(all_events)==len({(e['source_month'],e['source_row']) for e in all_events}),'duplicate event')
    require(all(START<=e['ts']<CUT and e['ts'][:7]==e['source_month'] for e in all_events),'event bounds')
    watched={name(e) for e in list(jan.values())+list(dec.values())+relevant}
    watched.discard(None);refs=set(revs)
    ledger=read(R/'moves27.json',pins,MOVES)
    with gzip.open(pin(P/'moves27/log.jsonl.gz',pins,ledger['sha256'])) as src:
        logs=[v for v in map(json.loads,src) if START<=v['at_utc']<CUT and
            (v['src'] in watched or v['dst'] in watched or v['associated'] in refs)]
    logs.sort(key=lambda r:(r['at_utc'],r['log_id']))
    source=dict(pins=pins,events=all_events,logs=logs,xml=list(xml.values()),dec=list(dec.values()),jan=list(jan.values()),
          stubs=list(stubs.values()))
    put(SOURCES,gzip.compress(encode(source),mtime=0,compresslevel=4),check)
    print('source rows',len(relevant),len(all_events),len(logs),len(stubs),digest(SOURCES),flush=True)
    return source

def complete(c,pins,check,*data):
    source=material(c,pins,check,*data)
    return source

def group(rows,key):
    lookup=defaultdict(list)
    for r in rows:lookup[r[key]].append(r)
    return lookup

def point(r):
    return r['source_month'],r['source_row']

def trace(start,stop,children,owner,earliest,latest):
    """Follow the unique parent edges. Revision order within a second follows edges, not IDs."""
    head=start;seen={start};route=[];clock=earliest
    while stop is None or head!=stop:
        nxt=children.get(head,[])
        if not nxt:
            if stop is not None:return 'disconnected',route
            break
        if len(nxt)>1:return 'branch',route
        e=nxt[0]
        if e['rev'] in seen:return 'cycle',route
        if e['ts']<clock or e['ts']>=latest:return 'time_conflict',route
        if e['action']!='create':return 'unexpected_action',route
        route.append(e)
        head=e['rev'];seen.add(head);clock=e['ts']
    if any(e['page_id']!=owner for e in route):return 'foreign_owner',route
    return ('same_id_path' if route else 'no_change'),route

def comparison(prev,jan):
    if prev is None:return 'no_december_anchor'
    if (prev['ns'],prev['title'])!=(jan['ns'],jan['title']):return 'title_or_space_changed'
    if prev['is_redirect']!=jan['is_redirect']:return 'redirect_flag_changed'
    if prev['rev']!=jan['rev']:return 'other_revision'
    if prev['nbytes']!=jan['nbytes']:return 'length_conflict'
    return 'same_observed_state'

def source_check(x,head):
    if not x:return 'no_annual_record'
    if x['ties']!=1:return 'tied_revisions'
    if x['rev']!=head['rev']:return 'revision_disagrees'
    if x['quality']!='ok' or not x['digest']:return 'body_unavailable'
    if any(x[k]!=head[k] for k in ('page_id','ts','parent')):return 'metadata_differs'
    if not head.get('nbytes') or not head.get('digest'):return 'event_fields_missing'
    if x['nbytes']!=head['nbytes'] or x['digest']!=head['digest']:return 'payload_differs'
    return {'direct':'redirect_directive','qualified':'redirect_directive',
            'no_directive':'ordinary_text'}.get(x['kind'],'uncertain_directive')

def reconstruct(changes,anchor,logs):
    """Only dated, unambiguous logged moves can explain a new observed title."""
    touched=[];location=name(anchor)
    if not changes:return 'no_action',touched
    if any(e['action']!='move' for e in changes):return 'complex_lifecycle',touched
    if not location:return 'anchor_title_absent',touched
    order=Counter(e['ts'] for e in changes)
    for e in changes:
        if e['action']!='move':return 'complex_lifecycle',touched
        if order[e['ts']]!=1:return 'ambiguous_same_second',touched
        dest=name(e)
        candidates=[v for v in logs if v['kind']=='move' and v['at_utc']==e['ts']
                    and v['src']==location and v['dst']==dest]
        if not dest or dest==location or len(candidates)!=1:return 'move_not_linked',touched
        touched.append(candidates[0]['log_id']);location=dest
    return 'linked_move' if touched else 'no_action',touched

def annual_label(early,late,row):
    if not row:return 'absent'
    if row['ties']>1:return 'tie'
    if row['rev']==late:return 'at_target_'+row['quality']
    if row['rev']==early:return 'at_anchor_'+row['quality']
    return 'other_revision_'+row['quality']

def transition(p,dec,jan,x,stub,prevpath,prevstate,month,own,logs,other_claims):
    # These IDs have no observed January 22–31 change. Test December-to-January continuity.
    require(dec and jan['ns']==0 and not jan['is_redirect'] and jan['is_wikitext'] and
            not any(p[k] for k in ('children','lifecycle_events','other_claims','bridge_events',
                                    'revision_collision','title_collision')),'expected quiet anchor')
    aligned=match_event(stub,month)
    require(aligned['timestamp'] and aligned['revision'] and aligned['parent'],'monthly anchor mismatch')
    observations=source_check(x,month)
    if not aligned['owner']:reason='other_monthly_owner'
    elif prevstate!='same_id_path':reason='anchor_chain_'+prevstate
    elif (dec['ns'],dec['title'])!=(jan['ns'],jan['title']):reason='roster_name_changed'
    elif any(name(e)!=name(jan) for e in prevpath):reason='chain_name_differs'
    elif other_claims:reason='other_title_claim'
    elif any(v['at_utc']>='2025-01-22' for v in logs):reason='bridge_log'
    elif not all(aligned.values()):reason='monthly_payload_incomplete'
    elif observations!='ordinary_text':reason='annual_'+observations
    else:reason='matching_transition_and_text'
    witnesses=[v['log_id'] for v in logs if v['kind']=='move' and v['dst']==name(jan)
        and v['associated'] in {t['rev'] for t in prevpath} and v['src'] and
        ((not name(dec) and dec['ns']!=0 and v['src'].startswith(PREFIX[dec['ns']])) or v['src']==name(dec))]
    return dict(review=reason,monthly=point(month),event_fields=aligned,
                linked_move_logs=witnesses,
                roster_jan_title_event_matches=name(month)==name(jan),annual_comparison=observations,
                annual_version=annual_label(dec['rev'],jan['rev'],x))

def later(p,jan,x,stub,children,own,logs,other_claims):
    # Jan table dump completion does not date each row. Actions on Jan 22–23 may bracket the anchor.
    edits=[e for e in own if e['entity']=='revision' and e['ts']>='2025-01-22']
    changes=[e for e in own if e['entity']=='page' and e['ts']>='2025-01-22']
    state,path=trace(jan['rev'],None,children,jan['page_id'],'2025-01-22',CUT)
    moves,log_ids=reconstruct(changes,jan,logs)
    expected=path[-1] if path and state=='same_id_path' else None
    unconnected=[e for e in edits if e['rev']!=jan['rev'] and e['rev'] not in {r['rev'] for r in path}]
    target=expected['rev'] if expected else jan['rev']
    evidence=source_check(x,expected) if expected else 'not_confirmed'
    if state not in ('same_id_path','no_change'):reason='successor_'+state
    elif moves=='complex_lifecycle':reason='lifecycle_review'
    elif moves not in ('no_action','linked_move'):reason=moves
    elif unconnected:reason='additional_bridge_edits'
    elif changes and changes[0]['ts']<='2025-01-23 13:51:21':reason='action_near_anchor'
    elif p['revision_collision'] or (jan['ns']==0 and p['title_collision']):reason='candidate_collision'
    elif other_claims:reason='title_competition'
    elif any(v['at_utc']>='2025-01-22' and v['log_id'] not in log_ids for v in logs):reason='other_bridge_log'
    elif not expected:reason='no_linked_ending_edit'
    elif changes and expected['ts']<=changes[-1]['ts']:reason='last_action_after_or_with_revision'
    elif not changes and jan['ns']!=0:
        reason='nonmain_followup' if all(e['ns']==jan['ns'] for e in path) else 'space_change_without_link'
    elif name(expected)!=(name(changes[-1]) if changes else name(jan)):reason='head_name_differs'
    elif not changes and any(name(e)!=name(jan) for e in path):reason='path_name_differs'
    elif expected['ns']!=0:reason='non_main_head'
    elif evidence=='ordinary_text':reason='linked_ordinary_text'
    elif evidence=='redirect_directive':reason='linked_redirect_directive'
    else:reason='annual_'+evidence
    if (evidence=='uncertain_directive' and stub and stub['rev']==expected['rev'] and stub['redirect'] and stub['wiki']
            and all(stub[k]==expected[k] for k in ('page_id','ts','parent','nbytes'))):
        stub_role='redirect_at_same_revision'
    else:stub_role='not_corroborated_by_same_version_stub'
    return dict(review=reason,successor_state=state,successors=[point(r) for r in path],
        terminal_stub_check=stub_role,
        matched_log_ids=log_ids,move_check=moves,other_edits=[point(r) for r in unconnected],
        annual_comparison=evidence,annual_version=annual_label(jan['rev'],target,x),
        proposed_revision=expected['rev'] if expected else None)


def analyze(source,held):
    jan,dec,xml,stubs=[unique(source[k]) for k in ('jan','dec','xml','stubs')]
    require(jan.keys()==held.keys(),'January set')
    events=source['events'];loc=group(events,'page_id')
    edits=[e for e in events if e['entity']=='revision']
    by_rev=group(edits,'rev');children=group(edits,'parent')
    by_title=group([e for e in events if e['ns']==0],'title')
    with gzip.open(WORK/'queue_map29.jsonl.gz','rb') as f:
        all_targets=[u for u in map(json.loads,f) if u['jan_rev']]
    other_heads=group(all_targets,'jan_rev')
    output=[]
    for pid,r in sorted(held.items()):
        d=dec.get(pid);j=jan[pid];own=loc[pid];x=xml.get(pid);s=stubs.get(pid)
        require(len(own)==r['observed_events'] and len(children[j['rev']])==r['children'],'page evidence')
        watched={name(e) for e in own+[j,d]};watched.discard(None)
        refs={v['rev'] for v in own+[d,j] if v and v['rev']}
        logs=[v for v in source['logs'] if v['src'] in watched or v['dst'] in watched or v['associated'] in refs]
        claims=[v for k in sorted(watched) for v in by_title.get(k,[]) if v['page_id']!=pid]
        if j['ns']==0:
            require(len([e for e in by_title[j['title']] if e['page_id']!=pid])==r['other_claims'],'title count')
        if d:
            prior,trail=trace(d['rev'],j['rev'],children,pid,START,'2025-01-23 13:51:22')
        else:prior,trail='no_december_anchor',[]
        if r['next_check']==DIFF:
            e,=by_rev[j['rev']]
            note=transition(r,d,j,x,s,trail,prior,e,own,logs,claims)
            require(not any(e['ts']>='2025-01-22' for e in own),'bridge')
        else:
            note=later(r,j,x,s,children,own,logs,claims)
            note['other_queue_anchors']=[dict(parent=e['parent'],child=e['rev'],owner=k['page_id'],
                owner_queue=k['next_check'],evidence=point(e)) for e in own if e['entity']=='revision'
                for k in other_heads.get(e['parent'],[]) if k['page_id']!=pid]
            note['bridge_actions']=sorted({e['action'] for e in own if e['entity']=='page' and e['ts']>='2025-01-22'})
            note['other_space_both']=j['ns']!=0 and d is not None and d['ns']==j['ns']
            note['anchor_title_observed']=j['title'] is not None
        output.append(dict(page_id=pid,next_check=r['next_check'],in_fixed=r['in_fixed'],
               jan_rev=j['rev'],dec_rev=d and d['rev'],comparison=comparison(d,j),anchor_path=prior,
               dec_to_jan=[point(e) for e in trail],jan_ns=j['ns'],jan_redirect=j['is_redirect'],
               jan_stub='match' if s and s['rev']==j['rev'] and s['nbytes']==j['nbytes']
                and s['redirect']==j['is_redirect'] else ('different_snapshot_fields' if s else 'absent'),
               log_ids=[e['log_id'] for e in logs],other_title_claims=[point(e) for e in claims],
               actions=[point(e) for e in own if e['entity']=='page'],opening_rev=r['opening_rev'],
               **note))
    return output

def count(rows,key):return Counter(r[key] for r in rows)
def report(source,check):
    _,held=select({})
    rows=analyze(source,held)
    require(len(rows)==len(unique(rows))==792 and count(rows,'next_check')=={DIFF:516,SPECIAL:276},'coverage')
    note={}
    for typ in [DIFF,SPECIAL]:
        part=[r for r in rows if r['next_check']==typ]
        fields=['comparison','anchor_path','jan_stub','review','annual_comparison','annual_version']
        if typ==SPECIAL:fields+=['move_check','successor_state']
        note[typ]=dict(targets=len(part),in_fixed=sum(r['in_fixed'] for r in part),
                       fixed_review=count([r for r in part if r['in_fixed']],'review'),
                       **{k:count(part,k) for k in fields})
        if typ==DIFF:
            note[typ]['month_checks']={k:Counter('missing' if r['event_fields'][k] is None else
                'match' if r['event_fields'][k] else 'not_supported' for r in part) for k in part[0]['event_fields']}
            note[typ]['linked_move_witnesses']=sum(bool(r['linked_move_logs']) for r in part)
            note[typ]['same_id_complete_event_fields']=sum(all(r['event_fields'].values()) for r in part)
            note[typ]['missing_both_payload_fields']=sum(r['event_fields']['length'] is None and
                   not r['event_fields']['has_digest'] for r in part)
        else:
            note[typ]['main_redirect']=sum(r['jan_ns']==0 and r['jan_redirect'] for r in part)
            note[typ]['other_space']=sum(r['jan_ns']!=0 for r in part)
            note[typ]['nonmain_both']=sum(r['other_space_both'] for r in part)
            note[typ]['title_absent']=sum(not r['anchor_title_observed'] for r in part)
            note[typ]['uncertain_redirect_stub']=count([r for r in part if r['annual_comparison']=='uncertain_directive'],'terminal_stub_check')
            note[typ]['child_of_other_queue_head']=count([r for r in part if r['other_queue_anchors']],'review')
            note[typ]['other_queue_references']=Counter(k['owner_queue'] for r in part for k in r['other_queue_anchors'])
            note[typ]['reviews_by_role']={role:count([r for r in part if (r['jan_ns']==0)==main],'review')
                for main,role in [(True,'main_redirect'),(False,'other_space')]}
    targets=unique(list(map(json.loads,gzip.open(JAN,'rb'))))
    require(targets.keys()=={r['page_id'] for r in rows if r['next_check']==DIFF},'January target set')
    put(DETAIL,pack(rows),check)
    doc=dict(script=digest(D/'anchor_identity29.py'),queue=MAP,projection=XML_HASH,jan_sha256=digest(JAN),
             source_sha256=digest(REMOTE),source_path=REMOTE.relative_to(D).as_posix(),
             details_sha256=digest(DETAIL),groups=note,targets=len(rows),
             in_fixed=sum(r['in_fixed'] for r in rows),opening_exclusive_utc=CUT,
             draw_allowed=False,used_after_opening_events=False,integrated=False,eligibility_changed=False,
             limitations=[
             'December and January roster export footers give outer times only. Dates for individual observations are unknown.',
             'The revision event index is a retrospective reconstruction. A foreign owner attribution can reflect later edits or moves.',
             'Projected roster titles outside mainspace are absent. A known namespace does not reveal a title. January XML and page table captures need not be simultaneous.',
             'A parent link into another held ID is flagged for separate review. No ownership or traffic is reassigned.',
             'Logs and parent edges are corroboration on the checked names and revisions only. Neither an absent annual body nor a redirect marker establishes lifetime.',
             'No promotion follows from the diagnostic. All 792 pages remain in the separate review queue.'])
    put(OUT,encode(doc),check)
    print(digest(OUT),flush=True)
    for typ,stats in note.items():print(typ,stats['review'],flush=True)

REMOTE=WORK/'anchor_identity29_gpu04.json.gz'
REMOTE_SHA='aca5b12423e5944225b53e09517b4580e53beb7b0da8a66985f67a5015380636'
REMOTE_SQL=r"""
sys.path.insert(0,'runtime/python313')
import duckdb
for name,h in args['pins'].items():
    assert digest(root/name)==h,name
db=duckdb.connect(config={'threads':2,'memory_limit':'5GB','temp_directory':''})
q=db.execute
def collect(table,order):
    cur=q('select * from '+table+' order by '+order)
    cols=[e[0] for e in cur.description]
    return [dict(zip(cols,row)) for row in cur.fetchall()]
q('create temp table ids as select unnest(?)::bigint page_id',[args['ids']])
assert q('select count(*) from ids').fetchone()==(792,)
for k,alias in [('dec01','d'),('jan23','j')]:
    f=root/'rosters'/k
    meta=json.loads((f/'roster_verified.json').read_bytes())
    assert meta['complete']
    names=[]
    for path,h in meta['parts'].items():
        assert digest(f/path)==h
        names.append(str(f/path))
    q('create temp table '+alias+' as from read_parquet(?) semi join ids using(page_id)',[names])
q('''create temp table s as select page_id,rev,ts::varchar as ts,parent,nbytes,redirect,wiki,
    regexp_extract(filename,'part([0-9]+).parquet',1)::integer as jan_part
    from read_parquet(?,filename=true) semi join ids using(page_id)''',[args['stubparts']])
q('''create temp table z as select page_id,entity,action,rev,parent,ts::varchar as ts,title,ns,nbytes,
      content_hash as digest,source_row,source_month from read_parquet(['partitions/events/2024-12.parquet','partitions/events/2025-01.parquet'])
      where ts>='2024-12-01' and ts<'2025-02-01';
    create temp table own as from z semi join ids using(page_id)''')
q('''create temp table altids as select page_id from z where entity='revision' and action='create'
       and rev in (select j.rev from j semi join (select unnest(?)::bigint page_id) g using(page_id))''',[args['differ']])
q('''create temp table revs as select rev from own where rev<>0 union select rev from d union select rev from j;
    create temp table titles as select title from own where ns=0 union select title from d where ns=0 union select title from j where ns=0;
    create temp table result as from z where page_id in (select * from ids) or page_id in (select * from altids)
      or (ns=0 and title in (select * from titles)) or (entity='revision' and
            (parent in (select * from revs) or rev in (select * from revs)))''')
print(json.dumps(dict(dec=collect('d','page_id'),jan=collect('j','page_id'),stubs=collect('s','page_id'),
    events=collect('result','ts,source_month,source_row')),separators=(',',':')))
"""

def gpu04(check):
    from tail_frame_store29 import execute
    pins={}
    src,held=select(pins)
    refs={name:h for name,h in src.items() if name.startswith(('rosters/','partitions/events/'))}
    require(len(refs)==4,'source tables')
    proof=read(R/'superseded3108.json',pins,PROJECTION)['report']['inputs']['files']
    partitions={f'stubmain/part{int(i):02}.parquet':v['sha256'] for i,v in proof.items()}
    require(len(partitions)==27,'stub parts')
    refs.update(partitions)
    args=dict(pins=refs,ids=sorted(held),differ=sorted(p for p,r in held.items() if r['next_check']==DIFF),
              stubparts=sorted(partitions))
    data=execute('gpu04',REMOTE_SQL,args)
    dec,jan,stubs=[unique(data[k]) for k in ('dec','jan','stubs')]
    meta=read(R/'identity_projection29.json',pins,XML_HASH)
    require(meta['source']==MAP and all(src[k]==v for k,v in meta['files'].items()),'projections')
    filename='identity_projection29.json.gz'
    with gzip.open(pin(WORK/filename,pins,meta[filename])) as f:
        xml=unique([r for r in json.load(f) if r['page_id'] in held])
    relevant=[e for e in data['events'] if e['page_id'] in held]
    require(all(START<=e['ts']<CUT and e['ts'][:7]==e['source_month'] for e in data['events']),'scope')
    require(len(data['events'])==len(set(map(point,data['events']))),'non-unique event')
    watched={name(e) for e in data['jan']+data['dec']+relevant}
    watched.discard(None)
    revs={r['rev'] for r in data['jan']+data['dec']+relevant if r['rev']}
    ledger=read(R/'moves27.json',pins,MOVES)
    with gzip.open(pin(P/'moves27/log.jsonl.gz',pins,ledger['sha256'])) as f:
        logs=[v for v in map(json.loads,f) if START<=v['at_utc']<CUT and
              (v['src'] in watched or v['dst'] in watched or v['associated'] in revs)]
    logs.sort(key=lambda v:(v['at_utc'],v['log_id']))
    for pid,r in held.items():
        d=dec.get(pid);j=jan[pid];x=xml.get(pid)
        require((r['dec_rev'],r['jan_rev'],r['jan_title'],r['jan_ns'],r['jan_redirect'],r['jan_bytes'])==
                 (d and d['rev'],j['rev'],j['title'],j['ns'],j['is_redirect'],j['nbytes']),'anchors')
        require(r['opening_rev']==(x and x['rev']) and (not x or
                (x['ts']<CUT and all(x[k]==r[k] for k in ('quality','kind','ties')))),'xml')
    for s in data['stubs']:s['parent']=s['parent'] or 0
    require(digest(JAN)=='dca451dcfe3706f4ea2febbc3611acda1da7e3abea1a0af2db139bda956df84e','target file')
    for t in map(json.loads,gzip.open(JAN,'rb')):
        require(all(t[k]==v for k,v in stubs[t['page_id']].items()),'stub match')
    data.update(pins=pins,gpu04=refs,xml=list(xml.values()),logs=logs)
    put(REMOTE,gzip.compress(encode(data),mtime=0,compresslevel=4),check)
    print('remote',digest(REMOTE),len(data['events']),len(logs),flush=True)
    return data

def run():
    a=argparse.ArgumentParser()
    a.add_argument('--check',action='store_true')
    g=a.add_mutually_exclusive_group()
    g.add_argument('--targets',action='store_true',help='Only recreate or verify the 516 January target rows from local data.')
    g.add_argument('--gpu04',action='store_true',help='Recreate or verify source subset via one read-only SSH session.')
    g.add_argument('--local',action='store_true',help='Rebuild a local source subset and compare all identity checks with gpu04.')
    args=a.parse_args()
    pins={}
    if args.targets or args.local:
        from tail_january import duckdb
        with duckdb.connect(config={'threads':2,'memory_limit':'1200MB','temp_directory':''}) as c:
            data=extract(c,pins,args.check)
            if args.targets:return
            local=complete(c,pins,args.check,*data)
    if args.gpu04:gpu04(args.check)
    require(digest(JAN)=='dca451dcfe3706f4ea2febbc3611acda1da7e3abea1a0af2db139bda956df84e','target file')
    require(digest(REMOTE)==REMOTE_SHA,'source digest')
    source=json.loads(gzip.decompress(REMOTE.read_bytes()))
    require(source['pins']['results/queue_map29.json']==MAP and source['pins']['results/identity_projection29.json']==XML_HASH,
            'projection binding')
    if args.local:
        held=select({})[1]
        require(analyze(source,held)==analyze(local,held),'local and remote data disagree')
    report(source,args.check)

if __name__=='__main__':run()
