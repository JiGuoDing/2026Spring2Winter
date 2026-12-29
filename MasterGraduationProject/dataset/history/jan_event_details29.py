"""Read-only same-owner discrepancy audit. Months and 62-day log are retrospective."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timedelta
import gzip
import json
from tail_january import D,P,R,WORK,pin,read,require,duckdb
from tail_title_events import decode,by_page

OUT=R/'jan_event_details29.json'
AUX=WORK/'recovery29'
BOUNDARY='2025-02-01 00:00:00'
GOOD='same_revision_owner_metadata_and_digest'
CHANGED='check_name_or_namespace_change'
PARTIAL='event_incomplete'


def unpack(path,pins,h):
    with gzip.open(pin(path,pins,h),'rb') as f:
        rows=[json.loads(line) for line in f]
    index={x['page_id']:x for x in rows}
    require(len(index)==len(rows)==30997,path)
    return index


def name(s):
    return None if s is None else s.replace(' ','_')


def explain(pid,src,dst,moves,logs):
    """A move is attributable by the page number, title and chronology together."""
    require(src['page_id']==pid and src['ts']<BOUNDARY,'source binding')
    selected=[m for m in moves if m['page_id']==pid and m['action']=='move'
              and m['ts']<BOUNDARY and m['ns']==0 and name(m['title'])==dst]
    links=[r for r in logs if r['associated']==src['rev'] and r['kind']=='move' and r['at_utc']<BOUNDARY]
    if not selected:return 'no_local_move_witness',None,links
    if len(moves)!=1 or len(selected)!=1:return 'ambiguous_nearby_actions',None,links
    event=selected[0]
    if event['ts']<=src['ts']:return 'same_second_or_earlier_move',event,links
    if not links:return 'later_move_matches_page_and_destination',event,links
    if len(links)==1 and src['ns']==0 and (links[0]['at_utc'],links[0]['src'],links[0]['dst'])==(
            event['ts'],name(src['title']),dst):
        return 'later_move_and_exact_revision_log',event,links
    return 'log_needs_review',event,links


def partial(src,dst,target,body):
    identical=(src['page_id'],src['rev'],src['parent'] or 0,src['ts'],src['ns'],name(src['title']))==(
        int(target['page_id']),int(target['rev']),int(target['jan_parent'] or 0),target['jan_ts'],0,dst)
    if not identical or target['title_check']!='matched' or not body:return 'incomplete_other'
    if src['nbytes'] is None and not src['content_hash']:return 'event_lacks_length_and_digest'
    return 'incomplete_other'


def query(con,stmt,params):
    cur=con.execute(stmt,params)
    fields=[x[0] for x in cur.description]
    return [dict(zip(fields,row,strict=True)) for row in cur.fetchall()]


def local_actions(con,src,monthly,bindings,pins):
    # Use time predicate pushdown. Check the original raw projection row on each lookup.
    m=src['source_month']
    path=(P/('events' if m>='2024-12' else 'earlier'))/(m+'.parquet')
    if m not in bindings:
        b=read(AUX/'ownership'/(m+'.json'),pins,monthly['proofs'][m])['bind']
        meta=read(path.with_suffix('.json'),pins,b['metadata'])
        require(b['month']==m and meta['bytes']==path.stat().st_size,'projection size')
        require(meta.get('parquet_sha256',b['sha256'])==b['sha256'],'month binding')
        bindings[m]=b['sha256']
    stamp=datetime.fromisoformat(src['ts'])
    lo,hi=stamp-timedelta(seconds=2),stamp+timedelta(seconds=2)
    rows=query(con,"""select page_id,rev,cast(ts as varchar) ts,parent,nbytes,content_hash,
           title,ns,source_month,source_row,entity,action from read_parquet(?)
        where ts between ? and ? and page_id=? and ts<'2025-02-01'
        order by ts,source_row""",[str(path),lo,hi,src['page_id']])
    original=[r for r in rows if r['entity']=='revision' and r['rev']==src['rev']]
    require(len(original)==1 and all(original[0][k]==v for k,v in src.items()),'revision changed')
    return [{k:r[k] for k in ('page_id','action','ts','source_month','source_row','ns','title')}
            for r in rows if r['entity']=='page']


def december(con,pins,ids):
    receipt=read(R/'dec01/roster_verified.json',pins,'b28330f8b668317f6799117708e043a97c215432ea0f90cf84b93eeb2c0c7b5f')
    require(receipt['complete'],'December directory incomplete')
    home=P/'roster_dec01/stage_62544'
    locations={}
    for n,h in sorted(receipt['parts'].items()):
        path=home/n
        lo,hi=con.execute("select min(page_id),max(page_id) from read_parquet(?)",[str(path)]).fetchone()
        selected=sorted(k for k in ids if lo<=k<=hi)
        if not selected:continue
        pin(path,pins,h)
        for row in query(con,"select * from read_parquet(?) where page_id in ?",[str(path),selected]):
            pid=row['page_id']
            require(pid not in locations,'duplicate December page')
            locations[pid]=dict(row,part=n)
    return receipt['dump_footer'],locations


def diagnose(con):
    pins={}
    for f in ('jan_event_details29.py','tail_january.py','tail_title_events.py'):pin(D/f,pins)
    link=read(R/'jan_event_link29.json',pins,'0ca2363a0b2e5bc9dbdbed6737353a765f6e13c16e00031192d5c8261dd07d77')
    monthly=read(R/'jan_ownership29.json',pins,link['monthly_sha256'])
    require(link['closed'] and monthly['closed'],'incomplete input')
    idx=read(R/'tail_index3108.json',pins,'c2102a68f92a8510d5a76f498316f104d50e558f1b6a7263fb6f2d9617271f7c')
    jan=read(R/'jan23/roster_verified.json',pins,'26468c6be4695f5ca06e946d476e372b704309b36a5e2e874f07df75f32a2c95')
    review=read(R/'tail_frame29.json',pins,'2c175f7a8dc528ec820230abf9f31c8acf83407bf3ea6edd71287431ff394b36')
    candidates=read(R/'candidate_inputs29.json',pins,review['inputs']['candidate_inputs29'])
    logs=read(R/'moves27.json',pins,'be6f83dd6c7ca8d9b58feb66ac814c684a8dd047ca1c25aa7adfa1eb86ef9700')
    require(logs['selection']==['2024-12-01','2025-02-01'] and jan['complete'],'source scope')
    events=unpack(AUX/'jan_ownership29.jsonl.gz',pins,monthly['detail_sha256'])
    main=unpack(AUX/'jan_event_link29.jsonl.gz',pins,link['details_sha256'])
    target=by_page(pin(WORK/'january_targets.csv.gz',pins,idx['targets_sha256']))
    offsets=by_page(pin(WORK/'january_offsets.csv.gz',pins,idx['offsets_sha256']))
    require(events.keys()==main.keys()==target.keys()==offsets.keys(),'ID universe changed')
    ids={k for k,v in main.items() if v['event_check'] not in ('owner_differs',GOOD)}
    require(Counter(main[k]['event_check'] for k in ids)=={CHANGED:54,PARTIAL:22},'exception coverage')
    with gzip.open(pin(WORK/'candidate_inputs29.json.gz',pins,candidates['data_sha256'])) as src:
        raw=json.load(src)
    base={r[0]:dict(zip(raw['columns'],r,strict=True)) for r in raw['rows'] if r[0] in ids}
    del raw
    require(base.keys()==ids,'opening snapshot missing')
    relevant={main[k]['rev'] for k in ids}
    log_by_rev=defaultdict(list)
    with gzip.open(pin(P/'moves27/log.jsonl.gz',pins,logs['sha256'])) as f:
        for log in map(json.loads,f):
            if log['associated'] in relevant and log['kind']=='move':
                log_by_rev[log['associated']].append(log)
    bindings={};rows=[]
    for pid in sorted(ids):
        entry=main[pid];t=target[pid];v=base[pid];e,=events[pid]['events']
        rev=entry['rev']
        dst=decode(offsets[pid]['title'])
        require(rev==e['rev']==int(t['rev'])==v['rev']==int(offsets[pid]['rev']) and
                pid==e['page_id'] and e['ts']==t['jan_ts']<BOUNDARY and
                (e['parent'] or 0)==int(t['jan_parent'] or 0) and
                int(t['jan_bytes'])==v['nbytes'] and dst==v['title'] and
                (not t['title'] or t['title']==dst),'snapshot or identity changed')
        changed=entry['event_check']==CHANGED
        if changed:
            require(e['content_hash']==entry['early_body_sha1'] and e['nbytes']==v['nbytes'],'payload differs')
            nearby=local_actions(con,e,monthly,bindings,pins)
            result,movement,proof=explain(pid,e,dst,nearby,log_by_rev[rev])
        else:
            result=partial(e,dst,t,entry['early_body_sha1'])
            nearby,movement,proof=[],None,[]
        rows.append(dict(page_id=pid,rev=rev,event_check=entry['event_check'],classification=result,
            route=t['route'],prior=entry['prior'],title_status=t['title_check'],opening_title=dst,
            snapshot_bytes=int(t['jan_bytes']),snapshot_digest=entry['early_body_sha1'],batch=entry['batch'],
            event=e,nearby_actions=nearby,matching_move=movement,associated_logs=proof))
    untraced={r['page_id'] for r in rows if r['classification']=='no_local_move_witness'}
    footer,roster=december(con,pins,untraced)
    for row in rows:
        if row['page_id'] in untraced:row['december_row']=roster.get(row['page_id'])
    return dict(inputs=pins,rows=rows,counts=Counter(row['classification'] for row in rows),
        unresolved_move_examples=len(untraced),december_footer=footer,january_footer=jan['dump_footer'],
        monthly_projection_digests_from_previous_audit=bindings,prior_rows=len(main),
        covered=len(rows),excluded_different_owner=167,opening_exclusive_utc=BOUNDARY,
        integrated=False,sample_drawn=False,draw_allowed=False,
        limitations=[
            'Only original same-page exceptions. The revision-month search covers two seconds before and after the revision within its month. Absence is not proof that no move occurred.',
            'Prior signed month hashes were reused, with byte counts, metadata and each matching revision checked again. The December and January export labels are not atomic snapshot timestamps.',
            'Log coverage is 2024-12-01 through 2025-01-31 UTC. A move at the same second does not by itself establish order. A roster title alone is not proof of movement.',
            'Monthly events are retrospective. Post-opening records must never select samples. January roster, index and body are from the same export cycle. Missing event digests stay missing.'])


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--check',action='store_true')
    args=parser.parse_args()
    with duckdb.connect(config={'threads':1,'memory_limit':'550MB','temp_directory':''}) as con:
        report=diagnose(con)
    blob=(json.dumps(report,sort_keys=True,ensure_ascii=False,indent=2)+'\n').encode()
    if not args.check and not OUT.exists():
        with OUT.open('xb') as out:out.write(blob)
    require(OUT.read_bytes()==blob,'output changed')
    print(report['counts'])

if __name__=='__main__':main()
