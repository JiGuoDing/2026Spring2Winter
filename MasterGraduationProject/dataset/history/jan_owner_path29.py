"""Reconcile 167 conflicting owner IDs against paired rosters and the activity window.

From dataset/history run python -B jan_owner_path29.py [--check]. No network access.
No row changes to any candidate, accepted body or sampling decision.
"""
from collections import Counter,defaultdict
import csv,gzip,json,sys
from pathlib import Path
from tail_january import D,P,R,WORK,duckdb,pin,read,require,digest

QUEUE=WORK/'recovery29'
OUT=R/'jan_owner_path29.json'
PATHS=WORK/'jan_owner_path29.jsonl.gz'
START='2024-12-01 00:00:00'
CUT='2025-02-01 00:00:00'
END='2025-03-08 00:00:00'
MANIFESTS={
    'dec01':'b28330f8b668317f6799117708e043a97c215432ea0f90cf84b93eeb2c0c7b5f',
    'jan23':'26468c6be4695f5ca06e946d476e372b704309b36a5e2e874f07df75f32a2c95',
    'feb01':'34db6f0416535c8200be651501339ab0da8222170a90d949810d3547a33ad08a'}
EVENTS={
    '2024-12':'88ceb428f7025e2111a85e5554d249c59d32b9892e91e24bcaa6840b90bc8761',
    '2025-01':'60222498cdd78d41425d27ae40522770a76f8f162d1a70cb2c181fa0185650b6',
    '2025-02':'3ea18247a0595f2dfacc79f93c7a723234d64b278c3a3c8556262cea8a17952e',
    '2025-03':'d76650e7919524f1174a73a2419546a40e42fe9a5b773febd2db0a3c32902fad'}
LOG='8bb7382be1e34d842e345a607ba3a386623f0b2d2794b9119283c62a3c466b64'

def owners(pins):
    link=read(R/'jan_event_link29.json',pins,'0ca2363a0b2e5bc9dbdbed6737353a765f6e13c16e00031192d5c8261dd07d77')
    monthly=read(R/'jan_ownership29.json',pins,link['monthly_sha256'])
    index=read(R/'tail_index3108.json',pins,'c2102a68f92a8510d5a76f498316f104d50e558f1b6a7263fb6f2d9617271f7c')
    require(link['closed'] and monthly['closed'] and link['compared']==monthly['processed']==30997,'incomplete')
    with gzip.open(pin(QUEUE/'jan_event_link29.jsonl.gz',pins,link['details_sha256'])) as src:
        issues={r['page_id']:r for r in map(json.loads,src) if r['event_check']=='owner_differs'}
    with gzip.open(pin(QUEUE/'jan_ownership29.jsonl.gz',pins,monthly['detail_sha256'])) as src:
        events={r['page_id']:r['events'] for r in map(json.loads,src) if r['finding']=='owner_differs'}
    with gzip.open(pin(WORK/'january_targets.csv.gz',pins,index['targets_sha256']),'rt',encoding='utf8') as src:
        wanted={int(r['page_id']):r for r in csv.DictReader(src) if int(r['page_id']) in issues}
    require(len(issues)==link['findings']['owner_differs']==167 and issues.keys()==events.keys()==wanted.keys(),'targets')
    pairs=[]
    for pid,t in sorted(wanted.items()):
        e,=events[pid]
        require(pid!=e['page_id'] and e['rev']==issues[pid]['rev']==int(t['rev']),'revision')
        require(e['ts']==t['jan_ts'] and e['ts']<START and t['title'],'unexpected source')
        payload=(e['nbytes'],e['parent'] or 0,e['content_hash'])==(int(t['jan_bytes']),int(t['jan_parent'] or 0),issues[pid]['early_body_sha1'])
        pairs.append(dict(page_id=pid,rev=e['rev'],title=t['title'],nbytes=int(t['jan_bytes']),
                        event_page_id=e['page_id'],event=e,event_payload_matches=payload,
                        route=t['route'],prior=issues[pid]['prior'],batch=issues[pid]['batch']))
    require(len({r['rev'] for r in pairs})==len({r['event_page_id'] for r in pairs})==167,'duplicate owner')
    return pairs

def fetch(con,sql,args):
    result=con.execute(sql,args)
    fields=[f[0] for f in result.description]
    return [dict(zip(fields,row,strict=True)) for row in result.fetchall()]

def roster(con,pins,key):
    rel='' if key=='feb01' else key+'/'
    folder=P/('roster' if not rel else 'roster_'+key)
    guide=read(folder/'verified_directory.json',pins)
    meta=read(R/(rel+'roster_verified.json'),pins,MANIFESTS[key])
    require(meta['complete'],'roster not verified')
    paths=[str(pin(folder/guide['directory']/f,pins,h)) for f,h in sorted(meta['parts'].items())]
    rows=fetch(con,'''select page_id,ns,title,is_redirect,is_wikitext,rev,nbytes
        from read_parquet(?) where page_id in (from ids) or rev in (from revs)
        order by page_id''',[paths])
    require(len(rows)==len({r['page_id'] for r in rows}),'duplicate roster ID')
    return dict(rows=rows,footer=meta['dump_footer'])

def collect(con,pins,pairs):
    ids=sorted(set(v[k] for v in pairs for k in ('page_id','event_page_id')))
    revs=sorted(v['rev'] for v in pairs)
    con.execute('create temp table ids as select unnest(?)::bigint as page_id',[ids])
    con.execute('create temp table revs as select unnest(?)::bigint as rev',[revs])
    result={}
    for key in MANIFESTS:
        result[key]=roster(con,pins,key)
        print(key,len(result[key]['rows']),flush=True)
    activity=[]
    for month,h in EVENTS.items():
        path=pin(P/'events'/(month+'.parquet'),pins,h)
        found=fetch(con,'''select page_id,entity,action,ts::varchar as ts,ns,title,rev,parent,nbytes,
                                   content_hash,created::varchar as created,source_month,source_row
          from read_parquet(?) where ts>=?::timestamp and ts<?::timestamp and
           (page_id in (from ids) or (entity='revision' and parent in (from revs)))
          order by ts,source_row''',[str(path),START,END])
        require(all(r['source_month']==month for r in found),'source month')
        activity.extend(found)
        print(month,len(found),flush=True)
    result['activity']=activity
    titles={v['title'] for v in pairs}|{v['event']['title'] for v in pairs}
    titles.update(r['title'] for r in activity if r['ns']==0)
    for key in MANIFESTS:titles.update(r['title'] for r in result[key]['rows'] if r['ns']==0)
    titles.discard(None)
    with gzip.open(pin(P/'moves27/log.jsonl.gz',pins,LOG)) as src:
        result['logs']=[r for r in map(json.loads,src) if START<=r['at_utc']<CUT and
                        (r['src'] in titles or r['dst'] in titles or r['associated'] in revs)]
    return result

def extract():
    pins={}
    pairs=owners(pins)
    print(len(pairs),Counter(x['event_payload_matches'] for x in pairs),flush=True)
    with duckdb.connect(config={'threads':1,'memory_limit':'650MB','temp_directory':''}) as con:
        evidence=collect(con,pins,pairs)
    return dict(pairs=pairs,evidence=evidence,pins=pins)

def event_clocks(con,pins,pairs):
    """Read just source row ownership and attached creation times, not the full old archive.

    The previous full-month hash receipt authenticates the old extraction. Check metadata
    and row key now, and persist this read separately rather than asserting we rehashed
    complete multi-GB months for the new field.
    """
    monthly=read(R/'jan_ownership29.json',pins,'66f001fdccd6325c16150057791d0fbfa97121f79a383e44efae897852d16fae')
    output={}
    groups=defaultdict(list)
    for p in pairs:groups[p['event']['source_month']].append(p)
    for month,cases in sorted(groups.items()):
        evidence=read(QUEUE/'ownership'/(month+'.json'),pins,monthly['proofs'][month])
        bind=evidence['bind']
        info=read(P/'earlier'/(month+'.json'),pins,bind['metadata'])
        path=P/'earlier'/(month+'.parquet')
        require(info['parquet_sha256']==bind['sha256'] and info['bytes']==path.stat().st_size,'source file drift')
        extracted={r['page_id']:r for r in evidence['rows']}
        for page in sorted(cases,key=lambda p:p['event']['source_row']):
            e=page['event']
            require(extracted[page['page_id']]['events']==[e], 'different event')
            rows=con.execute("""select rev,page_id,ts::varchar,created::varchar
                from read_parquet(?) where source_row=?""",[str(path),e['source_row']]).fetchall()
            require(len(rows)==1 and rows[0][:3]==(e['rev'],e['page_id'],e['ts']),'wrong source row')
            created=rows[0][3]
            output[str(page['page_id'])]=dict(source_month=month,source_row=e['source_row'],
                rev=e['rev'],event_page_id=e['page_id'],created=created,ts=e['ts'],
                created_after_revision=None if created is None else created>e['ts'],
                created_at_or_after_opening=None if created is None else created>=CUT)
    require(len(output)==167,'missing source rows')
    return output

def clock_extract():
    pins={}
    pairs=owners(pins)
    with duckdb.connect(config={'threads':1,'memory_limit':'300MB','temp_directory':''}) as con:
        clocks=event_clocks(con,pins,pairs)
    return dict(clocks=clocks,pins=pins)

def indexed(roster_rows):
    ids={}; heads=defaultdict(list)
    for r in roster_rows:
        require(r['page_id'] not in ids,'duplicate roster page')
        ids[r['page_id']]=r
        heads[r['rev']].append(r['page_id'])
    return ids,heads

def roster_view(p,ledger):
    ids,heads=ledger
    a=ids.get(p['page_id']); b=ids.get(p['event_page_id'])
    holders=sorted(heads.get(p['rev'],[]))
    exact=(holders==[p['page_id']] and a['title']==p['title'] and a['ns']==0
           and a['is_redirect'] is False and a['is_wikitext'] is True and a['nbytes']==p['nbytes'])
    return dict(exact_candidate=exact,heads=holders,candidate=a,other=b)

def classify(pre):
    """No available operation has both owner IDs and proves this revision was transferred.

    Do not use February rosters, later children, creation metadata or absence from
    a later export to select or reject a January owner.
    """
    if not (pre['dec01']['exact_candidate'] and pre['jan23']['exact_candidate']):
        return 'unresolved','roster_not_exact'
    if pre['direct_children']:
        return 'unresolved','observed_child_revision'
    if pre['page_actions']:
        return 'unresolved','observed_state_change'
    if pre['later_revisions']:
        return 'unresolved','observed_later_revision'
    if pre['title_or_revision_logs']:
        return 'unresolved','log_requires_review'
    return 'corroborated_only','two_matching_rosters_no_observed_change'

def period(p,events,start,stop):
    """Distinguish occurrences of a page action from a child revision on a third ID."""
    owner_ids={p['page_id'],p['event_page_id']}
    rows=[e for e in events if start<=e['ts']<stop]
    own=[e for e in rows if e['page_id'] in owner_ids]
    actions=[e for e in own if e['entity']=='page']
    revisions=[e for e in own if e['entity']=='revision']
    children=[e for e in rows if e['entity']=='revision' and e['parent']==p['rev']]
    return dict(page_actions=actions,later_revisions=revisions,direct_children=children)

def build_rows(inputs,clocks):
    data=inputs['evidence']
    ledgers={k:indexed(data[k]['rows']) for k in MANIFESTS}
    rows=[]
    for p in inputs['pairs']:
        pre=period(p,data['activity'],START,CUT)
        pre.update({k:roster_view(p,ledgers[k]) for k in ('dec01','jan23')})
        # Do not use event-owner retroactive titles or February evidence as a pre-cutoff key.
        names={p['title']}
        for k in ('dec01','jan23'):
            for key in ('candidate','other'):
                entry=pre[k][key]
                if entry and entry['ns']==0:names.add(entry['title'])
        pre['title_or_revision_logs']=[e for e in data['logs'] if START<=e['at_utc']<CUT and
            (e['src'] in names or e['dst'] in names or e['associated']==p['rev'])]
        status,reason=classify(pre)
        post=period(p,data['activity'],CUT,END)
        post['feb01']=roster_view(p,ledgers['feb01'])
        clock=clocks['clocks'][str(p['page_id'])]
        require(all(clock[k]==p['event'][k] for k in ('rev','ts','source_month','source_row'))
                and clock['event_page_id']==p['event_page_id'],'wrong clock evidence')
        rows.append(dict(p,pre=pre,post=post,assessment=status,reason=reason,retrospective_clock=clock))
    return rows

def metrics(rows):
    def count(pred):return sum(bool(pred(r)) for r in rows)
    return dict(
        count=len(rows),assessment=Counter(r['assessment'] for r in rows),
        reasons=Counter(r['reason'] for r in rows),
        event_payload_matches=count(lambda r:r['event_payload_matches']),
        event_name_and_ns_match=count(lambda r:r['event']['title']==r['title'] and r['event']['ns']==0),
        dated_rosters=dict(
            december_exact=count(lambda r:r['pre']['dec01']['exact_candidate']),
            january_exact=count(lambda r:r['pre']['jan23']['exact_candidate']),
            both_exact=count(lambda r:all(r['pre'][k]['exact_candidate'] for k in ('dec01','jan23'))),
            january_other_exists=count(lambda r:r['pre']['jan23']['other']),
            january_other_redirect=count(lambda r:(r['pre']['jan23']['other'] or {}).get('is_redirect'))),
        pre_action_pages={action:count(lambda r:any(e['action']==action for e in r['pre']['page_actions']))
                          for action in ('move','delete','merge','restore')},
        pre_evidence={k:count(lambda r:r['pre'][k]) for k in ('direct_children','page_actions',
                                                              'later_revisions','title_or_revision_logs')},
        post_only=dict(february_exact=count(lambda r:r['post']['feb01']['exact_candidate']),
            february_original_revision_not_head=count(lambda r:not r['post']['feb01']['heads']),
            direct_children=count(lambda r:r['post']['direct_children']),
            child_in_candidate=count(lambda r:any(e['page_id']==r['page_id'] for e in r['post']['direct_children'])),
            child_in_other=count(lambda r:any(e['page_id']==r['event_page_id'] for e in r['post']['direct_children'])),
            action_pages={action:count(lambda r:any(e['action']==action for e in r['post']['page_actions']))
                          for action in ('move','delete','merge','restore')},
            page_actions=count(lambda r:r['post']['page_actions']),
            later_revisions=count(lambda r:r['post']['later_revisions'])),
        retrospective=dict(creation_later_than_revision=count(lambda r:r['retrospective_clock']['created_after_revision']),
            creation_at_or_after_opening=count(lambda r:r['retrospective_clock']['created_at_or_after_opening']),
            missing_creation=count(lambda r:r['retrospective_clock']['created'] is None)))

PROFILE=WORK/'jan_owner_evidence29.json.gz'
CLOCKS=WORK/'jan_owner_clocks29.json.gz'

def encode(x):
    return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()

def verify_or_write(path,raw,checking):
    if path.exists() or checking:
        require(path.read_bytes()==raw, 'output differs '+str(path))
        return
    with path.open('xb') as f:f.write(raw)
    require(path.read_bytes()==raw,'readback failed')

def projection(f,producer,check,full):
    if full or not f.exists():
        values=producer()
        verify_or_write(f,gzip.compress(encode(values),mtime=0),check)
    with gzip.open(f) as src:
        return json.load(src)

def main():
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check',action='store_true',help='compare frozen extracts and outputs without writing')
    parser.add_argument('--rescan',action='store_true',help='also repeat roster and activity extraction')
    args=parser.parse_args()
    if args.check:require(OUT.is_file() and PATHS.is_file() and PROFILE.is_file() and CLOCKS.is_file(),'missing frozen inputs')
    source=projection(PROFILE,extract,args.check,args.rescan)
    clocks=projection(CLOCKS,clock_extract,args.check,args.rescan)
    pins={}
    expected=owners(pins)
    require(source['pairs']==expected,'different targets')
    require(all(all(values['pins'].get(k)==v for k,v in pins.items()) for values in (source,clocks)),
            'different queue inputs')
    pin(PROFILE,pins)
    pin(CLOCKS,pins,'1c59e6cbe941cebd942db08b252b3368a03c9ef97c4bd0a30577a48cbf286f96')
    pin(Path(__file__).resolve(),pins)
    pin(D/'tail_january.py',pins)
    rows=build_rows(source,clocks)
    require(len(rows)==len({p['page_id'] for p in rows})==167,'wrong number of records')
    verify_or_write(PATHS,gzip.compress(b''.join(encode(p)+b'\n' for p in rows),mtime=0),args.check)
    with gzip.open(PATHS) as src:require(list(map(json.loads,src))==rows,'details failed validation')
    summary=metrics(rows)
    report=dict(inputs=pins,summary=summary,evidence_sha256=digest(PROFILE),clocks_sha256=digest(CLOCKS),
        key_results=[dict(page_id=r['page_id'],event_page_id=r['event_page_id'],rev=r['rev'],
                  assessment=r['assessment'],reason=r['reason'],source_month=r['event']['source_month'],
                  source_row=r['event']['source_row'],prior=r['prior']) for r in rows],
        by_route={k:metrics([r for r in rows if r['route']==k]) for k in sorted({r['route'] for r in rows})},
        by_revision_month=Counter(p['event']['source_month'] for p in rows),
        source_revision_bounds=[min(p['event']['ts'] for p in rows),max(p['event']['ts'] for p in rows)],
        fields=sorted(rows[0].keys()),details=PATHS.relative_to(D).as_posix(),details_sha256=digest(PATHS),
        confirmed_owner_transfers=0,
        windows=dict(start_inclusive_utc=START,opening_exclusive_utc=CUT,post_stop_exclusive_utc=END),
        roster_footers={k:source['evidence'][k]['footer'] for k in MANIFESTS},
        notes=[
            'Scope is exactly the 167 January disagreements. No automatic eligibility decision, page-ID substitution, or visit transfer.',
            'Record a transfer as confirmed only with a dated explicit assignment of this revision between the two page IDs. The available events and title logs do not directly attest to this.',
            'Corroborated only means identical unique candidate head in December and January with no observed linked activity in the pre-opening window. A name or operation hit is held for review.',
            'Earlier source months were checked at the target row only. The gap from that row to December is outside the activity search. Silence does not imply continuous survival.',
            'Chronology fields were retrieved by signed source-month metadata and original row number, checking page ID, revision and time. No fresh whole-file checksum of those earlier months was taken.',
            'The creation timestamp on the 2026-11 event series is retrospective. A timestamp after opening is incompatible with using it as proof of a pre-opening creation. It does not date reassignment.',
            'February and March evidence and retrospective clocks are comparison only. A later missing head does not imply a deletion. Different name or ID alone does not prove reassignment.',
            'Use --check to compare the stored evidence with these outputs, --check --rescan to additionally repeat extraction from underlying local files.'],
        integrated=False,draw_allowed=False,eligibility_changed=False,post_used_for_selection=False)
    raw=(json.dumps(report,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode()
    verify_or_write(OUT,raw,args.check)
    print(summary,digest(OUT),flush=True)

if __name__=='__main__':main()
