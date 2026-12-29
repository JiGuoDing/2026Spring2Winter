"""Re-read the 28 archived January bodies separately from historical ownership.
Local only. --extract writes an immutable narrow event extract. --check replays the proof.
"""
from base import D,R,P,sha
from jan_ranges import read,encoded,digest,save
from collections import Counter,defaultdict
from tail_january import duckdb
import csv,json,gzip,sys
HOME=P/'tail3108'
EXTRACT=HOME/'conflict_body29_events.json.gz'
DETAIL=HOME/'conflict_body29.jsonl.gz'
OUT=R/'conflict_body29.json'
PINS={
 'opening_late29_040':'77d30fb313443041c97a1966117ec96c2582ebd199b7c5177044db678f1634dc',
 'jan_owner_path29':'d08c909c09f4da532ce13ee3e036202ebb035c3ab341baa14f1e26a779ae4b92',
 'tail_ties29':'9c7844d92046a8fc351186826c7ba83fe32b7f007cd91ecc194cc0256ad6f319',
 'reverse_opening29':'6f722b59cee338c807ae566cf131032f0a258dd912a17aff42b22c50a3ee47e5',
 'pending_api29':'9bf006acb14885f0eb1bc3e1a1d8ed24a2bd4a76ea19044c2ae7d90a5361c147',
 'queue_map29':'8ad244351aa3252ff3bd3615bf84bffa554bba347bf19049a104c511c51ef8e8'}
CODE={'pending_api29.py':'fc098453e82ee6b51b0ddf7a36c1b1e9e1dd9c738836678e228053bbc6f3185c',
      'jan_repair_verify.py':'e4fdd6b1e7aa868a56efd0fb8dfbc392ae21f0b18a00b1fd0157b443bed4a9dc',
      'redirect_source.py':'a69549aa93ad96caf1679ad26debbbb199cc97bc9037d69fd06677212e8a9901'}
CATALOG='9cca13869e1b5123982b42cbc6a8882eadc4726d50b21e55ae051bbb72a3c5eb'
START='2024-12-01 00:00:00'
CUT='2025-02-01 00:00:00'
LOG='8bb7382be1e34d842e345a607ba3a386623f0b2d2794b9119283c62a3c466b64'
def get(name):
    return read(R/(name+'.json'))
def rows(name,hash_):
    path=HOME/name
    assert sha(path)==hash_
    with gzip.open(path) as stream:return list(map(json.loads,stream))
def inputs():
    assert __debug__
    for name,h in PINS.items():assert sha(R/(name+'.json'))==h
    for file,h in CODE.items():assert sha(D/file)==h
    from pending_api29 import old_data
    previous=[r['previous'] for r in rows('supplement29/opening_late29_040.jsonl.gz',
           get('opening_late29_040')['ledger_sha256']) if r['finding']=='prior_conflict']
    assert len(previous)==len({r['page_id'] for r in previous})==len({r['rev'] for r in previous})==28
    assert Counter(r['body'] for r in previous)==dict(review_mismatch=27,hold_revision_conflict=1)
    assert all(r['event']=='owner_differs' and r['role']=='unresolved' for r in previous)
    # Reads original bzip2 XML blocks and source receipts only. Makes no API requests.
    refs=old_data(previous)
    assert len(refs)==len({x['event_owner'] for x in refs.values()})==28
    return refs
def event_inputs():
    inventory=R/'earlier_months.csv'
    assert sha(inventory)==CATALOG
    with inventory.open(encoding='utf-8-sig') as f:catalog={r['input']:r for r in csv.DictReader(f)}
    result={}
    for month in ['2024-%02d'%i for i in range(1,13)]+['2025-01']:
        base=P/('earlier' if month<'2024-12' else 'events')
        path=base/(month+'.parquet');meta=base/(month+'.json')
        m=read(meta)
        if month<'2024-12':
            r=catalog[m['input']]
            assert int(r['bytes'])==m['bytes'] and m['parquet_sha256']==r['parquet_sha256']
            h=r['parquet_sha256']
        else:h=get('queue_map29')['sources']['partitions/events/'+path.name]
        assert path.stat().st_size==m['bytes'] and m['input'].endswith(month+'.tsv.bz2')
        result[month]=dict(path=path.relative_to(D).as_posix(),bytes=m['bytes'],sha256=h,metadata=sha(meta))
    return result

SQL="""select source_month,source_row,page_id,entity,action,ts::varchar as ts,ns,title,rev,parent,nbytes,content_hash,created::varchar as created
 from read_parquet(?) where ts<timestamp '2025-02-01' and
 (rev in (select unnest(?)::bigint) or parent in (select unnest(?)::bigint) or
  page_id in (select unnest(?)::bigint) or (ts>=timestamp '2024-12-01' and ns=0 and title in (select unnest(?)::varchar)))
 order by ts,source_row"""
def params(refs):
    revs=sorted(x['rev'] for x in refs.values())
    all_revs=sorted(set(revs)|{x['parent'] for x in refs.values()})
    owners=sorted(set(refs)|{x['event_owner'] for x in refs.values()})
    titles=sorted({x['title'] for x in refs.values()})
    return [all_revs,revs,owners,titles]
def extract():
    refs=inputs()
    files=event_inputs();data=[];args=params(refs)
    with duckdb.connect(config={'threads':1,'memory_limit':'650MB','temp_directory':''}) as con:
        for month,s in files.items():
            path=D/s['path'];st=path.stat()
            assert sha(path)==s['sha256']
            cur=con.execute(SQL,[str(path),*args])
            names=[x[0] for x in cur.description]
            result=[dict(zip(names,row,strict=True)) for row in cur.fetchall()]
            assert all(x['source_month']==month and x['ts'][:7]==month for x in result)
            assert path.stat().st_mtime_ns==st.st_mtime_ns and path.stat().st_size==s['bytes']
            data.extend(result)
            print(month,len(result),flush=True)
    save(EXTRACT,gzip.compress(encoded(dict(files=files,args=digest(encoded(args)),sql=digest(SQL.encode()),events=data)),mtime=0))
    print('verified extract',sha(EXTRACT),flush=True)

def equality(ref,entry):
    """Compare the historical page table with the exact archived XML page."""
    return bool(entry and entry['ns']==0 and entry['is_redirect'] is False and
        entry['is_wikitext'] is True and all(ref[k]==entry[k] for k in ('page_id','title','rev','nbytes')))

def check_payload(ref,event):
    return (ref['ts']<CUT and ref['kind']=='no_directive' and ref['nbytes']>0 and
        ref['event_owner']==event['page_id']!=ref['page_id'] and
        all(ref[k]==event[k] for k in ('rev','ts','parent','nbytes')) and ref['expected_digest']==event['content_hash'])

def check_archive(ref,record):
    if not record:return 'no_reverse_match'
    same=(record['ties']==1 and record['quality']=='ok' and record['association']=='other_page' and
          record['exported_page']==ref['event_owner'] and record['digest']==ref['expected_digest'] and
          all(record[k]==ref[k] for k in ('rev','parent','nbytes','ts','kind')))
    return 'same_payload_other_owner' if same else 'archive_disagrees'

def pre_logs(refs):
    path=P/'moves27/log.jsonl.gz'
    assert sha(path)==LOG
    names={x['title'] for x in refs.values()}
    revs={x['rev'] for x in refs.values()}
    with gzip.open(path) as f:
        return [r for r in map(json.loads,f) if START<=r['at_utc']<CUT and
                (r['src'] in names or r['dst'] in names or r['associated'] in revs)]

def primary(refs):
    packed=rows('jan_owner_path29.jsonl.gz',get('jan_owner_path29')['details_sha256'])
    owners={r['page_id']:r for r in packed if r['page_id'] in refs}
    extra,=[r for r in get('tail_ties29')['rows'] if r['assessment']=='different_revision']
    assert len(owners)==27 and set(refs)-owners.keys()=={extra['page_id']}=={12899072}
    assert get('tail_ties29')['jan22_to_opening_title_log_matches']==0
    reverse={r['page_id']:r for r in rows('reverse_opening29.jsonl.gz',get('reverse_opening29')['cross_page_sha256']) if r['page_id'] in refs}
    logs=pre_logs(refs)
    result=[]
    for pid,x in sorted(refs.items()):
        ref=dict(page_id=pid,**x)
        if pid in owners:
            source=owners[pid]
            event=source['event']
            pre=source['pre']
            rosters=[pre[k]['candidate'] for k in ('dec01','jan23')]
            assert all(pre[k]['heads']==[pid] and pre[k]['exact_candidate'] for k in ('dec01','jan23'))
            assert not any(pre[k] for k in ('direct_children','later_revisions','page_actions','title_or_revision_logs'))
            assert source['batch']==ref['jan_batch'] and source['event_page_id']==ref['event_owner']
            coverage='paired_roster_and_dec_jan_bridge'
        else:
            rosters=[extra['rosters'][k] for k in ('dec01','jan23')]
            row,=[r for r in extra['retrospective_events'] if r['rev']==ref['rev']]
            event=dict(row,content_hash=row['digest'])
            coverage='paired_roster_and_jan22_bridge'
        assert all(equality(ref,r) for r in rosters) and check_payload(ref,event)
        relevant=[r['log_id'] for r in logs if ref['rev']==r['associated'] or ref['title'] in (r['src'],r['dst'])]
        assert not relevant
        result.append(dict(page_id=pid,rev=ref['rev'],parent=ref['parent'],ts=ref['ts'],nbytes=ref['nbytes'],
            jan_batch=ref['jan_batch'],jan_block=ref['jan_block'],jan_block_hash=ref['jan_block_hash'],
            source_digest=ref['expected_digest'],raw_sha256=ref['raw_sha256'],kind=ref['kind'],
            source_body='exact_january_ordinary',preopening_bridge=coverage,roster_matches=2,
            original_title_log_hits=relevant,monthly_event_owner=ref['event_owner'],monthly_payload='same_revision_and_digest',
            monthly_namespace=event['ns'],monthly_title_matches=event['title']==ref['title'],
            annual_reverse=check_archive(ref,reverse.get(pid)),other_dec=ref['alternate_dec'],other_jan=ref['alternate_jan'],
            ownership='hold_other_event_owner',historical_chain_confirmed=False,eligibility_changed=False))
    return result

def persist(out,detail,doc,records,write):
    blob=gzip.compress(b''.join(encoded(r) for r in records),mtime=0)
    doc.update(details_sha256=digest(blob),targets=len(records),script=sha(D/'conflict_body29.py'),
               integrated=False,draw_allowed=False,sample_drawn=False,eligibility_changed=False,
               used_for_selection=False,changed_prior_roles=False)
    if write:save(detail,blob);save(out,encoded(doc))
    assert detail.read_bytes()==blob and out.read_bytes()==encoded(doc)
    print(out.name,len(records),sha(out),sha(detail),flush=True)

def report(write):
    refs=inputs()
    result=primary(refs)
    doc=dict(inputs=PINS,code=CODE,dec_jan_operation_log=LOG,
        body_evidence=Counter(r['source_body'] for r in result),
        preopening_bridge=Counter(r['preopening_bridge'] for r in result),
        exact_roster_matches=sum(r['roster_matches']==2 for r in result),
        event_title_matches=sum(r['monthly_title_matches'] for r in result),
        event_namespace=Counter(str(r['monthly_namespace']) for r in result),
        other_dec=Counter(r['other_dec'] for r in result),other_jan=Counter(r['other_jan'] for r in result),
        annual_reverse=Counter(r['annual_reverse'] for r in result),
        ownership=Counter(r['ownership'] for r in result),
        opening='2025-02-01T00:00:00Z',
        limitations=['The bzip2 January records identify the exact original page ID, version, title, nonredirect text and byte digest. This evidence was already available.',
        'Both earlier page tables match. The annual reverse lookup and retrospective event owners are separate diagnostics. No later payload is substituted.',
        'The page-version evidence does not identify a transfer, its time or historical continuity. All ownership flags are retained.',
        'Original title and linked revision logs were checked from December 1 inclusive until opening. They may omit actions under other names.',
        'No new requests to an external API. No current API result, popularity or subsequent roster determines page status.'])
    persist(OUT,DETAIL,doc,result,write)
    print(doc['body_evidence'],doc['annual_reverse'],doc['ownership'])

PARENTS=R/'conflict_body29_parents.json'
PROOFS=HOME/'conflict_body29_parents.jsonl.gz'

def link_case(ref,events):
    pid=ref['page_id'];other=ref['monthly_event_owner']
    edits=[e for e in events if e['entity']=='revision' and e['action']=='create' and e['ts']<CUT]
    head=[e for e in edits if e['rev']==ref['rev']]
    parents=[e for e in edits if e['rev']==ref['parent']]
    children=[e for e in edits if e['parent']==ref['rev']]
    subsequent=[e for e in edits if e['page_id'] in (pid,other) and e['ts']>ref['ts']]
    if len(head)!=1 or not check_payload(dict(ref,event_owner=other,expected_digest=ref['source_digest']),head[0]):
        raise ValueError('head mismatch')
    if not parents:status='parent_not_found'
    elif len(parents)>1:status='multiple_parents'
    elif parents[0]['ts']>ref['ts']:status='later_parent'
    elif parents[0]['page_id']==other:status='matches_monthly_owner'
    elif parents[0]['page_id']==pid:status='matches_january_owner'
    else:status='third_owner'
    active=[e for e in events if START<=e['ts']<CUT and (e['page_id'] in (pid,other) or
            (e['ns']==0 and e['title']==ref['title']) or e['parent']==ref['rev'] or e['rev']==ref['rev'])]
    ids=lambda records:[[e['source_month'],e['source_row']] for e in records]
    created=head[0]['created']
    return dict(page_id=pid,rev=ref['rev'],parent=ref['parent'],monthly_event_owner=other,
        head_rows=ids(head),parent_rows=ids(parents),direct_children=ids(children),later_edits_on_either_id=ids(subsequent),
        dec_jan_observations=ids(active),dec_jan_candidate_events=ids([e for e in active if e['page_id']==pid]),
        dec_jan_other_main_title_claims=ids([e for e in active if e['page_id']!=pid and e['ns']==0 and e['title']==ref['title']]),
        parent_role=status,retrospective_creation_clock=created,
        clock_at_or_after_opening=None if created is None else created>=CUT,
        historical_chain_confirmed=False,ownership='hold_other_event_owner')

def supplement(write):
    if not EXTRACT.is_file():raise FileNotFoundError('await existing parent extraction')
    refs=inputs();result=primary(refs)
    assert rows(DETAIL.name,read(OUT)['details_sha256'])==result
    data=json.loads(gzip.decompress(EXTRACT.read_bytes()))
    assert data['sql']==digest(SQL.encode()) and data['args']==digest(encoded(params(refs)))
    assert data['files']==event_inputs()
    ev=data['events']
    assert len(ev)==len({(e['source_month'],e['source_row']) for e in ev})
    assert all(e['ts'][:7]==e['source_month'] and '2024-01'<=e['ts']<CUT for e in ev)
    checks=[link_case(dict(r,title=refs[r['page_id']]['title']),ev) for r in result]
    doc=dict(prior=sha(OUT),source=sha(EXTRACT),events=len(ev),period=['2024-01-01','2025-02-01'],
        months=len(data['files']),parent_roles=Counter(r['parent_role'] for r in checks),
        any_direct_children=sum(bool(r['direct_children']) for r in checks),
        any_dec_jan_events=sum(bool(r['dec_jan_observations']) for r in checks),
        dec_jan_candidate_activity=sum(bool(r['dec_jan_candidate_events']) for r in checks),
        dec_jan_title_competition=sum(bool(r['dec_jan_other_main_title_claims']) for r in checks),
        any_subsequent_edit=sum(bool(r['later_edits_on_either_id']) for r in checks),
        page_creation_at_or_after_opening=sum(r['clock_at_or_after_opening'] is True for r in checks),
        limits='Only pre-opening rows in the 13 signed event partitions are examined. Retrospective page creation time is diagnostic only. Parent ownership in the same dump may repeat the same reassignment, not independently date it.')
    persist(PARENTS,PROOFS,doc,checks,write)
    print(doc['parent_roles'],doc['any_dec_jan_events'],doc['any_direct_children'])

if __name__=='__main__':
    if sys.argv[1:]==['--extract']:extract()
    elif sys.argv[1:] in (['--save'],['--check']):report(sys.argv[1:]==['--save'])
    elif sys.argv[1:] in (['--parents'],['--check-parents']):supplement(sys.argv[1:]==['--parents'])
    else:raise ValueError('specify --save, --check, --extract, --parents or --check-parents')
