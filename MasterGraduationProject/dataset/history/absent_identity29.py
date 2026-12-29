"""Evidence for 1,089 IDs absent from the January roster. Never promote or remove a page."""
import sys, json, gzip, hashlib
from collections import Counter,defaultdict
from base import P,D,R,sha,db,now

START='2024-12-01'
STOP='2025-02-01'
JAN_FOOTER='2025-01-23 13:51:21'
PIN='8ad244351aa3252ff3bd3615bf84bffa554bba347bf19049a104c511c51ef8e8'
LOG_PIN='be6f83dd6c7ca8d9b58feb66ac814c684a8dd047ca1c25aa7adfa1eb86ef9700'
HOME=P/'tail3108'
QUEUE=HOME/'queue_map29.jsonl.gz'
OUT=R/'absent_identity29.json'
RAW=HOME/'absent_identity29_sources.json.gz'
DETAIL=HOME/'absent_identity29.jsonl.gz'
PROJ=HOME/'absent_identity29_projection.json.gz'
NAMES={0:'',1:'Talk:',2:'User:',3:'User_talk:',4:'Wikipedia:',5:'Wikipedia_talk:',6:'File:',7:'File_talk:',
       8:'MediaWiki:',9:'MediaWiki_talk:',10:'Template:',11:'Template_talk:',12:'Help:',13:'Help_talk:',
       14:'Category:',15:'Category_talk:',100:'Portal:',101:'Portal_talk:',118:'Draft:',119:'Draft_talk:',
       828:'Module:',829:'Module_talk:'}

def read(file):return json.loads(file.read_bytes())
def encode(x):return (json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'))+'\n').encode()
def gzipdata(raw):return gzip.compress(raw,compresslevel=4,mtime=0)
def store(path,data,check=False):
    if not check and not path.exists():
        with path.open('xb') as out:out.write(data)
    assert path.read_bytes()==data,path
def full(e):
    if e['ns'] not in NAMES or not e['title']:return None
    return NAMES[e['ns']]+e['title'].replace(' ','_')
def queue():
    assert __debug__ and sha(R/'queue_map29.json')==PIN
    assert sha(QUEUE)==read(R/'queue_map29.json')['data_sha256']
    with gzip.open(QUEUE,'rb') as stream:
        pool=[r for r in map(json.loads,stream) if r['next_check']=='missing_january_roster']
    by={r['page_id']:r for r in pool}
    assert len(by)==len(pool)==1089 and sum(r['in_fixed'] for r in pool)==999
    assert all(r['jan_rev'] is None and r['jan_ns'] is None for r in pool)
    return by

def extract():
    by=queue()
    sources=read(R/'queue_map29.json')['sources']
    pins={}
    def require(path,val):
        assert sha(path)==val,path
        pins[path.relative_to(D).as_posix()]=val
        return str(path)
    files=[require(P/'events'/(m+'.parquet'),sources['partitions/events/'+m+'.parquet']) for m in ('2024-12','2025-01')]
    with db(threads=1,limit='720MB') as c:
        q=c.execute
        def records(sql,params):
            cur=q(sql,params);cols=[v[0] for v in cur.description]
            return [dict(zip(cols,r,strict=True)) for r in cur.fetchall()]
        q('create temp table wanted as select unnest(?)::bigint as page_id',[sorted(by)])
        q("""create temp table own as select page_id,entity,action,ts,ns,title,rev,parent,nbytes,content_hash,source_month,source_row
            from read_parquet(?) semi join wanted using(page_id) where ts>='2024-12-01' and ts<'2025-02-01'""",[files])
        assert q('select count(distinct page_id) from own').fetchone()==(1089,)
        q('create temp table labels as select distinct ns,title from own where ns is not null and title is not null')
        q('create temp table versions as select distinct rev from own where entity=\'revision\' and rev>0')
        # Include same-title claims and events on competing IDs attached to a revision on the focal IDs.
        rows=records("""select page_id,entity,action,ts::varchar as ts,ns,title,rev,parent,nbytes,content_hash,source_month,source_row
            from read_parquet(?) e where ts>='2024-12-01' and ts<'2025-02-01' and (
               page_id in (from wanted) or (ns,title) in (select (ns,title) from labels) or
               (entity='revision' and (rev in (from versions) or parent in (from versions))))
             order by ts,source_month,source_row""",[files])
        assert len(rows)==len({(e['source_month'],e['source_row']) for e in rows})
        count=Counter(r['page_id'] for r in rows)
        assert all(count[k]==p['observed_events'] for k,p in by.items())
        print(now(),'events',len(rows),flush=True)
        rosters={}
        for key in ('dec01','jan23'):
            m=read(require_path:=R/key/'roster_verified.json')
            require(require_path,sources['rosters/'+key+'/roster_verified.json'])
            root=P/('roster_'+key)
            folder=root/read(root/'verified_directory.json')['directory']
            assert m['complete'] and folder.resolve().parent==root
            if key=='jan23':assert m['dump_footer'].endswith(JAN_FOOTER)
            parts=[require(folder/name,h) for name,h in sorted(m['parts'].items())]
            rosters[key]=records("""select page_id,ns,title,is_wikitext,is_redirect,nbytes,rev from read_parquet(?)
               where page_id in (from wanted) or (ns,title) in (select (ns,title) from labels) or rev in (from versions)
               order by page_id""",[parts])
            subset={m['page_id']:m['rev'] for m in rosters[key] if m['page_id'] in by}
            assert subset==({p:t['dec_rev'] for p,t in by.items() if t['dec_rev'] is not None} if key=='dec01' else {})
            print(now(),key,len(rosters[key]),flush=True)
    titles={full(e) for e in rows if e['page_id'] in by};titles.discard(None)
    revs={e['rev'] for e in rows if e['page_id'] in by and e['entity']=='revision' and e['rev']}
    require(R/'moves27.json',LOG_PIN)
    logs=[]
    with gzip.open(require(P/'moves27/log.jsonl.gz',read(R/'moves27.json')['sha256']),'rb') as f:
        for r in map(json.loads,f):
            if START<=r['at_utc']<STOP and (r['src'] in titles or r['dst'] in titles or r['associated'] in revs):logs.append(r)
    assert len(logs)==len({r['log_id'] for r in logs})
    sources=dict(queue=PIN,pins=pins,events=rows,logs=logs,rosters=rosters)
    store(RAW,gzipdata(encode(sources)))
    print(now(),len(logs),sha(RAW))

def traced(revisions):
    if not revisions:return 'no_edits',[]
    seen=set();edges=defaultdict(list)
    for r in revisions:
        if not r['rev'] or r['parent'] is None:return 'missing_link',[]
        if r['rev'] in seen:return 'duplicate',[]
        edges[r['parent']].append(r)
        seen.add(r['rev'])
    if len(edges[0])>1:return 'multiple_roots',[]
    if any(len(v)>1 for v in edges.values()):return 'branching',[]
    if not edges[0]:return 'no_root_in_window',[]
    path=[];node=0
    while node in edges:
        r=edges.pop(node)[0]
        if path and r['ts']<path[-1]['ts']:return 'clock',[]
        path.append(r);node=r['rev']
    if edges:return 'detached',[]
    return 'single_root_chain',path

def xml_match(x,edits):
    if not x:return 'no_annual_head'
    if x['ties']!=1:return 'annual_tie'
    if x['quality']!='ok' or not x['digest'] or x['nbytes']<=0:return 'annual_unreadable'
    matches=[e for e in edits if e['rev']==x['rev']]
    if not matches:return 'not_in_dec_jan_revisions'
    if len(matches)!=1:return 'ambiguous_revision'
    r=matches[0]
    if not r['content_hash'] or r['nbytes'] is None:return 'incomplete_event'
    if (any(x[k]!=r[k] for k in ('page_id','ts','parent','nbytes')) or
        int(x['digest'],36)!=int(r['content_hash'],36)):return 'metadata_conflict'
    if x['ts']<max(e['ts'] for e in edits):return 'later_revision_observed'
    return 'matching_revision'

def birth(own,chain):
    if not chain:return 'no_root_chain'
    first=chain[0]
    creates=[r for r in own if r['entity']=='page' and r['action']=='create']
    posts=[r for r in own if r['entity']=='page' and r['action']=='create-page']
    if len(creates)!=1 or len(posts)!=1:return 'no_unique_creation_pair'
    if creates[0]['ts']!=posts[0]['ts'] or posts[0]['ts']!=first['ts']:return 'creation_time_differs'
    if not full(first) or full(first)!=full(creates[0]) or full(first)!=full(posts[0]):return 'creation_name_differs'
    if first['ts']<=JAN_FOOTER:return 'paired_at_or_before_footer'
    return 'paired_after_footer'

def coincidence(own,peers,logs):
    if len(own)!=1 or own[0]['entity']!='page' or own[0]['action']!='create':return None
    r=own[0];stamp=r['ts'];title=full(r)
    if not title:return 'unmapped_namespace'
    deletion=[e for e in peers if e['page_id'] is not None and e['page_id']!=r['page_id'] and
        e['action']=='delete' and e['entity']=='page' and full(e)==title and e['ts']==stamp]
    if len(deletion)==1 and sum(l['at_utc']==stamp and l['src']==title and l['kind']==l['op']=='delete'
        for l in logs)==1:return 'other_id_deletion_and_log'
    moves=[l for l in logs if l['at_utc']==stamp and l['src']==title and l['kind']=='move']
    if len(moves)==1 and moves[0]['no_redirect']==1:return 'move_leaving_no_redirect'
    if len(moves)==1 and moves[0]['no_redirect']==0:return 'move_without_suppression_flag'
    return 'no_clear_pair'

def organize(raw,by):
    own=defaultdict(list);names=defaultdict(list);revs=defaultdict(list)
    for e in raw['events']:
        assert START<=e['ts']<STOP
        own[e['page_id']].append(e)
        if full(e):names[full(e)].append(e)
        if e['entity']=='revision':
            for ref in (e['rev'],e['parent']):
                if ref:revs[ref].append(e)
    by_log=defaultdict(list);by_assoc=defaultdict(list)
    for r in raw['logs']:
        assert START<=r['at_utc']<STOP
        for label in (r['src'],r['dst']):
            if label:by_log[label].append(r)
        if r['associated']:by_assoc[r['associated']].append(r)
    jr=defaultdict(list);jv=defaultdict(list)
    dr=defaultdict(list);dv=defaultdict(list)
    for m in raw['rosters'].get('dec01',[]):
        if full(m):dr[full(m)].append(m)
        if m['rev']:dv[m['rev']].append(m)
    for m in raw['rosters']['jan23']:
        assert m['page_id'] not in by
        if full(m):jr[full(m)].append(m)
        if m['rev']:jv[m['rev']].append(m)
    for p in sorted(by):
        src=own[p];labels={full(e) for e in src};labels.discard(None)
        assert len(src)==by[p]['observed_events']
        edits=[e for e in src if e['entity']=='revision']
        version_ids={e['rev'] for e in edits if e['rev']}
        claims=[e for label in sorted(labels) for e in names[label] if e['page_id']!=p]
        others={e['page_id'] for r in version_ids for e in revs[r] if e['page_id']!=p}
        january={r['page_id'] for n in labels for r in jr[n]}
        earlier_owners={r['page_id'] for k in version_ids for r in jv[k]}
        december={r['page_id'] for n in labels for r in dr[n] if r['page_id']!=p}
        dec_owners={r['page_id'] for k in version_ids for r in dv[k] if r['page_id']!=p}
        actions={r['log_id']:r for n in labels for r in by_log[n]}
        actions.update({r['log_id']:r for k in version_ids for r in by_assoc[k]})
        yield p,src,edits,claims,others,january,earlier_owners,december,dec_owners,[actions[k] for k in sorted(actions)]

def analyze(raw,by,x):
    result=[]
    for p,own,edits,peers,others,jan,other_jan,dec,other_dec,logs in organize(raw,by):
        orig=by[p];head=x.get(p)
        assert (head['rev'] if head else None)==orig['opening_rev']
        if head:
            assert head['ts']<STOP and head['page_id']==p
            assert all(head[k]==orig[k] for k in ('kind','quality','ties'))
        chain_tag,path=traced(edits)
        paired=birth(own,path)
        relation=coincidence(own,peers,logs)
        xml=xml_match(head,edits)
        keys={full(r) for r in own}
        same=len(keys)==1 and None not in keys
        role='mixed_or_unknown'
        if all(r['ns']==0 for r in own):role='main_only'
        elif all(r['ns'] is not None and r['ns']>0 for r in own):role='nonmain_only'
        chronological=own[0]['ts']>JAN_FOOTER
        ops=Counter(e['action'] for e in own if e['entity']=='page')
        pure=ops=={'create':1,'create-page':1}
        terminal_match=bool(path and head and xml=='matching_revision' and path[-1]['rev']==head['rev'])
        claim_after=[e for e in peers if e['ts']>=own[0]['ts']]
        log_after=[e for e in logs if e['at_utc']>=own[0]['ts']]
        firm=bool(paired=='paired_after_footer' and terminal_match and pure and same and not
             (jan or other_jan or dec or other_dec or others or peers or logs or orig['dec_rev']))
        result.append(dict(page_id=p,in_fixed=orig['in_fixed'],dec_rev=orig['dec_rev'],annual_rev=orig['opening_rev'],
            annual_kind=orig['kind'],annual_check=xml,terminal_match=terminal_match,observed_spaces=role,
            event_payload_gaps=sum(not e['content_hash'] or e['nbytes'] is None for e in edits),
            early_missing_payload=bool(path and (not path[0]['content_hash'] or path[0]['nbytes'] is None)),
            single_label=same,events=len(own),revisions=len(edits),actions=dict(ops),first=own[0]['ts'],last=own[-1]['ts'],
            starts_after_roster_footer=chronological,chain=chain_tag,first_rev=path[0]['rev'] if path else None,
            last_rev=path[-1]['rev'] if path else None,birth=paired,isolated=relation,other_event_owners=sorted(others,key=str),
            rival_events=len(peers),rivals_since_first=len(claim_after),january_title_ids=sorted(jan),
            december_other_title_ids=sorted(dec),december_other_revision_ids=sorted(other_dec),
            january_revision_ids=sorted(other_jan),linked_log_ids=[z['log_id'] for z in logs],
            logs_since_first=len(log_after),concordant_creation_and_head=firm))
    return result

def classify(d):
    # These are explanatory evidence groups; recorded absence is never a negative membership label.
    if d['isolated'] and not d['annual_rev']:
        return 'isolated_'+d['isolated']
    if d['concordant_creation_and_head']:
        if d['observed_spaces']!='main_only':return 'linked_birth_nonmain'
        if d['annual_kind']=='no_directive':return 'linked_birth_no_directive'
        if d['annual_kind'] in ('direct','qualified'):return 'linked_birth_redirect'
        return 'linked_birth_check_directive'
    if d['other_event_owners'] or d['january_revision_ids'] or d['december_other_revision_ids']:return 'foreign_owner_or_child'
    if d['actions'].get('restore') or d['actions'].get('delete'):return 'restore_or_delete'
    if d['actions'].get('move'):return 'move'
    if d['observed_spaces']=='nonmain_only':return 'nonmain_observations_only'
    if d['rival_events'] or d['linked_log_ids'] or d['january_title_ids'] or d['december_other_title_ids']:return 'title_or_log_history'
    if d['chain']!='single_root_chain':return 'no_unique_root_chain'
    if d['birth']!='paired_after_footer':return 'creation_evidence_requires_review'
    if not d['terminal_match']:return 'missing_or_different_annual_head'
    return 'other_identity_review'

def summary(rows):
    return dict(pages=len(rows),fixed=sum(r['in_fixed'] for r in rows),
        has_annual_head=sum(r['annual_rev'] is not None for r in rows),
        starts_after_roster_footer=sum(r['starts_after_roster_footer'] for r in rows),
        missing_payload_on_at_least_one_revision=sum(r['event_payload_gaps']>0 for r in rows),
        count_by_space=Counter(r['observed_spaces'] for r in rows),
        by_body=Counter(r['annual_kind'] or 'absent' for r in rows),
        by_birth=Counter(r['birth'] for r in rows),by_chain=Counter(r['chain'] for r in rows),
        by_annual=Counter(r['annual_check'] for r in rows),
        linked_births=sum(r['concordant_creation_and_head'] for r in rows))

def crosscheck(raw,by):
    assert raw['queue']==PIN and raw['pins']['results/moves27.json']==LOG_PIN
    assert [m['page_id'] for m in raw['rosters']['jan23'] if m['page_id'] in by]==[]
    assert {m['page_id']:m['rev'] for m in raw['rosters']['dec01'] if m['page_id'] in by}=={
        k:v['dec_rev'] for k,v in by.items() if v['dec_rev'] is not None}
    assert sha(PROJ)=='ffd9494fab2f9fe5101bce216fca97287ba91af33210e5bf9a2d3ef370935741'
    x={r['page_id']:r for r in json.loads(gzip.decompress(PROJ.read_bytes()))}
    assert len(x)==242 and set(x)=={k for k,v in by.items() if v['opening_rev'] is not None}
    rows=analyze(raw,by,x)
    for item in rows:item['evidence_group']=classify(item)
    assert len(rows)==len({r['page_id'] for r in rows})==1089
    return rows

def report(check=False):
    by=queue()
    assert sha(RAW)=='b689c0694b314f6f7b91f7b0102439616fa0d2f5b2357dadbb160491df6e5075'
    raw=json.loads(gzip.decompress(RAW.read_bytes()))
    rows=crosscheck(raw,by)
    groups=defaultdict(list)
    for item in rows:groups[item['evidence_group']].append(item)
    assert len(rows)==sum(len(v) for v in groups.values())
    packed=gzipdata(b''.join(encode(r) for r in rows))
    stat=summary(rows)
    incidents=[r for r in rows if r['isolated'] and not r['annual_rev']]
    paired=[r for r in rows if r['concordant_creation_and_head']]
    observations=[r for r in paired if r['annual_kind']=='no_directive']
    doc=dict(queue_sha256=PIN,projection_sha256=sha(PROJ),sources_sha256=sha(RAW),script=sha(D/'absent_identity29.py'),
        details_sha256=hashlib.sha256(packed).hexdigest(),source_pins=raw['pins'],opening_exclusive_utc=STOP,
        summary=stat,groups={k:len(v) for k,v in groups.items()},by_group={k:summary(v) for k,v in groups.items()},
        isolated_without_head=summary(incidents),paired_with_verified_head=summary(paired),
        main_without_directive=[r for r in observations if r['observed_spaces']=='main_only'],
        total_on_ids=sum(r['events'] for r in rows),events_with_related=len(raw['events']),logs_with_related=len(raw['logs']),
        january_footer_utc=JAN_FOOTER,unmapped_labels=sum(full(e) is None for e in raw['events'] if e['page_id'] in by),
        draw_allowed=False,integrated=False,eligibility_changed=False,used_post_opening=False,
        scope=[
            'All 1089 IDs were absent from the January 23 roster and remain outside the fixed frame. '
            'The roster footer describes the end of the export, not the observation instant of every page.',
            'Full-title and exact revision checks used only December and January events, rosters and log actions. '
            'A same-second deletion of another ID or a move cannot prove a new page existed. A move without suppression '
            'does not establish a redirect body on this particular ID.',
            'Paired births require a same-second create, create-page and parent-zero revision strictly after the January '
            'roster footer, a unique ordered chain, no observed competing title, revision or linked log, and an exact '
            'terminal match to an annual opening projection. A matching version does not resolve an uncertain directive. '
            'The event chain checks parent IDs and ordering. Earlier payload fields may still be missing.',
            'Event and XML sources are retrospective. No post-opening revision, initial-edit timestamp or future page state was used. '
            'Missing, moved or deleted pages cannot be assigned by a title alone. Groups indicate evidence for review, not eligibility.'])
    store(DETAIL,packed,check);store(OUT,encode(doc),check)
    print(doc['summary'],doc['groups'],sha(OUT),flush=True)

if __name__=='__main__':
    if sys.argv[1:]==['--extract']:extract()
    elif sys.argv[1:]==['--refresh-check']:extract();report(True)
    elif sys.argv[1:] in ([],['--check']):report(bool(sys.argv[1:]))
    else:raise ValueError('arguments')
