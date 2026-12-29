"""Evidence for the 625 page identities outside the frame. All clocks strictly before opening.

Run --events for the first report and --events-check to recalculate. For the
optional title evidence run --extract, then default. --check verifies saved
extracts and reports; --source-check rereads the original sources as well.
No network calls. No frame, assignment, eligibility, or frequency changes.
"""
import gzip,json,sys,re,hashlib
from collections import Counter,defaultdict
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import unquote
from pathlib import Path
from base import P,R,D,sha
from tail_january import duckdb
from tail_index import indexes,locate
from tail_title_events import decode

H=P/'tail3108'
CACHE=H/'replay_identity29_source.json.gz'
DETAIL=H/'replay_identity29.jsonl.gz'
OUT=R/'replay_identity29.json'
EXTRA=H/'replay_identity29_support.json'
START='2024-12-01'
LATE='2025-01-22'
FOOTER='2025-01-23 13:51:21'
CUT='2025-02-01'
PIN={
'queue_bridge29':'840ffa13610b7dc4983faa93325dad5e5e6b3600bc3aa019969c1a8c8dfb515b',
'queue_map29':'8ad244351aa3252ff3bd3615bf84bffa554bba347bf19049a104c511c51ef8e8',
'moves27':'be6f83dd6c7ca8d9b58feb66ac814c684a8dd047ca1c25aa7adfa1eb86ef9700',
'superseded3108':'51488609fd01fe1bd08abc10ba0c9985e5c0f76e818aadde87fb10f20fd27a67',
'tail_index3108':'c2102a68f92a8510d5a76f498316f104d50e558f1b6a7263fb6f2d9617271f7c',
'jan23/roster_verified':'26468c6be4695f5ca06e946d476e372b704309b36a5e2e874f07df75f32a2c95',
'dec01/roster_verified':'b28330f8b668317f6799117708e043a97c215432ea0f90cf84b93eeb2c0c7b5f'}
LOGS={
'20250124':'3a60e5dc0f04438b32bd28be3944c10950bb9c01c7d110b528ef31fb937e27ca',
'20250125':'d4cafde994c5f8042ee595a6bbce1f8d0fd858511ad95a1fc56e99207747410a',
'20250126':'a532a1302273868206c26ceeb72d1d6c08b06e0d1cb85ec5e0d0270f2191a414',
'20250127':'ddd5056323b7a3503b7b48fc42d81170702c4a8ecd5bf691419567dae14d4d74',
'20250128':'999c02e382accce65bfcd6117435be30cb9ad36ca9218e1a30eff4bc406811ca',
'20250129':'fa4ce93cfd4f217172d3a481a238c393455100e16c3c0565dc06b0cc25430787'}

def encode(v):
    return (json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False)+'\n').encode()

def expect(ok,what):
    if not ok:raise ValueError(what)

def signed(path,h):
    expect(path.resolve()==path and D in path.parents and sha(path)==h,str(path))
    return path

def js(p):
    return json.loads(p.read_bytes())

def fresh(path,payload,check):
    if not check and not path.exists():
        with path.open('xb') as f:f.write(payload)
    expect(path.read_bytes()==payload,'mismatch '+str(path))

def rows(path,h):
    with gzip.open(signed(path,h),'rb') as f:return list(map(json.loads,f))

def inputs():
    docs={n:js(signed(R/(n+'.json'),h)) for n,h in PIN.items()}
    b=docs['queue_bridge29']; q=docs['queue_map29']
    expect(b['queue']==PIN['queue_map29'] and not b['post_used'],'wrong queue')
    bs=rows(H/'queue_bridge29.jsonl.gz',b['details_sha256'])
    qs=rows(H/'queue_map29.jsonl.gz',q['data_sha256'])
    chosen={r['page_id']:r for r in qs if r['next_check']=='requires_event_replay'}
    prior={r['page_id']:r for r in bs}
    expect(len(prior)==len(bs)==len(chosen)==625 and chosen.keys()==prior.keys(),'625 IDs required')
    raw=json.loads(gzip.decompress(signed(H/'queue_bridge29_sources.json.gz',b['source_sha256']).read_bytes()))
    expect(raw['queue']==PIN['queue_map29'] and all(q['sources'][k]==v for k,v in raw['files'].items()),'receipts')
    def expand(key):
        v=raw['doc'][key]
        return [dict(zip(v['fields'],r,strict=True)) for r in v['rows']]
    events=expand('events'); annual=expand('prior')
    expect(all(START<=e['ts']<CUT and e['ts'][:7]==e['source_month'] for e in events),'outside event window')
    expect(len({(e['source_month'],e['source_row']) for e in events})==len(events),'duplicate event')
    expect(all(e['ts']<CUT for e in annual) and len({e['page_id'] for e in annual})==len(annual),'annual rows')
    for k,p in chosen.items():
        expect(p['jan_ordinary'] and all(p[i]==prior[k][i] for i in ('jan_rev','jan_title','opening_rev')),'inconsistent anchor')
    return docs,chosen,prior,events,{e['page_id']:e for e in annual}

def fulltitle(ns,title):
    prefix={0:'',2:'User:',4:'Wikipedia:',118:'Draft:'}
    return prefix[ns]+title.replace(' ','_') if ns in prefix and title else None

def forms(title):
    # Literal plus stays plus. An encoded spelling may itself be a real title.
    if not title:return set()
    raw=title.replace(' ','_')
    values={raw}
    if re.search('%[0-9A-Fa-f]{2}',title):
        try:values.add(unquote(title,encoding='utf8',errors='strict').replace(' ','_'))
        except UnicodeDecodeError:pass
    return values

def extract(docs,chosen,events,check):
    ids=sorted(chosen);names={x['jan_title'] for x in chosen.values()}
    names.update(fulltitle(e['ns'],e['title']) for e in events if e['page_id'] in chosen)
    names.discard(None)
    idx=docs['tail_index3108']['indices']
    def titles():
        result=[]
        for a,b,_,name,h,xml in indexes():
            expected={p for p in ids if a<=p<=b}
            if not expected:continue
            entry=idx[name];expect(entry['sha1']==h,'index source')
            path=signed(D/entry['path'],entry['sha256'])
            for pid,(start,end,title) in locate(path,expected).items():
                result.append(dict(page_id=pid,index=name,start=start,end=end,title=decode(title)))
        print('indexed',len(result),flush=True)
        return sorted(result,key=lambda r:r['page_id'])
    def tabular():
        data={}
        with duckdb.connect(config={'threads':1,'memory_limit':'500MB','temp_directory':'','preserve_insertion_order':False}) as c:
            def lookup(sql,args):
                o=c.execute(sql,args);fields=[x[0] for x in o.description]
                return [dict(zip(fields,r,strict=True)) for r in o.fetchall()]
            parts=[str(signed(P/'jan_all'/f'part{int(i):02}.parquet',record['sha256']))
                   for i,record in sorted(docs['superseded3108']['report']['inputs']['files'].items())]
            expect(len(parts)==27,'stub files')
            data['stubs']=lookup("""select page_id,rev,parent,ts::varchar as ts,nbytes,redirect,wiki
                from read_parquet(?) where page_id in (select unnest(?)::bigint) order by page_id,rev""",[parts,ids])
            expect(all(x['ts']<CUT for x in data['stubs']),'stub time')
            print('stubs',len(data['stubs']),flush=True)
            for key in ('dec01','jan23'):
                meta=docs[key+'/roster_verified']
                expect(meta['complete'] and meta['dump_footer'][-19:]<CUT,'roster time')
                folder=P/('roster_'+key)
                root=folder/js(folder/'verified_directory.json')['directory']
                fs=[str(signed(root/n,h)) for n,h in sorted(meta['parts'].items())]
                data[key]=lookup("""select page_id,title,ns,rev,nbytes,is_redirect,is_wikitext from read_parquet(?)
                    where page_id in (select unnest(?)::bigint) or (ns=0 and title in (select unnest(?)::varchar))
                    order by page_id""",[fs,ids,sorted(names)])
                print('roster',key,len(data[key]),flush=True)
            day_rows=[]
            for key,expected in LOGS.items():
                ack=js(signed(P/'logs'/('gpu04_daily_'+key+'.json'),expected))
                def file(ext):
                    k=key+'.'+ext
                    return signed(P/'views'/k,ack['hashes']['phase2_20261225/partitions/views/'+k])
                proof=js(file('json'))
                expect(proof['ready']<CUT,'day released after cutoff')
                daily=lookup("""select distinct page_id,title from read_parquet(?)
                 where ready<?::timestamp and day_utc=?::date and
                   (page_id in (select unnest(?)::bigint) or title in (select unnest(?)::varchar)
                    or contains(title,'%') or contains(title,' ')) order by page_id,title""",
                    [str(file('parquet')),CUT,key[:4]+'-'+key[4:6]+'-'+key[6:],ids,sorted(names)])
                day_rows.extend([key,r['page_id'],r['title']] for r in daily if r['page_id'] in chosen or forms(r['title']) & names)
                print('days checked',key,len(day_rows),flush=True)
            data['day_names']=day_rows
        return data
    with ThreadPoolExecutor(max_workers=2) as pool:
        index=pool.submit(titles)
        material=tabular()
        material['index']=index.result()
    # Input digest permits reporting to evolve independently of extraction.
    header=dict(pins=PIN,day_sources=LOGS,ids=hashlib.sha256(encode(ids)).hexdigest())
    fresh(CACHE,gzip.compress(encode(dict(header=header,material=material)),mtime=0),check)
    print('extracted',sha(CACHE),flush=True)

if __name__=='__main__' and sys.argv[1:]==['--extract']:
    docs,chosen,prior,events,annual=inputs()
    extract(docs,chosen,events,False)
    sys.exit(0)

def topology(page,first,events):
    """Use revision ID and page ID, never sorting ambiguous equal seconds by revision ID."""
    rows=[e for e in events if e['entity']=='revision']
    if any(e['action']!='create' or e['page_id']!=page or not e['rev'] or not START<=e['ts']<CUT for e in rows):
        return 'invalid_record',[]
    own={e['rev']:e for e in rows}
    if len(own)!=len(rows):return 'duplicate_revision',[]
    children=defaultdict(list)
    for r in rows:children[r['parent']].append(r)
    prev=[];seen=set();cur=first;bound=FOOTER
    while cur in own:
        if cur in seen:return 'cycle',[]
        seen.add(cur);e=own[cur]
        if e['ts']>bound:return 'anchor_or_ancestor_clock',[]
        prev.append(e);bound=e['ts'];cur=e['parent']
    seen.add(first)
    forward=[];cur=first;stamp=max(LATE,own[first]['ts']) if first in own else LATE
    while children.get(cur):
        if len(children[cur])!=1:return 'multiple_children',[]
        e=children[cur][0]
        if e['rev'] in seen:return 'cycle',[]
        if e['ts']<stamp:return 'successor_clock',[]
        forward.append(e);stamp=e['ts'];cur=e['rev'];seen.add(cur)
    if len(prev)+len(forward)!=len(rows):return 'disconnected',[]
    return ('single_path' if forward else 'no_seen_child'),forward

def compare_xml(row,annual,kind,path):
    if kind not in ('single_path','no_seen_child'):return 'chain_unresolved'
    if annual is None:return 'missing_annual_row'
    if annual['page_id']!=row['page_id']:return 'different_page'
    if annual['ties']!=1:return 'same_second_hold'
    if annual['rev']!=(path[-1]['rev'] if path else row['jan_rev']):return 'different_revision'
    if not annual.get('digest') or annual['quality']!='ok':return 'missing_annual_body'
    if annual['kind']!='no_directive':return 'directive_or_uncertain'
    if not path:
        return 'roster_revision_and_length' if annual['nbytes']==row['jan_bytes'] else 'roster_length_conflict'
    e=path[-1]
    if e['nbytes'] is None or not e['digest']:return 'missing_event_payload'
    if any(e[k]!=annual[k] for k in ('page_id','ts','rev','parent','nbytes','digest')):return 'metadata_conflict'
    return 'chain_head_and_digest'

def anchor_event(row,events):
    # The same revision may already bear a different label in the monthly retrospective.
    revs=[e for e in events if e['entity']=='revision' and e['rev']==row['jan_rev']]
    if not revs:return 'no_anchor_in_dec_jan'
    if len(revs)>1:return 'multiple_anchor_events'
    r=revs[0]
    if r['page_id']!=row['page_id']:return 'different_page_id'
    if r['ts']>FOOTER:return 'after_roster'
    if r['nbytes'] is not None and r['nbytes']!=row['jan_bytes']:return 'different_length'
    if (r['ns'],r['title'])!=(0,row['jan_title']):return 'same_revision_label_conflict'
    return 'same_revision_same_label'

def corroborate_stub(row,stub,index,own,path):
    if stub is None:return 'no_main_stub'
    if not index:return 'missing_index'
    if index['title']!=row['jan_title']:return 'different_index_title'
    if stub['redirect'] or not stub['wiki']:return 'different_stub_role'
    if stub['rev']==row['jan_rev']:
        if stub['nbytes']!=row['jan_bytes']:return 'roster_length_conflict'
        position='same_revision'
    elif stub['rev'] in {e['rev'] for e in path}:position='on_successor_path'
    else:
        byrev={e['rev']:e for e in own if e['entity']=='revision'}
        first=row['jan_rev'];seen={first}
        if not first in byrev:return 'outside_path'
        parent=byrev[first]['parent']
        while parent and parent in byrev and parent not in seen and parent!=stub['rev']:
            seen.add(parent);parent=byrev[parent]['parent']
        if parent!=stub['rev'] or parent in seen:return 'outside_path'
        position='earlier_observed_parent'
    hit=[e for e in own if e['entity']=='revision' and e['rev']==stub['rev']]
    if len(hit)>1:return 'duplicate_event'
    if not hit:return position+'_no_dec_jan_metadata'
    event=hit[0]
    if (event['ts'],event['parent'] or 0)!=(stub['ts'],stub['parent'] or 0):return 'time_or_parent_conflict'
    if event['nbytes'] is None:return position+'_no_length'
    if event['nbytes']!=stub['nbytes']:return 'event_length_conflict'
    return position+'_metadata'

def movements(own,logs):
    pairs=[];revisions=defaultdict(list)
    for r in own:
        if r['entity']=='revision' and r['action']=='create':revisions[r['rev']].append(r)
    for move in own:
        if move['entity']!='page' or move['action']!='move' or move['ts']<LATE:continue
        dst=fulltitle(move['ns'],move['title'])
        options=[x for x in logs if x['kind']=='move' and x['dst'] and x['dst']==dst and x['at_utc']==move['ts']]
        exact=[x for x in options if x['associated'] and x['src'] and
               len(revisions[x['associated']])==1 and revisions[x['associated']][0]['ts']==move['ts']]
        if len(exact)==1:result='log_revision'; selected=exact[0]
        elif len(options)==1:result='destination_time'; selected=options[0]
        else:result='no_unique_log';selected=None
        pairs.append(dict(target=dst,ts=move['ts'],source_row=move['source_row'],result=result,log=selected))
    return pairs

def foreign_claims(pid,jan,own,refs):
    ids={jan}|{e['rev'] for e in own if e['entity']=='revision'}
    visits={};tags=set()
    for v in ids:
        for e in refs.get(v,[]):
            if e['page_id']==pid:continue
            visits[(e['source_month'],e['source_row'])]=e
            if e['rev']==jan:tags.add('different_anchor_owner')
            if e['parent']==jan:tags.add('different_anchor_child')
            if e['rev'] in ids-{jan}:tags.add('different_revision_owner')
            if e['parent'] in ids-{jan}:tags.add('different_later_child')
    return sorted(tags),[visits[k] for k in sorted(visits)]

def echo(row,own,day_map,claims):
    # A title is not a page identity. A positive URL-encoded match is not a direct spelling match.
    pid=row['page_id'];jan=row['jan_title']
    alternatives={fulltitle(e['ns'],e['title']) for e in own if e['entity']=='revision'}-{jan,None}
    spelling=day_map.get(pid,[])
    def direct(names):return sorted({d for d,t in spelling if t in names})
    def decoded(names):return sorted({d for d,t in spelling if t not in names and forms(t)&names})
    keys=alternatives|{jan}
    collision=sorted({(d,n,k) for n in keys for d,k in claims.get(n,[]) if k and k!=pid})
    unnumbered=sorted({(d,n) for n in keys for d,k in claims.get(n,[]) if not k})
    j=direct({jan});alt=direct(alternatives)
    category='both' if j and alt else ('roster_only' if j else 'other_event_only' if alt else 'neither')
    return dict(category=category,roster_direct_days=j,other_direct_days=alt,roster_url_days=decoded({jan}),
                other_url_days=decoded(alternatives),other_claims=collision,no_id_claims=unnumbered,
                linked_days=sorted({d for d,t in spelling}),alias_spelling_seen=any(not (forms(t)&keys) for d,t in spelling))

def explain(docs,selected,old,events,annual):
    own=defaultdict(list);titles=defaultdict(list);refs=defaultdict(list)
    names={x['jan_title'] for x in selected.values()};revisions={x['jan_rev'] for x in selected.values()}
    for e in events:
        own[e['page_id']].append(e)
        if e['ns']==0:titles[e['title']].append(e)
        if e['entity']=='revision':
            for v in {e['rev'],e['parent']}:refs[v].append(e)
        if e['page_id'] in selected:
            names.add(fulltitle(e['ns'],e['title']))
            if e['entity']=='revision':revisions.add(e['rev'])
    names.discard(None)
    by_name=defaultdict(dict);by_rev=defaultdict(dict)
    log_meta=docs['moves27']
    expect(log_meta['selection']==[START,CUT] and log_meta['observed_days']==62,'log coverage')
    with gzip.open(signed(P/'moves27/log.jsonl.gz',log_meta['sha256']),'rb') as src:
        for l in map(json.loads,src):
            expect(START<=l['at_utc']<CUT,'log clock')
            if l['associated'] in revisions:by_rev[l['associated']][l['log_id']]=l
            for k in (l['src'],l['dst']):
                if k in names:by_name[k][l['log_id']]=l
    records=[]
    for pid,p in sorted(selected.items()):
        o=own[pid];t=old[pid];j=p['jan_title'];rev=p['jan_rev']
        expect(len(o)==p['observed_events'],'own count')
        other=[r for r in titles[j] if r['page_id']!=pid]
        expect(len(other)==p['other_claims'],'name count')
        tags,conflicts=foreign_claims(pid,rev,o,refs)
        expect([[r['source_month'],r['source_row']] for r in conflicts]==t['foreign'],'foreign proof')
        state,path=topology(pid,rev,o)
        xml=compare_xml(p,annual.get(pid),state,path)
        if t['reason']=='unique_chain':
            expect(state=='single_path' and t['path']==[a['rev'] for a in path],'previous chain')
        alternative={fulltitle(e['ns'],e['title']) for e in o if e['entity']=='revision'}-{None,j}
        terms=({fulltitle(e['ns'],e['title']) for e in o}|{j})-{None}
        logs={}
        for name in terms:logs.update(by_name[name])
        for ref in {e['rev'] for e in o if e['entity']=='revision'}|{rev}:logs.update(by_rev[ref])
        logs=sorted(logs.values(),key=lambda l:(l['at_utc'],l['log_id']))
        late=[r for r in logs if r['at_utc']>=LATE]
        actions=[e for e in o if e['entity']=='page' and e['ts']>=LATE]
        moves=movements(o,late)
        bridge=anchor_event(p,[e for e in refs[rev] if e['rev']==rev])
        # A recorded page move can explain another ID at the old name, without proving where either went next.
        prior_name_sources=[]
        for move in moves:
            log=move['log']
            if log is None or log['src']!=j:continue
            matches=[x for x in other if x['ts']==move['ts'] and x['entity']=='page' and x['action']=='create'
                     and x['page_id'] and x['page_id']>0]
            for match in matches:
                roots=[x for x in other if x['page_id']==match['page_id'] and x['ts']==move['ts'] and
                       x['entity']=='revision' and x['action']=='create' and x['parent']==0]
                prior_name_sources.append(dict(log_id=log['log_id'],other_page=match['page_id'],page_row=match['source_row'],
                                                roots=[x['rev'] for x in roots],linked=move['result']))
        rec=dict(page_id=pid,jan_rev=rev,prior=t['reason'],in_fixed=p['in_fixed'],topology=state,
            successor_path=[e['rev'] for e in path],observed_head=path[-1]['rev'] if path else rev if state=='no_seen_child' else None,
            xml_check=xml,anchor=bridge,month_titles_differ=bool(alternative),alternate_labels=sorted(alternative),
            foreign_kinds=tags,foreign_pages=sorted({x['page_id'] for x in conflicts if x['page_id'] is not None}),
            other_id_rows=len(other),other_id_after_footer=sum(x['ts']>FOOTER for x in other),
            late_actions=Counter(e['action'] for e in actions),late_logs=late,moves=moves,
            simultaneous_name_reuse=prior_name_sources,unchanged_eligibility=True)
        records.append(rec)
    return records

def aggregate(records):
    def n(k):return sum(bool(x[k]) for x in records)
    moves=[e for x in records for e in x['moves']]
    return dict(count=len(records),topology=Counter(x['topology'] for x in records),anchor=Counter(x['anchor'] for x in records),
        xml_check=Counter(x['xml_check'] for x in records),cross_page=n('foreign_kinds'),
        foreign_reasons=Counter(k for x in records for k in x['foreign_kinds']),
        competing_name=n('other_id_rows'),competing_name_after_footer=n('other_id_after_footer'),
        late_lifecycle=n('late_actions'),late_log_pages=n('late_logs'),moves_pages=n('moves'),
        move_checks=Counter(x['result'] for x in moves),name_reuse_same_second=n('simultaneous_name_reuse'),
        name_reuse_same_second_with_root=sum(any(y['roots'] for y in x['simultaneous_name_reuse']) for x in records),
        name_reuse_root_and_associated_revision=sum(any(y['roots'] and y['linked']=='log_revision' for y in x['simultaneous_name_reuse']) for x in records))

def summarize(lst):
    groups=sorted({r['prior'] for r in lst})
    return dict(overall=aggregate(lst),by_prior={g:aggregate([r for r in lst if r['prior']==g]) for g in groups})

def write_early(records,check):
    dest=H/'replay_identity29_events.json.gz'
    payload=gzip.compress(encode(dict(results=summarize(records),rows=records,inputs=PIN)),mtime=0)
    fresh(dest,payload,check)
    print('events',sha(dest),summarize(records)['overall'],summarize(records)['by_prior']['title_or_namespace'],flush=True)

def main_report(records,check):
    write_early(records,check)
    doc=dict(**summarize(records),inputs=PIN,script=sha(D/'replay_identity29.py'),
        details_sha256=sha(H/'replay_identity29_events.json.gz'),
        detail_file='private/tail3108/replay_identity29_events.json.gz',targets=len(records),
        observed_from=START,log_checks_from=LATE,opening_exclusive=CUT,draw_allowed=False,integrated=False,
        prior_queue='requires_event_replay',eligibility_changed=False,post_used=False,traffic_used=False,
        limits=[
        'Same-page chains ignore label, lifecycle events and foreign children only to isolate the revision path. These independent conflicts are retained.',
        'The January roster completion time is an upper bound. Two-month absence of a child is not proof that the roster revision was current at opening.',
        'Same-revision label differences are observed between the January roster and retrospective monthly records. No later event or label substitution is used.',
        'A movement requires the same second and destination. The stronger class also checks the associated page revision at the same second.',
        'Other owners, name collisions and movement records overlap. Matching old-name creation on another page does not establish whether a real redirect worked.',
        'Optional pre-opening title-only diagnostics are in private/tail3108/replay_identity29_support.json when available. These do not determine the primary results.'])
    fresh(OUT,encode(doc),check)
    print('event verification',sha(OUT),flush=True)

if __name__=='__main__' and sys.argv[1:] in (['--events'],['--events-check']):
    main_report(explain(*inputs()),sys.argv[1:]==['--events-check'])
    sys.exit(0)

def unique(data,what):
    out={r['page_id']:r for r in data}
    expect(len(out)==len(data),'duplicate '+what)
    return out

def roster_check(row,dec,jan):
    expect(jan and (jan['title'],jan['rev'],jan['ns'],jan['nbytes'])==
           (row['jan_title'],row['jan_rev'],0,row['jan_bytes']),'January roster')
    expect(jan['is_wikitext'] and not jan['is_redirect'],'January role')
    if not dec:
        expect(row['dec_rev'] is None,'December ID missing')
        return 'not_in_december'
    expect(dec['rev']==row['dec_rev'],'December ID changed')
    if dec['ns']!=0:return 'different_namespace'
    if dec['title']!=jan['title']:return 'different_title'
    if dec['is_redirect'] or not dec['is_wikitext'] or not dec['nbytes']:return 'different_role'
    return 'same_label_same_revision' if row['stable'] else 'same_label'

def enrich(early,selected,events):
    data=json.loads(gzip.decompress(CACHE.read_bytes()))
    expect(data['header']==dict(pins=PIN,day_sources=LOGS,ids=hashlib.sha256(encode(sorted(selected))).hexdigest()),'cache inputs')
    items=data['material']
    m={key:unique(items[key],key) for key in ('index','stubs','jan23','dec01')}
    expect(m['index'].keys()<=selected.keys() and m['stubs'].keys()<=selected.keys(),'unplanned IDs')
    own=defaultdict(list);claims=defaultdict(set);names=defaultdict(set);rosters=defaultdict(dict)
    for e in events:own[e['page_id']].append(e)
    for key in ('jan23','dec01'):
        for r in m[key].values():
            if r['ns']==0:
                expect(r['title'] not in rosters[key],'duplicate title in roster')
                rosters[key][r['title']]=r
    for day,pid,label in items['day_names']:
        expect(day in LOGS,'unplanned day')
        if pid in selected:names[pid].add((day,label))
        for k in forms(label):claims[k].add((day,pid))
    results=[]
    for r in early:
        pid=r['page_id'];row=selected[pid]
        group=roster_check(row,m['dec01'].get(pid),m['jan23'].get(pid))
        path=[{'rev':k} for k in r['successor_path']]
        stub=m['stubs'].get(pid);index=m['index'].get(pid)
        obs=corroborate_stub(row,stub,index,own[pid],path)
        competitors=[]
        for label in r['alternate_labels']:
            for key in ('jan23','dec01'):
                v=rosters[key].get(label)
                if v and v['page_id']!=pid:competitors.append(dict(roster=key,other_id=v['page_id'],redirect=v['is_redirect'],title=label))
        results.append(dict(**r,earlier_roster=group,jan_index_matches=index and index['title']==row['jan_title'],
                      stub_check=obs,alternate_main_labels_in_roster=competitors,
                      name_diagnostic=echo(row,own[pid],names,claims)))
    return results

def additional(rows):
    same=[r for r in rows if r['earlier_roster'] in ('same_label_same_revision','same_label')]
    stable_index=[r for r in same if r['jan_index_matches']]
    diagnostics=[r['name_diagnostic'] for r in rows]
    anchors=[r for r in rows if r['jan_index_matches'] and r['stub_check'] in
             ('same_revision_metadata','on_successor_path_metadata','same_revision_no_dec_jan_metadata')]
    return dict(rows=len(rows),index=Counter('missing' if r['jan_index_matches'] is None else
        'same' if r['jan_index_matches'] else 'different' for r in rows),
        roster=Counter(r['earlier_roster'] for r in rows),stub=Counter(r['stub_check'] for r in rows),
        dec_and_jan_ordinary_same_label=len(same),both_rosters_and_jan_index=len(stable_index),
        alternate_label_on_another_main_id=sum(bool(r['alternate_main_labels_in_roster']) for r in rows),
        index_with_supported_stub=len(anchors),
        monthly_conflict_with_matching_index_stub_and_annual_head=sum(r['anchor']=='same_revision_label_conflict' and
        r['xml_check']=='chain_head_and_digest' for r in anchors),
        log_names_only=dict(direct=Counter(r['category'] for r in diagnostics),
            url_variant_roster=sum(bool(r['roster_url_days']) for r in diagnostics),
            url_variant_event=sum(bool(r['other_url_days']) for r in diagnostics),
            any_positive_other_id=sum(bool(r['other_claims']) for r in diagnostics),
            any_unnumbered=sum(bool(r['no_id_claims']) for r in diagnostics),
            direct_all_six_days=sum(len(r['roster_direct_days'])==len(LOGS) for r in diagnostics),
            direct_roster_only_without_positive_other_id=sum(r['category']=='roster_only' and not r['other_claims'] for r in diagnostics)))

def final(check,refresh):
    docs,selected,old,events,annual=inputs()
    if refresh:extract(docs,selected,events,True)
    early=explain(docs,selected,old,events,annual)
    main_report(early,True)
    records=enrich(early,selected,events)
    groups=sorted({x['prior'] for x in records})
    detail=gzip.compress(b''.join(encode(r) for r in records),mtime=0)
    fresh(DETAIL,detail,check)
    out=dict(**summarize(records),support=additional(records),
        support_by_prior={g:additional([r for r in records if r['prior']==g]) for g in groups},
        inputs=PIN,header_signatures=LOGS,code=sha(D/'replay_identity29.py'),
        dependencies={n:sha(D/n) for n in ('tail_index.py','tail_title_events.py')},
        details_sha256=sha(DETAIL),extract_sha256=sha(CACHE),event_sha256=sha(H/'replay_identity29_events.json.gz'),
        scope='625 requires_event_replay pages outside the fixed candidate list',
        opening_exclusive=CUT,logged_from=LATE,draw_allowed=False,integrated=False,
        eligibility_changed=False,used_for_traffic=False,post_used=False,
        limits=[
        'The January roster time is a table completion time. Revision chains begin at its listed ID even where exports diverge.',
        'Same-ID paths ignore label, page lifecycle and foreign claims solely to test revision continuity. Existence, authority and eligibility remain open.',
        'A matching index and January stub are from one export cycle. Neither proves the subsequent absence of a move.',
        'December and January historical events are reconstructed retrospectively. Label differences on identical revisions do not prove the cause.',
        'Movement links require matching time and destination. The stronger category also matches the associated revision on this page and second. Missing logs do not disprove a move.',
        'A title on a new page at the same second does not prove an effective redirect. Counts for ownership, competing names and movement links overlap.',
        'No traffic measures, user metadata, or post-opening events were queried. Six days of pre-opening ID/title pairs are independent diagnostics only.',
        'Raw and one-pass percent-decoded title variants are distinct diagnostic checks. Aliases, unnumbered rows, title collisions and redirects can confound names.'])
    fresh(EXTRA,encode(out),check)
    print('verified',sha(EXTRA),out['support_by_prior']['title_or_namespace'],flush=True)

if __name__=='__main__':
    expect(__debug__ and sys.argv[1:] in ([],['--check'],['--source-check']),'invalid command')
    final(len(sys.argv)>1,sys.argv[1:]==['--source-check'])
