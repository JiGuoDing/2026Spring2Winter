"""Local-only discrepancy trace for four cases selected by a post-opening audit.
Use python -B opening_range29.py [--check]. No population edits.
"""
from datetime import datetime
import argparse,gzip,json
from pathlib import Path
from tail_january import D,P,R,WORK,duckdb,read,pin,require

OUT=R/'opening_range29.json'
CUTOFF='2025-02-01'
AFTER='6b383c6ef2e5163a9a0976516b90451cecdd5fdf466a3ac5014b26e68bfddc76'
HASHES={'2024-12':'88ceb428f7025e2111a85e5554d249c59d32b9892e91e24bcaa6840b90bc8761',
        '2025-01':'60222498cdd78d41425d27ae40522770a76f8f162d1a70cb2c181fa0185650b6',
        '2025-02':'3ea18247a0595f2dfacc79f93c7a723234d64b278c3a3c8556262cea8a17952e',
        '2025-03':'d76650e7919524f1174a73a2419546a40e42fe9a5b773febd2db0a3c32902fad'}
COLS='source_month,source_row,entity,action,ts::varchar as ts,page_id,title,ns,rev,parent,nbytes,content_hash'

def select(c,sql,args):
    q=c.execute(sql,args)
    cols=[x[0] for x in q.description]
    return [dict(zip(cols,r,strict=True)) for r in q.fetchall()]

def unique(items,msg):
    require(len(items)==1,msg)
    return items[0]

def infer_pair(main,simultaneous):
    """Require exactly one unmatched synthetic creation and one unmatched draft creation."""
    require(all(x['ts']==main['ts'] and x['ts']<CUTOFF for x in simultaneous),'noncontemporaneous event')
    derived={x['page_id'] for x in simultaneous if x['entity']=='page' and x['action']=='create'}
    logged={x['page_id'] for x in simultaneous if x['entity']=='page' and x['action']=='create-page'}
    unmatched=[x for x in simultaneous if x['entity']=='page' and x['action']=='create-page' and
               x['page_id'] not in derived and x['ns']==118]
    candidates=[x for x in simultaneous if x['entity']=='page' and x['action']=='create' and
                x['page_id'] not in logged and x['ns']==0]
    require(unique(candidates,'ambiguous main')==main,'wrong main')
    return unique(unmatched,'ambiguous draft')

def trace(head,events):
    require(all(r['ts']<CUTOFF for r in events),'future event')
    revs={r['rev']:r for r in events if r['entity']=='revision' and r['action']=='create'}
    require(len(revs)==len(events) and len({e['page_id'] for e in events})==1,'wrong owner or duplicate')
    result=[]
    while head!=0:
        require(head in revs,'missing or cyclic parent')
        item=revs.pop(head)
        require(not result or item['ts']<=result[-1]['ts'],'time reversal')
        result.append(item)
        head=item['parent']
    require(result and not revs,'other revision branch')
    return result[::-1]

def title_match(a,b):
    if a==b:return 'same'
    if a.casefold()==b.casefold():return 'case_only'
    if a.split('_(')[0]==b:return 'qualifier'
    return 'other'

def prior(c,main_id,rev,events,files,jan,logs):
    local=[x for x in events if x['page_id']==main_id]
    main=unique([r for r in local if r['entity']=='page'],'prior page events')
    chain=trace(rev,[r for r in local if r['entity']=='revision'])
    require(chain[0]['ts']==main['ts'] and main['ns']==0 and main['action']=='create','creation mismatch')
    require(all(e['ns']==0 and e['title']==main['title'] for e in chain),'title changed')
    simultaneous=select(c,f"""select {COLS} from read_parquet(?) where ts=? and entity='page'
        and action in ('create','create-page') order by source_row""",[files[main['source_month']],main['ts']])
    peer=infer_pair(main,simultaneous)
    names={main['title'],peer['title'],'Draft:'+peer['title'],'Draft:'+main['title']}
    changes=[e for e in logs if main['ts']<=e['at_utc']<CUTOFF and
             (e['src'] in names or e['dst'] in names or e['associated'] in {r['rev'] for r in chain})]
    require(not changes,'opening log change needs review')
    snapshot=jan.get(peer['page_id'])
    require(main_id not in jan,'January main ID found')
    if snapshot:
        anchor=unique([e for e in chain if e['rev']==snapshot['rev']],'January anchor')
        require(snapshot['ns']==118 and snapshot['nbytes']==anchor['nbytes'] and not snapshot['is_redirect']
                and snapshot['is_wikitext'],'incompatible January draft')
    else:
        require(main['ts']>'2025-01-23 13:51:21','missing January evidence')
    return dict(page_id=main_id,rev=rev,draft_id=peer['page_id'],main_create=main,draft_create_page=peer,
                same_second_page_creations=simultaneous,chain=chain,title_relation=title_match(main['title'],peer['title']),
                january_draft_anchor=snapshot,matching_projected_log_rows=changes,
                assessment='draft_revision_anchor' if snapshot else 'concurrent_draft_creation_only',
                opening_main_identity_verified=False,opening_draft_identity_final=False)

def roster(c,pins,name,h,subjects):
    base=P/name
    info=read(R/('jan23/roster_verified.json' if name=='roster_jan23' else 'roster_verified.json'),pins,h)
    require(info['complete'] and len(info['parts'])==68,'roster not complete')
    folder=base/read(base/'verified_directory.json',pins)['directory']
    # All requested IDs are above the ranges in the earlier partitions.
    file=pin(folder/'pages_067.parquet',pins,info['parts']['pages_067.parquet'])
    rows=select(c,'select * from read_parquet(?) where page_id in ? order by page_id',[str(file),subjects])
    require(len(rows)==len({e['page_id'] for e in rows}),'duplicate roster entry')
    return {e['page_id']:e for e in rows}

def diagnose(c):
    pins={}
    pin(Path(__file__).resolve(),pins)
    pin(D/'importer.py',pins,'176d0ff9e60e1ef400d7f18644cee619607bd894ecc49f0e935fc88209fb021e')
    doc=read(R/'frame_after29.json',pins,AFTER)
    pin(D/'frame_after29.py',pins,doc['script'])
    cases=doc['above_xml_range']
    require(len(cases)==4 and doc['diagnostic_only'] and not doc['used_for_selection'],'scope')
    ids=[r[0] for r in cases]
    files={m:str(pin(P/'events'/(m+'.parquet'),pins,h)) for m,h in HASHES.items()}
    details=select(c,f"""select {COLS} from read_parquet(?) where page_id in ? and ts<'2025-02-01'
        order by ts,source_row""",[[files['2024-12'],files['2025-01']],ids])
    stamps=sorted({datetime.fromisoformat(x['ts']) for x in details if x['entity']=='page'})
    require(len(stamps)==4,'unclear starts')
    possible=select(c,"""select distinct page_id from read_parquet(?) where ts in ? and ns=118
        and entity='page' and action='create-page'""",[[files['2024-12'],files['2025-01']],stamps])
    subjects=ids+[r['page_id'] for r in possible]
    jan=roster(c,pins,'roster_jan23','26468c6be4695f5ca06e946d476e372b704309b36a5e2e874f07df75f32a2c95',subjects)
    md=read(R/'moves27.json',pins,'be6f83dd6c7ca8d9b58feb66ac814c684a8dd047ca1c25aa7adfa1eb86ef9700')
    require(md['selection']==['2024-12-01',CUTOFF],'log scope')
    names={r['title'] for r in details}|{r['title'].split('_(')[0] for r in details}
    names={n.casefold() for n in names}
    revs={r['rev'] for r in details if r['rev']}
    with gzip.open(pin(P/'moves27/log.jsonl.gz',pins,md['sha256'])) as f:
        logs=[x for x in map(json.loads,f) if x['associated'] in revs or
              any((x[k] or '').removeprefix('Draft:').casefold() in names for k in ('src','dst'))]
    rows=[prior(c,p,r,details,files,jan,logs) for p,r,*_ in cases]
    # Everything below is a post-only consistency diagnosis; no change to earlier reasoning.
    feb=roster(c,pins,'roster',doc['inputs']['rosters/feb01/roster_verified.json'],subjects)
    events=select(c,f"""select {COLS} from read_parquet(?) where page_id in ?
        and ts>='2025-02-01' and ts<'2025-03-08' order by ts,source_row""",[[files['2025-02'],files['2025-03']],subjects])
    meta=read(R/'january_create.json',pins,'34c26e0823afd6292db8894cba2e9d980878d325ce2bdf4d73e07ec2da11f8a2')
    with gzip.open(pin(P/'identity/january_create.tsv.gz',pins,meta['sha256']),'rt') as f:
        flags={int(s[1]):s for s in (line.rstrip('\n').split('\t') for line in f) if int(s[1]) in ids}
    for case,row in zip(cases,rows,strict=True):
        p,r,state,_,alt,namespace,_,redirect=case
        require(state=='missing_id' and p not in feb and namespace==118 and alt==row['draft_id']
                and feb[alt]['rev']==r and feb[alt]['ns']==118 and feb[alt]['is_redirect']==redirect==False
                and feb[alt]['nbytes']==row['chain'][-1]['nbytes'],'February comparison')
        relevant=[x for x in events if x['page_id'] in (p,alt)]
        pages=[x for x in relevant if x['entity']=='page']
        creations=[x for x in pages if x['page_id']==p and x['action']=='create-page']
        merges=[x for x in pages if x['page_id']==alt and x['action']=='merge']
        flag=flags.get(p)
        if flag:
            require(int(flag[0])==row['main_create']['source_row'] and flag[2]==row['main_create']['ts'],'source row')
        row['diagnostic_only']=dict(february_draft=feb[alt],page_actions=pages,
            later_revision_count=sum(x['entity']=='revision' for x in relevant),
            later_roots=[x for x in relevant if x['parent']==0 and x['entity']=='revision'],
            main_create_page_times=[x['ts'] for x in creations],draft_merge_times=[x['ts'] for x in merges],
            january_rebuilt_from_deletion=(flag[3]=='true' if flag else None),
            direct_draft_to_main_move_proven=False)
    return dict(inputs=pins,rows=rows,summary=dict(checked=len(rows),january_draft_anchors=len(jan),
        february_same_revision_drafts=len(feb),later_main_creations=sum(bool(x['diagnostic_only']['main_create_page_times']) for x in rows),
        later_draft_merges=sum(bool(x['diagnostic_only']['draft_merge_times']) for x in rows)),
        opening_exclusive_utc=CUTOFF,diagnostic_stop_exclusive_utc='2025-03-08',
        diagnostic_only=True,integrated=False,draw_allowed=False,used_for_selection=False,
        scope=['Four retrospective exceptions. Conditional matches cannot be used to alter the population.',
        'The monthly event product is reconstructed. The create and create-page labels must be kept separate. Source rows and UTC times are retained.',
        'A draft creation at the same second is a lead, not a revision-to-page binding. Earlier January anchors are not exact opening snapshots.',
        'The pre-opening log projection covers move, delete, merge and import. Missing matches cannot exclude unobserved events. Non-main roster titles were suppressed in the projection.',
        'The February roster, later events and rebuilt-from-deletion metadata are diagnostics only. No dated draft-to-main move is inferred from shared revisions.'])

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--check',action='store_true')
    args=p.parse_args()
    with duckdb.connect(config={'threads':1,'memory_limit':'400MB','temp_directory':''}) as c:
        info=diagnose(c)
    data=(json.dumps(info,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode('utf8')
    if args.check:require(OUT.read_bytes()==data,'diagnostic changed')
    else:
        with OUT.open('xb') as f:f.write(data)
    print(info['summary'])

if __name__=='__main__':main()
