"""Audit pre-opening identity and historical version gaps without reading any article text."""
from base import D,P,R,db,sha
from pathlib import Path
from jan_ranges import read,digest,save,encoded
from collections import Counter,defaultdict
import csv,json,gzip,sys

HOME=P/'tail3108'
DATA=HOME/'missing_follow29_source.json.gz'
DETAIL=HOME/'missing_follow29.jsonl.gz'
REPORT=R/'missing_follow29.json'
PINS={'frame_birth29':'e684bfb5567f946468fc6d05208536ec702d69eb35f9597673cfdc87a1752156',
   'missing_feb29':'074c24f43738b40ba0ff65b68c521c58d6809b5db57ebc3c8bc874de9f09203d',
   'feb_targets29':'b3bf0aab87ae83b1344c2f4e4d4261ac1353822abc55d82ca32be254dc92e14d',
   'moves27':'be6f83dd6c7ca8d9b58feb66ac814c684a8dd047ca1c25aa7adfa1eb86ef9700',
   'tail_recovery3108':'2d5b80fa9769ee5b1cbefa446f17226a9ac565319922ebbb6df2db757b58fba2',
   'opening_late29_010':'4f27c58f1a3b890e76c8b37207e6c6cdd2f8385a19bbb81edbaa350fefaeced9',
   'history_source29':'90bd10df2da8f3d2bcb83faae59dae86c0eb45f93ceb4efc65509ec7022b21dc',
   'candidate_inputs29':'c422de259d9abd7e507f93c29f9b68a37a357f95b9373d88ff387aa924c08435'}
START='2025-01-01 00:00:00'
STOP='2025-02-01 00:00:00'
SQL="""select source_row,entity,action,ts::varchar ts,page_id,title,ns,created::varchar created,rev,parent,nbytes,content_hash
 from read_parquet(?) where ts>=?::timestamp and ts<?::timestamp and (
    page_id in (select unnest(?)::bigint) or rev in (select unnest(?)::bigint)
    or parent in (select unnest(?)::bigint) or (ns in (0,118) and title in (select unnest(?)::varchar)))
 order by ts,source_row"""

def rows(f,h):
    assert sha(f)==h
    with gzip.open(f,'rb') as s:return list(map(json.loads,s))

def inputs():
    assert __debug__
    pins={}
    for tag,h in PINS.items():
        f=R/(tag+'.json')
        assert sha(f)==h,tag
        pins[tag]=read(f)
    post=rows(HOME/'missing_feb29.jsonl.gz',pins['missing_feb29']['details_sha256'])
    later={r['page_id']:r for r in post if r['prior']=='no_index_entry'}
    assert len(later)==132
    early=rows(HOME/'supplement29/opening_late29_010.jsonl.gz',pins['opening_late29_010']['ledger_sha256'])
    earlier={r['previous']['page_id']:r['previous']['rev'] for r in early if r['role']=='unresolved' and r['previous']['body']=='february_no_index_entry'}
    assert len(earlier)==132 and earlier=={k:v['rev'] for k,v in later.items()}
    refs=HOME/'feb29/targets.json.gz'
    assert sha(refs)==pins['feb_targets29']['target_sha256']
    selected={r['page_id']:r for r in json.loads(gzip.decompress(refs.read_bytes())) if r['page_id'] in earlier}
    assert earlier=={p:r['rev'] for p,r in selected.items()}
    path=HOME/'january_ordinary.csv.gz'
    assert sha(path)==pins['tail_recovery3108']['inputs'][path.relative_to(D).as_posix()]
    with gzip.open(path,'rt',encoding='utf8') as f:
        compact={int(r['page_id']):r for r in csv.DictReader(f) if int(r['page_id']) in selected}
    assert earlier=={p:int(r['rev']) for p,r in compact.items()}
    alerts=rows(HOME/'birth_review29.jsonl.gz',pins['frame_birth29']['details_sha256'])
    alerts={r['page_id']:r for r in alerts if r['page_id'] in selected}
    return selected,compact,alerts,later,pins

def args_for(targets,alerts,pins):
    revisions=sorted({r['rev'] for r in targets.values()})
    titles=sorted({r['title'] for r in targets.values()})
    ids=sorted(targets.keys()|{r['draft_id'] for r in alerts.values()})
    return dict(month=pins['frame_birth29']['inputs']['partitions/events/2025-01.parquet'],
      logs=pins['moves27']['sha256'],query=digest(SQL.encode()),start=START,end=STOP,
      revisions=revisions,titles=titles,ids=ids)

def extract():
    targets,_,alerts,_,pins=inputs()
    cfg=args_for(targets,alerts,pins)
    if not DATA.exists():
        file=P/'events/2025-01.parquet'
        before=file.stat()
        assert sha(file)==cfg['month']
        with db(threads=1,limit='420MB') as c:
            q=c.execute(SQL,[str(file),START,STOP,cfg['ids'],cfg['revisions'],cfg['revisions'],cfg['titles']])
            columns=[v[0] for v in q.description]
            events=[dict(zip(columns,r,strict=True)) for r in q.fetchall()]
        after=file.stat()
        assert (before.st_mtime_ns,before.st_size)==(after.st_mtime_ns,after.st_size)
        logs=P/'moves27/log.jsonl.gz'
        assert sha(logs)==cfg['logs']
        names=set(cfg['titles'])|{'Draft:'+t for t in cfg['titles']}
        keys={e['rev'] for e in events if e['rev']}
        with gzip.open(logs,'rb') as s:
            selected=[r for r in map(json.loads,s) if START<=r['at_utc']<STOP and
                (r['src'] in names or r['dst'] in names or r['associated'] in keys)]
        save(DATA,gzip.compress(encoded(dict(cfg=cfg,events=events,logs=selected)),mtime=0))
    data=json.loads(gzip.decompress(DATA.read_bytes()))
    assert data['cfg']==cfg
    print(sha(DATA),len(data['events']),len(data['logs']))

JAN_INFO='26468c6be4695f5ca06e946d476e372b704309b36a5e2e874f07df75f32a2c95'
JAN=HOME/'missing_follow29_page.json.gz'
DATA_HASH='c8f5a94fb2ba11d56ed3086ebc0c7e4950d32cae36a1ceb2511f5433dac65d34'
MARKER='2025-01-23 13:51:21'
def extract_pages():
    targets,compact,alerts,later,pins=inputs()
    assert sha(DATA)==DATA_HASH
    cfg=json.loads(gzip.decompress(DATA.read_bytes()))['cfg']
    assert cfg==args_for(targets,alerts,pins)
    folder=P/'roster_jan23/stage_36688'
    meta=folder/'roster_verified.json'
    assert sha(meta)==JAN_INFO
    details=read(meta)
    assert details['complete'] and details['dump_footer'].endswith(MARKER)
    ids=sorted(p for p,r in compact.items() if not r['jan_rev'])
    assert len(ids)==68
    if not JAN.exists():
        paths=[str(folder/name) for name in sorted(details['parts'])]
        with db(threads=1,limit='300MB') as c:
            coverage=c.execute("""select file_name,min(stats_min_value::bigint),max(stats_max_value::bigint),
             sum(row_group_num_rows),countif(stats_min_value is null or stats_max_value is null)
             from parquet_metadata(?) where path_in_schema='page_id' group by 1 order by 1""",[paths]).fetchall()
            assert len(coverage)==len(paths)==68 and sum(v[3] for v in coverage)==details['rows'] and not any(v[4] for v in coverage)
            windows={Path(f).name:[lo,hi] for f,lo,hi,_,_ in coverage}
            files=[f for f,lo,hi,_,_ in coverage if any(lo<=k<=hi for k in ids)]
            for f in files:assert sha(Path(f))==details['parts'][Path(f).name]
            q=c.execute('select page_id,rev,ns,is_redirect,nbytes,is_wikitext,title from read_parquet(?) where page_id in (select unnest(?)::bigint) order by page_id',[files,ids])
            fields=[x[0] for x in q.description]
            rows=[dict(zip(fields,v,strict=True)) for v in q.fetchall()]
        src=P/'moves27/log.jsonl.gz'
        assert sha(src)==cfg['logs']
        stamps={e['ts'] for e in json.loads(gzip.decompress(DATA.read_bytes()))['events']
                if e['page_id'] in ids and e['action']=='create' and e['entity']=='revision' and e['parent']==0}
        with gzip.open(src,'rb') as f:
            logs=[dict(ts=r['at_utc'],log_id=r['log_id'],kind=r['kind'],op=r['op'],
                names_visible=bool(r['src'] and r['dst']),has_association=bool(r['associated']))
                for r in map(json.loads,f) if r['at_utc'] in stamps]
        raw=dict(roster=JAN_INFO,logs_source=cfg['logs'],ids=ids,windows=windows,files=[Path(f).name for f in files],rows=rows,coincidences=logs)
        save(JAN,gzip.compress(encoded(raw),mtime=0))
    raw=json.loads(gzip.decompress(JAN.read_bytes()))
    print(sha(JAN),len(raw['files']),len(raw['rows']),raw['rows'])

JAN_HASH='a8c636174b251a4ca3690bcf235d6bd6395eca52616b7b758bd2a436566449a6'

def walk(target,anchor,edits):
    """Strictly backtrack a page-local head to a known prior revision or to a root."""
    pid=target['page_id']
    by_rev={}
    for e in edits:
        if e['page_id']!=pid or e['entity']!='revision' or e['action']!='create':
            raise ValueError('foreign owner or operation')
        if not START<=e['ts']<STOP or e['ts']>target['ts']:raise ValueError('out of window or later')
        if not e['rev'] or e['rev'] in by_rev:raise ValueError('missing or repeated revision')
        by_rev[e['rev']]=e
    head=by_rev.get(target['rev'])
    if not head or any(head[k]!=target[k] for k in ['ts','title','parent','nbytes']) or head['content_hash']!=target['expected_digest']:
        raise ValueError('wrong head')
    if anchor and anchor in by_rev and by_rev[anchor]['ts']>head['ts']:raise ValueError('invalid anchor')
    cur=head['rev'];last=head['ts'];seen=[]
    while cur!=anchor:
        if cur not in by_rev or cur in seen:raise ValueError('gap or cycle')
        now=by_rev[cur]
        if now['ts']>last:raise ValueError('time reversal')
        seen.append(cur);cur=now['parent'];last=now['ts']
    if not seen:raise ValueError('expected distinct January snapshot')
    if any(r['ts']>=last and v not in seen and v!=anchor for v,r in by_rev.items()):raise ValueError('other edit in interval')
    if anchor in by_rev and by_rev[anchor]['ts']>last:raise ValueError('anchor follows child')
    return seen,by_rev[seen[-1]]

def full(e):
    ns={0:'',118:'Draft:',2:'User:'}.get(e['ns'])
    return ns+e['title'] if ns is not None and e.get('title') else None

def linked_moves(actions,logs,edits):
    values={e['rev'] for e in edits};out=[]
    for e in actions:
        if e['action']!='move':continue
        hits=[r['log_id'] for r in logs if r['kind']=='move' and r['at_utc']==e['ts'] and
            r['dst'] and r['dst']==full(e) and r['associated'] in values]
        if len(hits)==1:out.append((e,hits[0]))
    return out

def root_check(root,actions,logs,alert):
    def joined(item):
        return item['ts']==root['ts'] and item['title']==root['title'] and item['ns']==root['ns'] and item['page_id']==root['page_id']
    native=[r for r in actions if r['action']=='create-page' and joined(r)]
    if alert:
        if native or alert['own_creation'] or alert['first_rev']!=root['rev'] or alert['stamp']!=root['ts']:
            raise ValueError('inconsistent draft flag')
        return 'competing_draft_creation',[]
    if len(native)==1:return 'same_id_creation',[]
    if native or not any(e['action']=='create' and joined(e) for e in actions):return 'uncertain_creation',[]
    matching=[r for r in logs if r['at_utc']==root['ts'] and r['kind']=='move' and
                r['src'] and r['src']==full(root) and r['no_redirect']==0 and r['dst'] and r['src']!=r['dst']]
    if len(matching)==1:return 'same_second_move_source',[matching[0]['log_id']]
    return 'creation_not_corroborated',[]

def review(target,prior,other,alert,events,logs,coincidences):
    k=target['page_id']
    own=[r for r in events if r['page_id']==k]
    edits=[e for e in own if e['entity']=='revision']
    actions=[e for e in own if e['entity']=='page']
    if any(e['entity']=='revision' and (e['parent']==target['rev'] or e['rev']==target['rev'] and e['page_id']!=k) for e in events):
        raise ValueError('successor or conflicting owner')
    if any(e['page_id']!=k and e['title']==target['title'] and e['ns']==0 and e['ts']>=target['ts'] for e in events):
        raise ValueError('same title at or after head')
    if prior['jan_rev']:
        assert not other and prior['january_status']=='different_revision' and prior['jan_ts']<target['ts']
        anchor=int(prior['jan_rev']);space=0
    elif other:
        assert other['page_id']==k and prior['january_status']=='absent' and other['ns']!=0
        anchor=other['rev'];space=other['ns']
    else:
        assert prior['january_status']=='absent'
        anchor=0;space=None
    seen,root=walk(target,anchor,edits)
    head=next(e for e in edits if e['rev']==target['rev'])
    later_actions=[e for e in actions if e['ts']>head['ts']]
    linked=linked_moves(actions,logs,edits)
    last_move_flag=bool(later_actions)
    if last_move_flag:
        if (len(later_actions)!=1 or later_actions[0]['ns']!=0 or later_actions[0]['title']!=target['title']
            or not any(e==later_actions[0] and any(l['associated']==head['rev'] and l['log_id']==n and l['src']==full(head)
                        for l in logs) for e,n in linked)):
            raise ValueError('unverified change after head')
    elif head['ns']!=0:raise ValueError('final label unverified')
    logids=[];same_time=[]
    if anchor:
        assert not alert
        chain='january_articles' if space==0 else 'january_other_namespace'
        if space!=0:
            moves=[e for e in actions if e['action']=='move' and e['ts']>MARKER]
            assert moves and moves[-1]['ns']==0 and moves[-1]['title']==target['title']
            assert all(any(l==e for l,_ in linked) for e in moves)
        pre_status='earlier_version_chain'
    else:
        chain='root_revision'
        pre_status,logids=root_check(root,actions,logs,alert)
        same_time=[l['log_id'] for l in coincidences if l['ts']==root['ts'] and l['kind']=='move' and not l['names_visible']]
    return dict(page_id=k,rev=target['rev'],prior_snapshot=anchor or None,prior_namespace=space,chain=chain,
       own_create_page=bool([e for e in actions if e['action']=='create-page']),pre_status=pre_status,
       prior_action_rows=[e['source_row'] for e in actions],prior_log_ids=sorted(set(logids+[v for _,v in linked])),
       root_move_logs=logids,unlinked_same_time_move_ids=same_time,linked_moves=len(linked),
       root_or_first_child=seen[-1],edits_checked=len(seen),head_row=head['source_row'],head_namespace=head['ns'],
       last_moved_after_revision=last_move_flag,draft_creation_other_id=alert['draft_id'] if alert else None,
       prior_article_record=prior['january_status'],body_verified=False,eligibility_changed=False)

def diagnostic(pre,post):
    if pre['page_id']!=post['page_id'] or pre['rev']!=post['rev']:raise ValueError('post mismatch')
    table=post['early_table']
    if table['page_id']!=pre['page_id'] or table['rev']!=pre['rev']:raise ValueError('later roster mismatch')
    return dict(**pre,post_status=post['classification'],post_roster=table['after_state'],
       post_same_rev=table['after_rev']==pre['rev'],post_owner_if_other=table.get('alt') if table.get('alt')!=pre['page_id'] else None,
       post_deleted=bool(post['delete_steps']),post_outside_range=post['outside_ranges'])

def summarize(write):
    targets,jan,alerts,post,pins=inputs()
    assert sha(DATA)==DATA_HASH and sha(JAN)==JAN_HASH
    src=json.loads(gzip.decompress(DATA.read_bytes()));pages=json.loads(gzip.decompress(JAN.read_bytes()))
    assert src['cfg']==args_for(targets,alerts,pins)
    assert pages['roster']==JAN_INFO and pages['logs_source']==src['cfg']['logs']
    assert pages['ids']==sorted(p for p,r in jan.items() if not r['jan_rev'])
    assert sorted(pages['files'])==sorted(f for f,(lo,hi) in pages['windows'].items() if any(lo<=i<=hi for i in pages['ids']))
    assert all(START<=e['ts']<STOP for e in src['events'])
    assert all(START<=e['at_utc']<STOP for e in src['logs'])
    other={r['page_id']:r for r in pages['rows']}
    assert len(other)==len(pages['rows']) and other.keys()<=set(pages['ids'])
    pre=[review(t,jan[k],other.get(k),alerts.get(k),src['events'],src['logs'],pages['coincidences']) for k,t in sorted(targets.items())]
    rows=[diagnostic(x,post[x['page_id']]) for x in pre]
    def count(rs):
        return dict(pages=len(rs),classification=Counter(r['pre_status'] for r in rs),chain=Counter(r['chain'] for r in rs),
            prior_namespace=Counter(str(r['prior_namespace']) for r in rs),later_roster=Counter(r['post_roster'] for r in rs),
            same_revision_redirect_after=sum(r['post_roster']=='redirect' and r['post_same_rev'] for r in rs),
            same_revision_ordinary_after=sum(r['post_roster']=='equal' and r['post_same_rev'] for r in rs),
            deleted_after=sum(r['post_deleted'] for r in rs),moved_after_latest_edit=sum(r['last_moved_after_revision'] for r in rs),
            no_later_root_edit=sum(r['edits_checked']==1 and r['chain']=='root_revision' for r in rs))
    groups={s:count([r for r in rows if r['pre_status']==s]) for s in sorted({r['pre_status'] for r in rows})}
    assert len(rows)==132 and len({r['rev'] for r in rows})==132 and len({r['page_id'] for r in rows})==132
    payload=gzip.compress(b''.join(encoded(r) for r in rows),mtime=0)
    summary=dict(inputs=PINS,script=sha(D/'missing_follow29.py'),details_sha256=digest(payload),
       source_sha256=DATA_HASH,page_sha256=JAN_HASH,roster=JAN_INFO,roster_partitions=len(pages['files']),
       january_events=len(src['events']),scoped_logs=len(src['logs']),target='No February multistream entry among the 236 unresolved at volume 10.',
       opening_exclusive=STOP,counts=count(rows),by_prior=groups,
       earlier_article_snapshot=Counter(r['prior_article_record'] for r in rows),
       nonmain_anchor_linked_moves=sum(r['linked_moves'] for r in rows if r['chain']=='january_other_namespace'),
       other_ids=[r for r in rows if not r['post_deleted']],post_status=Counter(r['post_status'] for r in rows),
       draw_allowed=False,integrated=False,body_verified=0,eligibility_changed=False,used_later_for_decision=False,
       limits=['Scoped January event metadata and January snapshots, not a complete history. Source rows and log IDs are retained.',
            'A same-time source-name move without a suppression marker is consistent with redirect creation. The opening role requires separate text or role evidence.',
            'No article text was read. Old snapshots differ or lack a page. A number outside a later archive is not proof of nonexistence.',
            'Later deletion and later same-revision roster flags are diagnostics only. No use in pre_status or admission.',
            'Same-second records with missing names are not assigned to the page. No title matching of suppressed log entries.'])
    if write:save(DETAIL,payload);save(REPORT,encoded(summary))
    assert DETAIL.read_bytes()==payload and REPORT.read_bytes()==encoded(summary)
    print(sha(REPORT),sha(DETAIL),summary['counts'],summary['nonmain_anchor_linked_moves'])

if __name__=='__main__':
    if sys.argv[1:]==['--extract']:extract();extract_pages()
    elif sys.argv[1:]==['--save']:summarize(True)
    elif sys.argv[1:]==['--check']:summarize(False)
    else:raise ValueError('choose --extract, --save or --check')
