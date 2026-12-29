"""Cross-check the 1,329 stable-roster IDs without changing the sampling population."""
import argparse,csv,gzip,hashlib,json,re,sys
from collections import Counter,defaultdict
from pathlib import Path
D=Path(__file__).resolve().parent
P=D/'private'
R=D/'results'
WORK=P/'tail3108'

def require(ok,msg):
    if not ok:raise ValueError(msg)
def digest(file):
    with file.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def pin(file,pins,expected=None):
    h=digest(file)
    require(expected is None or h==expected,'digest mismatch: '+file.name)
    pins[file.relative_to(D).as_posix()]=h
    return file
def read(file,pins,expected=None):
    return json.loads(pin(file,pins,expected).read_bytes())

OPEN='2025-02-01'
START='2024-12-01'
OUT=R/'stable_identity29.json'
DETAILS=WORK/'stable_identity29.jsonl.gz'
EXTRACT=WORK/'stable_identity29_source.json.gz'
LOGS=WORK/'stable_identity29_logs.json.gz'
ROSTERS=WORK/'stable_identity29_rosters.json.gz'
MAPPING={'queue_review29':'f663670fe27a0b1d7db87b42d0ec6fb255366df0cce55f4c6a84d4419d79f649',
    'queue_jan_evidence29':'ba74283806f5d73eef992864a672f9e9982749b9bab730976d0c0cfc001b3f04',
    'queue_map29':'8ad244351aa3252ff3bd3615bf84bffa554bba347bf19049a104c511c51ef8e8',
    'queue_jan_read29':'5068d3390f84300a6fdab337cac2007d19e54cc2eea9a414c5cea098a679a2ff',
    'moves27':'be6f83dd6c7ca8d9b58feb66ac814c684a8dd047ca1c25aa7adfa1eb86ef9700'}
MANIFESTS={'dec01':'b28330f8b668317f6799117708e043a97c215432ea0f90cf84b93eeb2c0c7b5f',
           'jan23':'26468c6be4695f5ca06e946d476e372b704309b36a5e2e874f07df75f32a2c95'}
EXTRA={'2024-12':'88ceb428f7025e2111a85e5554d249c59d32b9892e91e24bcaa6840b90bc8761',
       '2025-01':'60222498cdd78d41425d27ae40522770a76f8f162d1a70cb2c181fa0185650b6'}
CATALOG='9cca13869e1b5123982b42cbc6a8882eadc4726d50b21e55ae051bbb72a3c5eb'

def encoded(value):
    return (json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False)+'\n').encode()

def write_once(p,data,check=False):
    if not check and not p.exists():
        with p.open('xb') as f:f.write(data)
    require(p.read_bytes()==data,'bytes differ '+str(p))

def checked_rows(file,pins,h,n):
    with gzip.open(pin(file,pins,h),'rb') as src:records=list(map(json.loads,src))
    d={r['page_id']:r for r in records}
    require(len(d)==len(records)==n,'unexpected ID multiplicity')
    return d

def inputs():
    pins={}
    reports={k:read(R/(k+'.json'),pins,h) for k,h in MAPPING.items()}
    q=checked_rows(WORK/'queue_review29.jsonl.gz',pins,reports['queue_review29']['details_sha256'],3869)
    m=checked_rows(WORK/'queue_map29.jsonl.gz',pins,reports['queue_map29']['data_sha256'],3869)
    x=checked_rows(WORK/'queue_jan29/evidence.jsonl.gz',pins,reports['queue_jan_evidence29']['details_sha256'],1329)
    b=checked_rows(WORK/'queue_jan29/checked.jsonl.gz',pins,reports['queue_jan_read29']['details_sha256'],1329)
    require(x.keys()==b.keys()=={k for k,r in q.items() if r['group']=='stable_rosters'},'different selection')
    for pid,row in x.items():
        stub=row['stub'];event,=row['events']
        require(row['rev']==b[pid]['rev']==stub['rev']==m[pid]['jan_rev']==m[pid]['dec_rev']==event['rev'],'revision discrepancy')
        require(m[pid]['stable'] and m[pid]['dec_ordinary'] and m[pid]['jan_ordinary'] and
               m[pid]['jan_title']==stub['title'] and m[pid]['jan_bytes']==stub['nbytes'],'roster fields')
        require(b[pid]['verified'] and int(b[pid]['digest'],36)==int(stub['digest'],36)
               and b[pid]['parent']==stub['parent']==event['parent'] and b[pid]['ts']==stub['ts']==event['ts']<='2024-12-03 16:12:45','body metadata')
        require(row['alternate_rev']==m[pid]['opening_rev'] and q[pid]['event']==row['event_check'],'origin')
    return x,pins,reports

def query(c,sql,args):
    cur=c.execute(sql,args)
    names=[r[0] for r in cur.description]
    return [dict(zip(names,r,strict=True)) for r in cur.fetchall()]

def connect():
    from tail_january import duckdb
    return duckdb.connect(config={'threads':1,'memory_limit':'480MB','temp_directory':''})

def event_input(pins):
    catalog=pin(R/'earlier_months.csv',pins,CATALOG)
    with catalog.open(encoding='utf-8-sig') as f:inventory=list(csv.DictReader(f))
    require(len(inventory)==287,'source count')
    records=[]
    for ent in inventory:
        month=ent['input'].split('.')[2]
        path=P/'earlier'/(month+'.parquet')
        require(month==path.stem and path.stat().st_size==int(ent['bytes']) and path.stat().st_mtime_ns<=catalog.stat().st_mtime_ns,
                'earlier source length or time '+month)
        records.append((month,path))
    for m,h in EXTRA.items():records.append((m,pin(P/'events'/(m+'.parquet'),pins,h)))
    require([m for m,_ in records]==[f'{2001+i//12}-{i%12+1:02d}' for i in range(289)],'missing source month')
    return records

def extract(x,pins):
    tables=event_input(pins)
    wanted=sorted({k for r in x.values() for k in [r['rev'],r['stub']['parent'],r['alternate_rev']] if k})
    heads=sorted({v['rev'] for v in x.values()})
    ids=sorted(set(x)|{v['events'][0]['page_id'] for v in x.values()})
    require(len(heads)==1329 and len(wanted)==2711,'reference count')
    oldest=min(v['stub']['ts'][:7] for v in x.values())
    rows=[]
    with connect() as c:
        for key,values in [('wanted',wanted),('heads',heads),('ids',ids)]:
            c.execute('create temp table '+key+' as select unnest(?)::bigint as value',[values])
        for i,(month,path) in enumerate(tables):
            s=path.stat()
            sql='select file_row_number as pos from read_parquet(?,file_row_number=true) where rev in (select value from wanted)'
            if month>=oldest:sql+=' or parent in (select value from heads)'
            if month>=START[:7]:sql+=' or page_id in (select value from ids)'
            positions=[e[0] for e in c.execute(sql,[str(path)]).fetchall()]
            if positions:
                for j in range(0,len(positions),8):
                    group=sorted(positions)[j:j+8]
                    clause=' or '.join('file_row_number=?' for _ in group)
                    items=query(c,"""select page_id,entity,action,ts::varchar as ts,ns,title,rev,parent,source_month,source_row,
                                nbytes,content_hash as digest,created::varchar as created
                                from read_parquet(?,file_row_number=true) where """+clause,[str(path),*group])
                    require(len(items)==len(group),'lost source positions')
                    for event in items:
                        require(event['source_month']==month and event['ts'][:7]==month and event['ts']<OPEN,'event month')
                        # The retrospective creation stamp is excluded from decisions and files.
                        event.pop('created')
                    rows.extend(items)
            require(s.st_size==path.stat().st_size and s.st_mtime_ns==path.stat().st_mtime_ns,'source changed')
            if i%12==0 or i==288:print(month,len(rows),flush=True)
    rows.sort(key=lambda r:(r['source_month'],r['source_row']))
    return dict(inputs=pins,rows=rows)

def decode_field(data,key):
    m=re.search(rb'"'+key+rb'";s:(\d+):"',data)
    if m:
        last=m.end()+int(m[1])
        if data[last:last+2]==b'";':return data[m.end():last].decode().replace(' ','_')

def decode_number(data,key):
    m=re.search(rb'"'+key+rb'";(?:i:|s:\d+:")(\d+)',data)
    return int(m[1]) if m else None

def revision_action(data):
    m=re.search(rb'"5::ids";a:(\d+):\{([^}]+)\}',data)
    if not m:return []
    items=re.findall(rb'i:(\d+);(?:i:|s:\d+:")(\d+)"?;',m[2])
    if [int(k) for k,_ in items]!=list(range(int(m[1]))):return []
    return [int(v) for _,v in items]

def logs(x,pins,source):
    import xml.etree.ElementTree as ET
    path=pin(P/'moves27'/'enwiki-20250201-pages-logging27.xml.gz',pins,source['source_sha256'])
    names={r['stub']['title'] for r in x.values()}
    refs={v['rev'] for v in x.values()}
    rows=[];stats=Counter();first=None;last=None
    with gzip.open(path,'rb') as f:
        rest=b''
        while piece:=f.read(1<<20):
            segments=(rest+piece).split(b'</logitem>')
            rest=segments.pop()
            for section in segments:
                stats['seen']+=1
                if not any(k in section for k in [b'<type>delete</type>',b'<type>move</type>',b'<type>merge</type>',b'<type>import</type>']):continue
                t=section.split(b'<timestamp>',1)[1].split(b'</timestamp>',1)[0][:19].decode().replace('T',' ')
                if not '2024-04-17'<=t<OPEN:continue
                first=min(t,first or t);last=max(t,last or t)
                node=ET.fromstring(section[section.index(b'<logitem>'):]+b'</logitem>')
                kind=node.findtext('type');action=node.findtext('action')
                params=(node.findtext('params') or '').encode()
                src=(node.findtext('logtitle') or '').replace(' ','_')
                dst=decode_field(params,b'4::target') if kind=='move' else decode_field(params,b'4::dest') if kind=='merge' else None
                revs=[]
                if kind=='delete' and action=='revision':
                    stats['revision_actions']+=1
                    revs=revision_action(params)
                    if not revs:stats['revision_ids_unavailable']+=1
                if kind in ('move','merge') and not dst:stats[kind+'_no_target']+=1
                associated=decode_number(params,b'associated_rev_id')
                merged=decode_number(params,b'6::mergerevid')
                hits=sorted(refs.intersection(revs))
                if src in names or dst in names or associated in refs or merged in refs or hits:
                    rows.append(dict(log_id=int(node.findtext('id')),at=t,kind=kind,op=action,src=src,dst=dst,
                                     associated=associated,merged=merged,revision_ids=hits))
    require(stats['seen']==source['raw_rows'],'log row count')
    rows.sort(key=lambda r:(r['at'],r['log_id']))
    return dict(inputs=pins,stats=stats,first=first,last=last,rows=rows)

ROSTER_QUERY=r"""
sys.path.insert(0,'runtime/python313')
import duckdb
q=duckdb.connect(config={'threads':2,'memory_limit':'3200MB','temp_directory':''}).execute
def query(sql,args):
    c=q(sql,args)
    names=[k[0] for k in c.description]
    return [dict(zip(names,r)) for r in c.fetchall()]
q('create temp table ids as select unnest(?)::bigint as page_id',[args['ids']])
q('create temp table revs as select unnest(?)::bigint as rev',[args['revs']])
q('create temp table titles as select unnest(?)::varchar as title',[args['titles']])
result={}
for n,h in args['roster'].items():
    folder=root/'rosters'/n
    path=folder/'roster_verified.json'
    assert digest(path)==h
    roster=json.loads(path.read_bytes())
    assert roster['complete']
    files=[]
    for part,h in roster['parts'].items():
        p=folder/part
        assert digest(p)==h
        files.append(str(p))
    result[n]=query('''select page_id,rev,ns,title,nbytes,is_redirect,is_wikitext
      from read_parquet(?) where page_id in (from ids) or rev in (from revs)
      or (ns=0 and title in (from titles)) order by page_id''',[files])
    result[n+'_bounds']=q('select min(page_id),max(page_id),count(*) from read_parquet(?)',[files]).fetchone()
    assert result[n+'_bounds'][-1]==roster['rows']
files=[]
for m,h in args['months'].items():
    p=root/'partitions'/'events'/(m+'.parquet')
    assert digest(p)==h
    files.append(str(p))
result['events']=query('''select page_id,entity,action,ts::varchar as ts,ns,title,rev,parent,source_month,source_row
    from read_parquet(?) where ts>='2024-12-01' and ts<'2025-02-01' and
    (page_id in (from ids) or (entity='revision' and parent in (from revs)) or
    (ns=0 and title in (from titles))) order by source_month,source_row''',[files])
print(json.dumps(result))
"""

def roster(x):
    from tail_frame_store29 import execute
    ids=sorted(set(x)|{v['events'][0]['page_id'] for v in x.values()})
    refs=sorted({r['rev'] for r in x.values()})
    names=sorted({r['stub']['title'] for r in x.values()})
    args=dict(ids=ids,revs=refs,titles=names,roster=MANIFESTS,months=EXTRA)
    return dict(query=hashlib.sha256(ROSTER_QUERY.encode()).hexdigest(),inputs=MAPPING,keys=hashlib.sha256(encoded(args)).hexdigest(),
                data=execute('gpu04',ROSTER_QUERY,args))

def index(rows,key):
    answer=defaultdict(list)
    for row in rows:answer[row[key]].append(row)
    return answer

def event_checks(t,a):
    pid=t['page_id'];ev=t['events'][0];v=t['stub']
    require(a['page_id']==pid and a['rev']==t['rev'] and a['ns']==0 and a['is_redirect'] is False and a['is_wikitext']
            and a['nbytes']==v['nbytes'] and a['title']==v['title'],'roster head')
    return dict(owner=ev['page_id']==pid,name=ev['title']==v['title'],namespace=ev['ns']==0,
        same_digest_and_size=ev['nbytes']==v['nbytes'] and ev['content_hash']==v['digest'])

def period_actions(t,by_id,by_parent,by_name):
    pid=t['page_id'];stamp=t['stub']['ts'];rev=t['rev']
    owner=t['events'][0]['page_id']
    own=by_id.get(pid,[])
    # The December roster finished partway through December 3. The target
    # itself, when counted in the replay, must not act as its own successor.
    same=[r for r in own if r['ts']>=stamp and r['rev']==rev and r['entity']=='revision']
    if stamp>=START and owner==pid:
        require(len(same)==1 and same[0]['ts']==stamp,'revision not confirmed in December')
    later=[r for r in own if r['ts']>=stamp and r not in same]
    competing=[r for r in by_name.get(t['stub']['title'],[]) if r['page_id']!=pid and r['ns']==0 and r['ts']>=stamp]
    other=[r for r in by_id.get(owner,[]) if r['ts']>=stamp and r['rev']!=rev] if owner!=pid else []
    return dict(own_events=len(own),head_observed=len(same),own_after_or_tied=later,other_title_claims=competing,
                other_id_events=other,children=by_parent.get(rev,[]))

def disposition(inputs,activity,logs,other):
    """Separate version identity evidence, content availability and historical ownership."""
    if activity['children'] or activity['other_title_claims'] or activity['own_after_or_tied']:
        return 'change_or_competitor'
    if any(r['kind'] in ('move','merge','import') or (r['kind']=='delete' and r['op']!='revision') for r in logs):
        return 'title_or_lifetime_log'
    if not inputs['owner']:
        return ('other_owner_also_observed' if other or activity['other_id_events']
                else 'other_owner_not_observed_in_window')
    if not inputs['name'] or not inputs['namespace']:return 'name_or_space_review'
    if logs:return 'visibility_or_title_log'
    return 'aligned_observed_identity'

def join(x,roster_data,log_entries):
    names=defaultdict(list);revisions=defaultdict(list)
    for record in log_entries:
        for title in {record['src'],record['dst']}-{None}:names[title].append(record)
        for rev in {record['associated'],record['merged'],*record['revision_ids']}-{None}:revisions[rev].append(record)
    tables={}
    for name in MANIFESTS:
        rows=roster_data[name]
        tables[name]=(index(rows,'page_id'),index(rows,'rev'),index([r for r in rows if r['ns']==0],'title'))
    events=roster_data['events']
    require(all(START<=e['ts']<OPEN for e in events),'later event in evidence')
    idx=(index(events,'page_id'),index([r for r in events if r['entity']=='revision'],'parent'),index(events,'title'))
    output=[]
    for pid,t in sorted(x.items()):
        ev=t['events'][0];owner=ev['page_id'];v=t['stub'];rev=t['rev'];name=v['title'];other={};roles={}
        for k,(pages,holders,titles) in tables.items():
            head,=pages[pid]
            require([head]==holders[rev]==titles[name],'ambiguous roster link')
            roles[k]=event_checks(t,head)
            if owner!=pid and pages.get(owner):
                alt,=pages[owner];other[k]=alt
        require(roles['dec01']==roles['jan23'],'roster mismatch')
        identity=roles['jan23']
        activity=period_actions(t,*idx)
        hits={z['log_id']:z for z in names[name]+revisions[rev] if z['at']>=v['ts']}
        related=sorted(hits.values(),key=lambda r:(r['at'],r['log_id']))
        recent=[z for z in related if z['at']>=START]
        status=disposition(identity,activity,recent,other)
        output.append(dict(page_id=pid,rev=rev,ts=v['ts'],parent=v['parent'],title=name,other_id=owner if owner!=pid else None,
             in_fixed=t['in_fixed'],source_event=t['event_check'],annual_relation=t['opening_relation'],
             position=status,other_roster_hits=other,period=activity,identity=identity,
             exact_revision_log_ids=[r['log_id'] for r in related if rev in r['revision_ids']],
             pre_dec_log_ids=[r['log_id'] for r in related if r['at']<START],
             period_log_ids=[r['log_id'] for r in recent],alternate_annual_revision=t['alternate_rev']))
    return output
def reason(row,moves):
    if row['other_id'] is not None:return row['position']
    if row['position']=='name_or_space_review':
        return 'exact_move_before_december' if moves else 'unexplained_name_change'
    if row['position']!='aligned_observed_identity':return row['position']
    if row['annual_relation']=='different_revision':return 'annual_revision_conflict'
    if row['annual_relation']=='same_revision_needs_review':return 'same_head_prior_review'
    if row['annual_relation']=='same_revision_unreadable':return 'aligned_identity_annual_body_missing'
    raise ValueError('unexpected annual relation')

def enrich(rows,x,logs):
    related=defaultdict(list)
    for row in rows:
        if row['other_id'] in x:related[row['other_id']].append(row['page_id'])
    by_log={r['log_id']:r for r in logs}
    require(len(by_log)==len(logs),'ambiguous log id')
    for row in rows:
        t=x[row['page_id']];ev=t['events'][0]
        moves=[i for i in row['pre_dec_log_ids'] if by_log[i]['kind']=='move'
               and by_log[i]['src']==ev['title'] and by_log[i]['dst']==row['title'] and
                   by_log[i]['associated']==row['rev'] and ev['ns']==0 and row['ts']<=by_log[i]['at']<START]
        row['evidence']=reason(row,moves);row['exact_move_logs']=moves
        row['other_stable_claimants']=sorted(related[row['page_id']])
        row['latest_conflict_matches_annual']=False
        if row['period']['own_after_or_tied']:
            differing=row['period']['own_after_or_tied']
            stamp=max(e['ts'] for e in differing)
            latest=[e['rev'] for e in differing if e['ts']==stamp and e['entity']=='revision']
            row['latest_conflict_matches_annual']=latest==[row['alternate_annual_revision']]
        if row['other_id'] in x:
            other=x[row['other_id']]
            require(other['alternate_rev']==row['rev'],'cross-reference differs')
            row['cross_reference']=dict(page_id=row['other_id'],roster_rev=other['rev'],annual_rev=other['alternate_rev'],
                                        title=other['stub']['title'])
        if row['other_roster_hits']:
            early,late=[row['other_roster_hits'][k] for k in ('dec01','jan23')]
            require(early==late and early['rev']!=row['rev'],'other holder unstable')
            row['other_role']=('main_redirect' if early['ns']==0 and early['is_redirect'] else
                   'main_ordinary' if early['ns']==0 else 'other_namespace')
        elif row['other_id'] is not None:row['other_role']='absent_from_both'

def summary(rows):
    def metric(z):
        return dict(count=len(z),classification=Counter(r['evidence'] for r in z),
                    stable_id_december_head_events=sum(r['period']['head_observed'] for r in z),
                    other_owner_roles=Counter(r['other_role'] for r in z if 'other_role' in r),
                    exact_revision_log_pages=sum(bool(r['exact_revision_log_ids']) for r in z),
                    action_in_december_january=sum(bool(r['period_log_ids']) for r in z),
                    later_or_tied_events=sum(bool(r['period']['own_after_or_tied']) for r in z),
                    later_or_tied_matching_annual=sum(r['latest_conflict_matches_annual'] for r in z))
    return dict(all=metric(rows),fixed=metric([r for r in rows if r['in_fixed']]),
        missing_event_payload=metric([r for r in rows if not r['identity']['same_digest_and_size']]),
        with_event_payload=metric([r for r in rows if r['identity']['same_digest_and_size']]),
        by_previous={k:metric([r for r in rows if r['source_event']==k]) for k in sorted({r['source_event'] for r in rows})},
        pairs=[[r['page_id'],r['other_id'],r['rev']] for r in rows if r.get('cross_reference')],
        later_ids=[r['page_id'] for r in rows if r['period']['own_after_or_tied']],
        exact_moves=[r['page_id'] for r in rows if r['exact_move_logs']])

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check',action='store_true')
    parser.add_argument('--verify-rosters',action='store_true',help='repeat approved read-only GPU04 lookup')
    parser.add_argument('--verify-log',action='store_true',help='repeat local compressed operation-log check')
    parser.add_argument('--supplement',action='store_true',help='independent slow local all-month query, not used in primary report')
    args=parser.parse_args()
    x,pins,docs=inputs()
    if args.supplement:
        doc=extract(x,pins)
        write_once(EXTRACT,gzip.compress(encoded(doc),mtime=0),args.check)
        print('supplement',digest(EXTRACT));return
    if args.verify_rosters:
        write_once(ROSTERS,gzip.compress(encoded(roster(x)),mtime=0),args.check)
    if args.verify_log:
        write_once(LOGS,gzip.compress(encoded(logs(x,dict(pins),docs['moves27'])),mtime=0),args.check)
    pin(ROSTERS,pins,'d1ac087847a4b5400353b2f71923c105f4a3bd598a8601e26b627573f17291bc')
    pin(LOGS,pins,'18a7c80480f5cdf42956f781491e9ba561bbd6fdcb1792f569f3b81b34833832')
    stored=json.loads(gzip.decompress(ROSTERS.read_bytes()))
    require(stored['inputs']==MAPPING and stored['query']==hashlib.sha256(ROSTER_QUERY.encode()).hexdigest(),'roster evidence')
    prior=json.loads(gzip.decompress(LOGS.read_bytes()))
    require(prior['inputs'][next(k for k in prior['inputs'] if k.endswith('pages-logging27.xml.gz'))]==docs['moves27']['source_sha256'],'log source')
    rs=stored['data']
    data=join(x,rs,prior['rows'])
    enrich(data,x,prior['rows'])
    stats=summary(data)
    require(len(data)==1329 and stats['missing_event_payload']['count']==1225 and
            sum(stats['all']['other_owner_roles'].values())==92,'unexpected group sizes')
    write_once(DETAILS,gzip.compress(b''.join(encoded(r) for r in data),mtime=0),args.check)
    result=dict(summary=stats,details_sha256=digest(DETAILS),details=DETAILS.relative_to(D).as_posix(),
                script=digest(Path(__file__).resolve()),inputs=pins,rosters=MANIFESTS,events=EXTRA,
                roster_bounds={k:rs[k+'_bounds'] for k in MANIFESTS},roster_rows={k:len(rs[k]) for k in MANIFESTS},
                log_scope=dict(stats=prior['stats'],observed_first=prior['first'],observed_last=prior['last'],
                    matched_rows=len(prior['rows']),filtered_start='2024-04-17'),
                observed_events=len(rs['events']),opening_exclusive_utc=OPEN,window_start_utc=START,
                integrated=False,draw_allowed=False,eligibility_changed=False,pre_opening_evidence_only=True,
                limits=[
                 'Stable identity evidence is conditional on two dated, uniquely matching page-table heads and the observed event/log window. No claim of continuous lifetime or eligibility.',
                 'Revision owner and event title can be retrospectively reconstructed. Alternate head IDs are retained. Absent IDs or title matches do not demonstrate a transfer.',
                 'Two rows can share a cross-reference. Pairs list the dated roster ID, alternate event ID, and the same revision in the alternate annual record. No ID or traffic substitution.',
                 'January body and stub come from one export. A missing monthly length or digest is not an independent content match.',
                 'A matching move needs source, destination and associated revision. Other title hits alone are not proof. Only available fields in log volume 27 were inspected. Revision actions need not disclose targets.',
                 'Parent and child checks use target metadata and pre-opening December/January events. No supplementary long-range scan or later event contributes to this report.'])
    write_once(OUT,encoded(result),args.check)
    print(stats['all'],stats['missing_event_payload'],stats['pairs'],digest(OUT))
if __name__=='__main__':main()
