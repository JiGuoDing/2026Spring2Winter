"""Local inventory and membership proof for the tail of the 3,108 checkpoint.

--capture reads the pinned Parquet tables once on gpu04. Repeat offline without flags.
Outputs are immutable. Neither operation uploads a file, changes an old receipt or draws a sample.
"""
from collections import Counter, defaultdict
from bisect import bisect_right
import argparse
import csv
import hashlib
import gzip
import io
import json
from pathlib import Path
import subprocess

D=Path(__file__).resolve().parent
R=D/'results'
P=D/'private'
OUT=R/'tail_routes3108.json'
PRIVATE=P/'tail3108'
NEEDS=PRIVATE/'needs3108.csv.gz'
PROBE=PRIVATE/'evidence3108.json.gz'
CHECK=R/'history_checkpoint3108.json'
INVENTORY=R/'annual_archive_routes.csv'
PRIOR=R/'independent_after3108.json'
EXPECTED='eeb88065433b73e04ca3a53897f3148d8fbb02819b4e7fdbb84e15cbb0ccaa98'
WIKI=D.parent/'unified_timeline'/'results'/'wiki_sources.csv'
OFFICIAL=D.parent/'unified_timeline'/'private'/'checksum'
PLACEMENT=R/'tail_placement3108.json'
RAW_SHA='5b6f3cc7736739a80d2b0f59e6290a2a62482091a0bae327d579c1496b0afd52'


def load(p):
    return json.loads(p.read_bytes())


def sha(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def anchors():
    assert sha(CHECK)==EXPECTED
    for n in range(3108,2483,-24):
        receipt=load(R/f'history_checkpoint{n}.json')
        assert receipt['stats']['through']==n and not receipt['stats']['release']
        assert all(sha(R/(key+'.json'))==h for key,h in receipt['pins'].items())
    queue=load(R/'body_queue3108.json')
    assert queue['verified']==queue['integrated_through']==3108 and not queue['awaiting_review']
    assert not queue['additional'] and not queue['sample_drawn']
    assert all(x['stored'] and not x['open_errors'] for x in queue['batches'].values())
    status=load(R/'review_status3108.json')
    assert status['continuous']==3108 and not status['sample_drawn'] and not status['draw_allowed']
    route=load(PRIOR)
    assert route['inventory_sha256']==sha(INVENTORY)
    assert route['after']==3108 and not route['reserved']
    with INVENTORY.open(encoding='utf-8-sig',newline='') as f:
        inventory=list(csv.DictReader(f))
    summary=load(R/'annual_archive_summary.json')
    assert len(inventory)==len({x['file'] for x in inventory})==summary['file_count']==3449
    assert sum(int(x['source_bytes']) for x in inventory)==summary['bytes_all']
    assert sha(OFFICIAL)=='1cb70882902eb98ffdf0a8dbfa6c578a61619d892b7adf1624518666fac44778'
    assert sha(WIKI)=='a1315e1ef1fe64de56d30289bf9449651002726717899c0f7e36d26a3e28f816'
    official={name:h for h,name in (line.split() for line in OFFICIAL.read_text().splitlines())}
    assert official=={x['file']:x['sha256'] for x in inventory}
    with WIKI.open(encoding='utf-8-sig',newline='') as f:
        files=[x for x in csv.DictReader(f) if x['kind']=='text']
    assert len(files)==len(inventory)
    assert {x['file']:(x['official_sha256'],x['bytes']) for x in files}=={
           x['file']:(x['sha256'],x['source_bytes']) for x in inventory}
    catalog=load(R/'catalog_xml3108_months18.json')
    assert catalog['archive_manifest_sha256']==sha(INVENTORY)
    stored={x['file']:x for x in catalog['routes']}
    assert len(stored)==len(catalog['routes'])==3110
    assert Counter(x['storage'] for x in stored.values())=={'sqlite+zstd':3108,'sqlite+zlib':2}
    full=sorted((x for x in inventory if x['kind']=='range'),key=lambda x:int(x['start_page']))
    pieces=[x for x in inventory if x['kind']=='revision_piece']
    assert (len(full),len(pieces))==(3193,256)
    assert all(int(x['end_page'])<int(y['start_page']) for x,y in zip(full,full[1:]))
    split=sorted({int(x['start_page']) for x in pieces})
    assert len(split)==61 and split==sorted(catalog['revision_pieces_pending'])
    assert all(x['start_page']==x['end_page'] for x in pieces)
    assert set(stored)<={x['file'] for x in full}
    for row in full:
        if row['file'] in stored:
            ref=stored[row['file']]
            assert (ref['lo'],ref['hi'],ref['source_sha256'])==(int(row['start_page']),int(row['end_page']),row['sha256'])
    return status,full,pieces,stored,split


def source_hashes(status):
    exclusion=load(R/'exclusion3108.json')['report']
    queue=load(R/'queues3108.json')['report']
    cross=load(R/'lifecross3108.json')['report']['inputs']
    assert cross['safe']==exclusion['reviewed_safe_sha256']
    assert cross['queue']==exclusion['todo_safe_sha256']==status['todo_sha256']
    assert exclusion['inputs']['queue']==queue['sha256']
    assert exclusion['inputs']['combined']==queue['inputs']['combined']==status['combined_sha256']
    assert cross['archive']==queue['inputs']['current']==load(R/'xml3108_months18.json')['opening_sha256']
    return {'childguard3108/combined.parquet':status['combined_sha256'],
            'exclusion3108/todo_safe.parquet':status['todo_sha256'],
            'exclusion3108/reviewed_safe.parquet':cross['safe'],
            'queues3108/todo.parquet':queue['sha256'],
            'population/xml3108_months18.parquet':cross['archive']}


def probe_stdin():
    status,full,_,_,split=anchors()
    intervals=[(int(r['start_page']),int(r['end_page'])) for r in full]
    return f"""import sys,json,gzip,socket,shutil
from pathlib import Path
sys.path[:0]=['runtime/python313','control']
from node_audit import digest,BASE,ROOT
import duckdb
assert socket.gethostname().split('.')[0]=='gpu04'
assert Path.cwd()==ROOT and ROOT.resolve()==ROOT and BASE.resolve()==BASE
assert shutil.disk_usage(str(BASE.parent)).free>10**12
pins={source_hashes(status)!r}
assert all((ROOT/f).resolve()==ROOT/f and digest(Path(f))==h for f,h in pins.items())
c=duckdb.connect(config={{'threads':2,'memory_limit':'5GB','temp_directory':''}})
c.execute('create temp table ranges(lo bigint,hi bigint)')
c.executemany('insert into ranges values (?,?)',{intervals!r})
c.execute('''create temp table needs as
 select page_id,1 as pending,0 as review,rev as candidate_rev,route as candidate_route,
        finding as candidate_finding,0 as recheck_exclusion
 from 'childguard3108/combined.parquet' where body='not_covered'
 union all select page_id,0,1,null,null,null,if(recheck_exclusion,1,0) from 'exclusion3108/todo_safe.parquet';
 create temp table mapped as select n.*,coalesce(r.lo,-1) as bucket,
 if(x.page_id is null,1,0) as no_xml,if(s.in_fixed,1,0) as in_fixed,x.rev as xml_rev,
 x.quality as xml_quality,x.outcome as xml_outcome,if(q.identity_check,1,0) as identity_check,
 if(q.owner_check,1,0) as owner_check,q.assessment,q.recent,q.same_revision
 from needs n left join ranges r on n.page_id between r.lo and r.hi
 left join 'population/xml3108_months18.parquet' x on n.page_id=x.page_id
 left join 'exclusion3108/reviewed_safe.parquet' s on n.page_id=s.page_id
 left join 'queues3108/todo.parquet' q on n.page_id=q.page_id''')
assert c.execute('select count(*),count(distinct page_id),sum(pending),sum(review) from mapped').fetchone()==({status['bodies']['not_covered']+status['all_queues']},)*2+({status['bodies']['not_covered']},{status['all_queues']})
assert c.execute('select sum(pending*in_fixed),sum(review*in_fixed),sum(recheck_exclusion) from mapped').fetchone()==({status['fixed_2348']['not_covered']},{status['fixed_2348']['unresolved']},{status['reopened_all']})
counts=c.execute('''select bucket,sum(pending),sum(review),sum(in_fixed*review),sum(pending*no_xml),sum(review*no_xml)
 from mapped group by 1 order by 1''').fetchall()
assert c.execute('''select count(*) from mapped asof left join ranges on page_id>=lo
 where bucket<>if(page_id<=hi,lo,-1)''').fetchone()==(0,)
rows=c.execute('select * from mapped order by page_id').fetchall()
fields=[field[0] for field in c.description]
data=dict(checkpoint=3108,inventory_sha256={sha(INVENTORY)!r},pins=pins,counts=counts,fields=fields,records=rows)
sys.stdout.buffer.write(gzip.compress(json.dumps(data,separators=(',',':')).encode(),compresslevel=2,mtime=0))
"""


def capture():
    from land import ROOT,remote
    command=f'cd {ROOT} && nice -n 16 /data1/jgd/software/miniconda3/bin/python -B -'
    result=remote('gpu04',command,input=probe_stdin().encode(),stdout=subprocess.PIPE,timeout=180)
    raw=gzip.decompress(result.stdout)
    assert hashlib.sha256(raw).hexdigest()==RAW_SHA
    data=json.loads(raw)
    assert len(data['records'])==sum(row[1]+row[2] for row in data['counts'])
    PRIVATE.mkdir(exist_ok=True)
    write_once(PROBE,result.stdout)


def write_once(path,body):
    if path.exists():
        if path.read_bytes()!=body:
            raise RuntimeError(f'Existing output differs: {path}')
        return
    with path.open('xb') as f:
        f.write(body)


def signed_root(ref,raw):
    """The only signed main range sharing a split page. Reuse its original receipts."""
    assert ref['host']=='gpu05' and ref['directory'].endswith('/shards/p06')
    proof=load(P/'expansion'/'p06.proof')
    done=load(P/'expansion'/'p06.done')
    source=load(P/'logs'/'gpu05_source_p06.json')
    ack=done['ack']
    assert (proof['job'],proof['bytes'],proof['sha256'])==('p06',int(raw['source_bytes']),raw['sha256'])
    assert all(ref[k]==proof[k] for k in ('file','host','lo','hi'))
    assert done['summary']==proof['counts'] and source['host']==ack['host']==ref['host']
    assert ref['manifests']==[source['manifest'],ack['manifest']]
    assert source['hashes']['phase2_20261225/inputs/'+raw['file']]==raw['sha256']
    hashes=ack['hashes']
    assert len(hashes)==4 and sha(P/'expansion'/'p06.tsv.gz')==hashes['phase2_20261225/shards/p06/opening.tsv.gz']
    manifest=''.join(f'{hashes[key]}  {key}\n' for key in sorted(hashes))
    assert hashlib.sha256(manifest.encode()).hexdigest()==proof['proof_sha256']
    return dict(ref,job='p06',sha256=proof['sha256'],bytes=proof['bytes'],proof_sha256=proof['proof_sha256'])


def bucket(page,starts,ranges):
    i=bisect_right(starts,page)-1
    return starts[i] if i>=0 and page<=ranges[starts[i]]['hi'] else -1


def group(full,pieces,stored):
    """Connect every split page to its one enclosing range, never by revision labels."""
    ranges={int(r['start_page']):dict(hi=int(r['end_page']),raw=r,pieces=[]) for r in full}
    starts=sorted(ranges)
    for piece in pieces:
        pos=bucket(int(piece['start_page']),starts,ranges)
        assert pos!=-1
        ranges[pos]['pieces'].append(piece)
    archives=[]
    clusters=[]
    for lo in starts:
        item=ranges[lo]
        raw,hi=item['raw'],item['hi']
        split=sorted({int(x['start_page']) for x in item['pieces']})
        ref=stored.get(raw['file'])
        kind='stored' if ref else ('overlap' if split else 'independent')
        item.update(kind=kind,cluster_id='',split=split)
        if ref and not split:
            continue
        cid=f'{"split" if split else "range"}_{lo}_{hi}'
        item['cluster_id']=cid
        pending=[] if ref else [raw]
        pending.extend(sorted(item['pieces'],key=lambda x:(int(x['start_page']),x['file'])))
        cluster=dict(cluster_id=cid,kind='split' if split else 'independent',lo=lo,hi=hi,
                     files=[x['file'] for x in pending],split_page_ids=split,
                     signed_roots=[signed_root(ref,raw)] if ref else [],
                     bytes=sum(int(x['source_bytes']) for x in pending))
        clusters.append(cluster)
        for x in pending:
            n=int(x['source_bytes'])
            start,end=int(x['start_page']),int(x['end_page'])
            piece=x['kind']=='revision_piece'
            first=int(x['first_revision_label']) if piece else None
            last=int(x['last_revision_label']) if piece else None
            archives.append(dict(file=x['file'],sha256=x['sha256'],official_sha256=x['sha256'],
                       bytes=n,source_bytes=n,lo=start,hi=end,kind='revision_piece' if piece else kind,
                       cluster_id=cid,split_page_ids=[start] if piece else split,
                       first_revision_label=first,last_revision_label=last,descending_labels=piece and first>last))
    return ranges,archives,clusters


def check_group(full,pieces,stored,archives,clusters):
    assert len(archives)==339 and len(clusters)==84
    assert Counter(x['kind'] for x in archives)=={'independent':25,'overlap':58,'revision_piece':256}
    assert Counter(x['kind'] for x in clusters)=={'independent':25,'split':59}
    assert len({x['cluster_id'] for x in clusters})==len(clusters)
    assert Counter(x['file'] for x in archives)==Counter(f for c in clusters for f in c['files'])
    assert {x['file'] for x in archives}=={r['file'] for r in full+pieces}-set(stored)
    assert sum(x['bytes'] for x in archives)==sum(c['bytes'] for c in clusters)==7421785035
    assert sum(len(c['signed_roots']) for c in clusters)==1
    assert sum(len(c['split_page_ids']) for c in clusters)==61
    assert sum(x['descending_labels'] for x in archives)==2
    prior=load(PRIOR)
    for key,kind in [('independent','independent'),('excluded_overlap','overlap')]:
        assert sorted((r['file'],r['lo'],r['hi'],r['sha256'],r['size']) for r in prior[key])==sorted(
            (x['file'],x['lo'],x['hi'],x['sha256'],x['bytes']) for x in archives if x['kind']==kind)


def explain(row,kind,split):
    """Describe missing evidence, never infer deletion or historical ineligibility."""
    if row['pending']:
        if split:
            return 'revision_pieces_pending'
        return {'stored':'signed_range_no_opening_xml','outside':'outside_annual_ranges',
                'overlap':'overlap_range_pending','independent':'independent_range_pending'}[kind]
    causes=[]
    if row['identity_check']: causes.append('identity_check')
    if row['owner_check']: causes.append('owner_check')
    if row['assessment']: causes.append('assessment_'+row['assessment'])
    if row['recent']: causes.append('recent_'+row['recent'])
    if row['recheck_exclusion']: causes.append('recheck_exclusion')
    assert causes
    return '|'.join(causes)


def check_placement(archives,clusters,ranges):
    plan=load(PLACEMENT)
    assert all(sha(R/k)==h for k,h in plan['pins'].items())
    byname={row['file']:row for row in plan['items']}
    assert len(byname)==len(plan['items'])==len(archives)
    for a in archives:
        task=byname[a['file']]
        assert all(task[k]==a[k] for k in ['kind','lo','hi','bytes','sha256'])
        a.update(job=task['job'],host=task['host'])
    assert len({a['job'] for a in archives})==len(archives)
    for c in clusters:
        c['host']=byname[c['files'][0]]['host']
        c['root']=ranges[c['lo']]['raw']['file']
        assert all(byname[f]['host']==c['host'] and byname[f]['root']==c['root'] for f in c['files'])
        assert all(r['host']==c['host'] for r in c['signed_roots'])


def metrics():
    return Counter(pending=0,review=0,fixed_pending=0,fixed_review=0,
                   pending_without_xml=0,review_without_xml=0)


def add(t,need,row):
    t[need]+=1
    t['fixed_'+need]+=row['in_fixed']
    t[need+'_without_xml']+=row['no_xml']


def summarize(status,ranges,clusters):
    raw=gzip.decompress(PROBE.read_bytes())
    assert hashlib.sha256(raw).hexdigest()==RAW_SHA
    data=json.loads(raw)
    assert data['checkpoint']==3108 and data['pins']==source_hashes(status)
    assert data['inventory_sha256']==sha(INVENTORY)
    byrange=defaultdict(metrics)
    bycluster=defaultdict(metrics)
    bykind=defaultdict(metrics)
    split_only=metrics()
    total=metrics()
    possible=metrics()
    remainder=metrics()
    xml_review=Counter()
    reasons=defaultdict(Counter)
    starts=sorted(ranges)
    fields=['page_id','need','lo','hi','route_kind','archive_file','cluster_id','is_split_page','reason']
    fields.extend(k for k in data['fields'] if k not in ('page_id','pending','review','bucket'))
    buf=io.BytesIO()
    last=0
    with gzip.GzipFile(fileobj=buf,mode='wb',mtime=0,compresslevel=4) as compressed:
        with io.TextIOWrapper(compressed,encoding='utf-8',newline='') as stream:
            writer=csv.DictWriter(stream,fieldnames=fields,lineterminator='\n',extrasaction='ignore')
            writer.writeheader()
            for values in data['records']:
                row=dict(zip(data['fields'],values,strict=True))
                page=row['page_id']
                assert page>last and row['pending']+row['review']==1
                last=page
                lo=bucket(page,starts,ranges)
                assert lo==row['bucket']
                r=ranges.get(lo)
                kind=r['kind'] if r else 'outside'
                split=bool(r and page in r['split'])
                # A signed root only contributes its exact split page(s), not the whole interval.
                cid=r['cluster_id'] if split or kind in ('independent','overlap') else ''
                need='pending' if row['pending'] else 'review'
                reason=explain(row,kind,split)
                if need=='review':
                    xml_review[row['xml_outcome'] or 'no_xml']+=1
                reasons[need][reason]+=1
                for counts in [byrange[lo],bykind[kind],total,possible if cid else remainder]:
                    add(counts,need,row)
                if cid: add(bycluster[cid],need,row)
                if split: add(split_only,need,row)
                row.update(need=need,lo=lo if r else None,hi=r['hi'] if r else None,route_kind=kind,
                           archive_file=r['raw']['file'] if r else '',cluster_id=cid,
                           is_split_page=int(split),reason=reason)
                writer.writerow(row)
    assert [[lo,m['pending'],m['review'],m['fixed_review'],m['pending_without_xml'],m['review_without_xml']]
            for lo,m in sorted(byrange.items())]==data['counts']
    assert total['pending']==status['bodies']['not_covered'] and total['review']==status['all_queues']
    assert total['fixed_pending']==status['fixed_2348']['not_covered']
    assert total['fixed_review']==status['fixed_2348']['unresolved']
    assert total['pending_without_xml']==total['pending']
    for c in clusters:
        c.update(bycluster[c['cluster_id']])
    assert all(sum(c[key] for c in clusters)==possible[key] and possible[key]+remainder[key]==total[key] for key in total)
    bysigned=metrics()
    for c in clusters:
        if c['signed_roots']:
            bysigned.update(bycluster[c['cluster_id']])
    totals=dict(needs=total,by_main_range=bykind,split_pages_subset=split_only,
                signed_split_pages_subset=bysigned,reachable_unique=possible,unreachable_unique=remainder,
                review_xml_outcome=xml_review,reasons=reasons)
    return totals,buf.getvalue(),fields


def build():
    status,full,pieces,stored,split=anchors()
    ranges,archives,clusters=group(full,pieces,stored)
    check_group(full,pieces,stored,archives,clusters)
    check_placement(archives,clusters,ranges)
    totals,private,fields=summarize(status,ranges,clusters)
    totals.update(annual_files=len(full)+len(pieces),stored_files=len(stored),remaining_files=len(archives),
                  remaining_bytes=sum(x['bytes'] for x in archives),split_pages=len(split),clusters=len(clusters),
                  file_kinds=Counter(x['kind'] for x in archives),hosts=Counter(x['host'] for x in archives),
                  bytes_by_kind={k:sum(x['bytes'] for x in archives if x['kind']==k)
                                 for k in sorted({x['kind'] for x in archives})})
    pins={p.relative_to(D).as_posix():sha(p) for p in [CHECK,INVENTORY,PRIOR,PLACEMENT,
          R/'annual_archive_summary.json',R/'body_queue3108.json',R/'review_status3108.json',
          R/'catalog_xml3108_months18.json',R/'queues3108.json',R/'exclusion3108.json',
          P/'expansion'/'p06.proof',P/'expansion'/'p06.done',P/'logs'/'gpu05_source_p06.json',PROBE]}
    pins[NEEDS.relative_to(D).as_posix()]=hashlib.sha256(private).hexdigest()
    evidence=dict(raw_json_sha256=RAW_SHA,parquet=source_hashes(status),official_sha256sums=sha(OFFICIAL),
                  wiki_sources_sha256=sha(WIKI),needs_fields=fields,needs_csv=NEEDS.relative_to(D).as_posix(),
                  join_checks=['between','asof','bisect_right'],source_host='gpu04',
                  meaning='Pending and review are disjoint. Reachable means an interval or exact split page only.',
                  split_rule='Count each page once across all files. Signed roots only contribute pending split pages.',
                  order='Filename revision labels do not imply order or completeness.')
    return dict(checkpoint=3108,archives=archives,clusters=clusters,totals=totals,evidence=evidence,pins=pins,
                integrated=False,sample_drawn=False,draw_allowed=False,membership_changed=False),private


if __name__=='__main__':
    cli=argparse.ArgumentParser()
    mode=cli.add_mutually_exclusive_group()
    mode.add_argument('--probe-stdin',action='store_true')
    mode.add_argument('--capture',action='store_true')
    options=cli.parse_args()
    if options.probe_stdin:
        print(probe_stdin())
    else:
        if options.capture and not PROBE.exists():
            capture()
        report,private=build()
        write_once(NEEDS,private)
        write_once(OUT,(json.dumps(report,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode())
        print(json.dumps(report['totals'],sort_keys=True,indent=2))
