"""Read signed local projections only. From dataset/history run python -B tail_january.py.

This is a fixed comparison with the 3108 evidence, not an opening population edit.
--check reads the existing outputs and checks their exact bytes instead of creating them.
"""
import argparse
from bisect import bisect_right
import bz2
from collections import Counter
import csv
from datetime import datetime
import gzip
import hashlib
import io
import json
from pathlib import Path
import sys

D = Path(__file__).resolve().parent
P, R = D / 'private', D / 'results'
WORK = P / 'tail3108'
OUT = R / 'tail_january3108.json'
sys.path.append(str(D.parents[1] / 'design/research/public_data_audit_20261224/.deps'))
import duckdb


def require(valid, text):
    if not valid:
        raise ValueError(text)


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def pin(path, inputs, expected=None):
    signature = digest(path)
    require(expected is None or signature == expected, str(path))
    inputs[path.relative_to(D).as_posix()] = signature
    return path


def read(path, inputs, expected=None):
    return json.loads(pin(path, inputs, expected).read_bytes())


def population(inputs):
    path = pin(WORK/'evidence3108.json.gz', inputs,
               '55810082ba11c228eb1d317b170fd821c562dc4fd2824b66fd8d3a31ad76aebc')
    with gzip.open(path, 'rb') as f:
        src = json.load(f)
    require(src['checkpoint'] == 3108 and len(src['records']) == 199181, 'checkpoint')
    status = read(R/'review_status3108.json', inputs,
                  '2bf2f4b03e383736bfd15ec5e3a31ecf2c64d02571435da727afb9db81fd5973')
    require(src['pins']['childguard3108/combined.parquet'] == status['combined_sha256'], 'candidate digest')
    book = read(R/'catalog_xml3108_months18.json', inputs,
                'b250970ba47845d29d4ec6ac8688439a3fc4c8303037035723e8f87be3861486')
    inventory = pin(R/'annual_archive_routes.csv', inputs, src['inventory_sha256'])
    with inventory.open(encoding='utf-8-sig', newline='') as f:
        files = list(csv.DictReader(f))
    ranges = sorted((int(r['start_page']), int(r['end_page']), r['file'], r['sha256'])
                    for r in files if r['kind'] == 'range')
    starts = [lo for lo, *_ in ranges]
    split = {int(r['start_page']) for r in files if r['kind'] == 'revision_piece'}
    require(len(ranges)==3193 and sorted(split)==book['revision_pieces_pending'], 'annual inventory')
    require(all(a[1]<b[0] for a,b in zip(ranges, ranges[1:])), 'overlapping ranges')
    stored = {r['file']:r for r in book['routes']}
    require(len(stored)==3110, 'served range count')
    names = {'sqlite+zstd':'ordinary', 'sqlite+zlib':'legacy'}
    columns = src['fields']
    excluded, ids = Counter(), set()
    buckets = {'ordinary': [], 'legacy': [], 'unrouted': []}
    neighbors = None
    for values in src['records']:
        x = dict(zip(columns, values, strict=True))
        if not x['pending']:
            continue
        pid = x['page_id']
        require(pid not in ids and not x['review'] and x['no_xml']==1, 'duplicate or existing projection')
        ids.add(pid)
        i = bisect_right(starts,pid)-1
        lo,hi,file,checksum = ranges[i]
        within = i>=0 and pid<=hi
        require(x['bucket']==(lo if within else -1), 'route check')
        if within and file not in stored:
            excluded['pending_range'] += 1
            continue
        if pid in split:
            require(pid==4848272, 'unexpected page with remaining revision pieces')
            excluded['pending_revision_pieces'] += 1
            continue
        if within:
            item = stored[file]
            require((lo,hi,checksum)==(item['lo'], item['hi'], item['source_sha256']), 'input range')
            bucket = names[item['storage']]
        else:
            require(pid==31067464 and hi==31067462 and starts[i+1]==31067465, 'unmapped id')
            neighbors = [file, ranges[i+1][2]]
            bucket, file = 'unrouted', ''
        buckets[bucket].append((pid,x['candidate_rev'],x['candidate_route'],x['candidate_finding'],
                                x['in_fixed'],x['bucket'],file))
    require(len(ids)==status['bodies']['not_covered']==195312, 'wrong candidate count')
    require({g:len(v) for g,v in buckets.items()}=={'legacy':5796,'ordinary':33446,'unrouted':1}, 'wrong split')
    require(sum(excluded.values())+39243==len(ids), 'count reconciliation')
    return buckets, excluded, neighbors


def january_files(inputs):
    receipt = read(R/'jan_stubs_ready.json',inputs,
                   'e53090d95308917606e38ef81ef92d22a245a1c34f29fc5de0c74bda064b2cd2')
    files = []
    for i in range(1,28):
        meta = read(P/'jan_all'/f'part{i:02d}.json', inputs)
        require(meta['part']==i and meta['original']==f'enwiki-20250123-stub-articles{i}.xml.gz'
                and receipt['hashes'][meta['original']]==meta['source'], 'January projection source')
        part = pin(P/'jan_all'/f'part{i:02d}.parquet',inputs,meta['sha256'])
        require(part.stat().st_size==meta['bytes'], 'January parquet size')
        files.append(part.as_posix())
    return files


def exception(db, inputs):
    record = read(R/'historical_exception.json',inputs,
                  'ddb92a763d5d4cb5dbe26c9d729343b7c855f1f90f4751e10038bfcb3afcb1c8')
    rec = read(P/'logs/gpu04_opening_exception.json', inputs,
               '875d754fd7bed0975488236b92a31a251ef89721a2eb0d73707dfcef40ecc99b')
    body = P/'historical_exception/opening.wiki'
    index = body.parent/record['index_url'].split('/')[-1]
    for fn, local in [(index.name,index), ('1256595841.wiki',body), ('evidence.json',R/'historical_exception.json')]:
        path = 'phase2_20261225/exceptions/31067464/'+fn
        pin(local,inputs,rec['hashes'][path])
    blob = body.read_bytes()
    require(len(blob)==record['body_bytes']==2421 and hashlib.sha256(blob).hexdigest()==record['body_sha256']
            and int.from_bytes(hashlib.sha1(blob).digest(),'big')==int(record['revision_sha1'],36), 'revision bytes')
    source = index.read_bytes()
    require(hashlib.sha1(source).hexdigest()==record['index_sha1'], 'index')
    lines = bz2.decompress(source).splitlines()
    hits = [line for line in lines if line.split(b':',2)[1] == b'31067464']
    require(hits==[b'256879716:31067464:Hiroki Iizuka (footballer)'], 'index title and position')
    end = min(int(line.split(b':',1)[0]) for line in lines if int(line.split(b':',1)[0])>256879716)-1
    require(record['byte_range']==[256879716,end], 'index next block')
    meta = read(P/'earlier/2024-11.json',inputs)
    file = pin(P/'earlier/2024-11.parquet',inputs,meta['parquet_sha256'])
    event = db.execute("""select source_row,entity,action,title,ns,rev,parent,ts,nbytes,content_hash
                           from read_parquet(?) where page_id=31067464""",[str(file)]).fetchall()
    stamp = datetime.fromisoformat(record['ts'].removesuffix('Z'))
    require(event==[(2164829,'revision','create','Hiroki_Iizuka_(footballer)',0,
                     record['rev'],int(record['parent']),stamp,2421,record['revision_sha1'])], 'raw event')
    jan = db.execute("""select page_id,rev,jan_rev,jan_parent,jan_ts,jan_bytes,jan_redirect,jan_wiki from joined
                        where page_id=31067464""").fetchall()
    require(jan==[(record['page_id'],1256595841,1256595841,1164185720,stamp,2421,False,True)], 'raw snapshot')
    require(not record['redirect'] and not record['entire_xml_digest_verified'] and not record['full_history'],
            'overstated evidence')
    return dict(**record, title='Hiroki Iizuka (footballer)', event_source_row=2164829,
                receipt=rec['manifest'], archive_gap_explanation='unknown, no inference of deletion')


def event_files(inputs):
    files = []
    for month, expected in [('2025-02','3ea18247a0595f2dfacc79f93c7a723234d64b278c3a3c8556262cea8a17952e'),
                            ('2025-03','d76650e7919524f1174a73a2419546a40e42fe9a5b773febd2db0a3c32902fad')]:
        path = pin(P/'events'/(month+'.parquet'), inputs, expected)
        files.append(path.as_posix())
    return files


def compare(db, buckets, inputs):
    all_rows = [(*row,g) for g,items in buckets.items() for row in items]
    db.execute("""create temp table needs as select unnest(?)::bigint as page_id,unnest(?)::bigint as rev,
                unnest(?) as route,unnest(?) as finding,unnest(?) as in_fixed,unnest(?) as bucket,
                unnest(?) as archive,unnest(?) as cohort""", [list(col) for col in zip(*all_rows,strict=True)])
    db.execute("""create temp table joined as
        select n.*,j.rev jan_rev,j.parent jan_parent,j.ts jan_ts,j.nbytes jan_bytes,j.redirect jan_redirect,
               j.wiki jan_wiki,regexp_extract(j.filename,'part([0-9]+)[.]parquet',1) jan_part,
               case when j.page_id is null then 'absent'
                    when j.rev is null or n.rev is null then 'unknown_revision'
                    when j.rev<>n.rev then 'different_revision'
                    when j.redirect=false and j.wiki=true then 'same_revision_plain'
                    else 'same_revision_other' end as january_status
        from needs n left join read_parquet(?,filename=true) j using(page_id)""",[january_files(inputs)])
    require(db.execute('select count(*),count(distinct page_id) from joined').fetchone()==(39243,39243),
            'ambiguous January page')
    db.execute("""create temp table later as
        select n.page_id,count(*) event_rows,min(e.ts) first_event,
            min(e.ts) filter(where e.entity='page' and e.action='delete') first_delete,
            min(e.ts) filter(where e.entity='page' and e.action='restore') first_restore,
            min(e.ts) filter(where e.entity='page' and e.action='move') first_move,
            min(e.ts) filter(where e.entity='page' and e.action='merge') first_merge,
            min(e.ts) filter(where e.entity='revision' and e.parent=n.rev) first_child
        from needs n join read_parquet(?) e using(page_id)
        where e.ts>='2025-02-01' and e.ts<'2025-03-08' group by n.page_id""",[event_files(inputs)])
    return db.execute("""select * from joined left join later using(page_id) order by page_id""")


def totals(rows):
    stats = dict(pages=len(rows), january=Counter(x['january_status'] for x in rows),
                 findings=Counter(x['finding'] for x in rows),routes=Counter(x['route'] for x in rows),
                 post_opening={k:sum(x[k] is not None for x in rows)
                               for k in ('first_event','first_delete','first_restore','first_move','first_merge','first_child')})
    stats['by_finding'] = {k:Counter(x['january_status'] for x in rows if x['finding']==k) for k in stats['findings']}
    return stats


def build():
    inputs = {}
    pin(Path(__file__).resolve(), inputs)
    buckets, excluded, neighbors = population(inputs)
    with duckdb.connect(config={'threads':1,'memory_limit':'320MB','temp_directory':''}) as db:
        cursor = compare(db,buckets,inputs)
        names = [x[0] for x in cursor.description]
        rows = [dict(zip(names,x,strict=True)) for x in cursor.fetchall()]
        note = exception(db,inputs)
    require(len(rows)==39243 and all(x['event_rows'] is None for x in rows if x['cohort']=='unrouted'),
            'exception after opening')
    stats = totals(rows)
    require(stats['january']=={'same_revision_plain':36335,'different_revision':2400,'absent':508},'January count')
    files, groups = {}, {}
    for key in sorted(buckets):
        part = [x for x in rows if x['cohort']==key]
        groups[key] = totals(part)
        buf = io.StringIO(newline='')
        writer = csv.DictWriter(buf,fieldnames=names,lineterminator='\n')
        writer.writeheader()
        writer.writerows(part)
        files[WORK/f'january_{key}.csv.gz'] = gzip.compress(buf.getvalue().encode(),compresslevel=6,mtime=0)
    result = dict(checkpoint=3108,pending_before_tail=195312,excluded_remaining_sources=excluded,
        totals=stats,groups=groups,exception=note,neighbor_ranges=neighbors,inputs=inputs,
        files={k.relative_to(D).as_posix(): hashlib.sha256(b).hexdigest() for k,b in files.items()},
        definitions=dict(ordinary='Signed zstd ranges, no outstanding split. No row in 3108 opening projection.',
                         legacy='Signed zlib ranges, no row in 3108 projection. Raw legacy holdings checked separately.',
                         unrouted='Outside every annual range and not a revision piece.',
                         january='2025-01-23 main-namespace stubs. Equal revision, wiki=true, redirect=false, '
                                 'does not prove availability of a body or complete revision chain.',
                         post_opening='Observed events in [2025-02-01,2025-03-08) UTC. Per-page flags can overlap. '
                                      'Diagnostic only. No later event alters opening eligibility.',
                         limits='Absent or different at the January snapshot is not exclusion evidence. '
                                'Compare intervening events before using a revision. No changes to the population.'),
        full_history=False,sample_drawn=False,draw_allowed=False)
    files[OUT] = (json.dumps(result,sort_keys=True,indent=2,ensure_ascii=False)+'\n').encode()
    return result,files


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--check',action='store_true')
    args = parser.parse_args()
    result, files = build()
    for path, payload in files.items():
        if args.check or path.exists():
            require(path.read_bytes()==payload, str(path))
    for path,payload in files.items():
        if not args.check and not path.exists():
            with path.open('xb') as out:
                out.write(payload)
        require(path.read_bytes()==payload,str(path))
    print(json.dumps(result['totals'],sort_keys=True))


if __name__=='__main__':
    main()
