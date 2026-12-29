"""Read signed January stub XML and retrospective revision-month events for the separate queue only."""
import gzip,hashlib,json,re,sys,xml.etree.ElementTree as ET
from collections import Counter,defaultdict
from concurrent.futures import ThreadPoolExecutor
from base import P,D,R,sha,db,now
from jan_ranges import save,read,encoded,digest
from queue_jan_targets29 import TARGETS,OUTPUT,DIR,PIN
from jan_ownership29 import CHECK as MONTH_DIR, FINAL as MONTHLY

OUT=R/'queue_jan_evidence29.json'
DETAILS=DIR/'evidence.jsonl.gz'
PROOF=DIR/'evidence'
PINS={**PIN,'queue_jan_targets29':'9aa222b4912b4fdf6cb8dd1a3344a3d9f5d9226662ab5da8257ad3e3c1642ea2',
      'jan_ownership29':'66f001fdccd6325c16150057791d0fbfa97121f79a383e44efae897852d16fae',
      'jan_stubs':'ec69fc847161d1fbc366b90577828ed1bc5f83b0f2873b55a3e5fb47a41b04de',
      'jan_stubs_storage':'b371abeb698caa8e789ab2196ffa654a1f4bd8afe0b46b05de1e7d3e8c5c3166'}

class Tee:
    def __init__(self,raw):
        self.raw=raw;self.md1=hashlib.sha1();self.md2=hashlib.sha256()
    def read(self,n=-1):
        piece=self.raw.read(n)
        self.md1.update(piece);self.md2.update(piece)
        return piece

def parse_page(node):
    rev,=node.findall('revision')
    txt=rev.find('text')
    if txt is None:txt=rev.find('.//text')
    h=rev.findtext('sha1');inline=txt.get('sha1') if txt is not None else None
    if h and inline and h!=inline:raise ValueError('revision and text digest disagree')
    stamp=rev.findtext('timestamp')
    assert stamp and stamp<'2025-02-01' and re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ',stamp)
    n=txt.get('bytes') if txt is not None else None
    return dict(page_id=int(node.findtext('id')),rev=int(rev.findtext('id')),title=node.findtext('title').replace(' ','_'),
                ns=int(node.findtext('ns')),model=rev.findtext('model'),redirect=node.find('redirect') is not None,
                ts=stamp[:-1].replace('T',' '),nbytes=int(n) if n else None,parent=int(rev.findtext('parentid') or 0),
                digest=h or inline,digest_origin='revision/sha1' if h else ('text/@sha1' if inline else None))

def stub_probe(path,wanted,expected):
    result=[];scanned=0
    with path.open('rb') as raw:
        tap=Tee(raw)
        with gzip.GzipFile(fileobj=tap,mode='rb') as stream:
            tail=b''
            while buf:=stream.read(4<<20):
                spans=(tail+buf).split(b'</page>')
                tail=spans.pop()
                assert len(tail)<16<<20
                for part in spans:
                    scanned+=1
                    a=part.find(b'<page>');b=part.find(b'<id>',a);end=part.find(b'</id>',b)
                    assert 0<=a<b<end
                    pid=int(part[b+4:end])
                    if pid not in wanted:continue
                    obj=parse_page(ET.fromstring(part[a:]+b'</page>'))
                    assert obj['page_id']==pid
                    result.append(dict(obj,ordinal=scanned))
            assert b'<page>' not in tail
        assert raw.tell()==expected['size'] and tap.md1.hexdigest()==expected['sha1'] and tap.md2.hexdigest()==expected['sha256']
    return result,scanned

def rows_from_stub(targets,inputs,rebuild):
    manifest=inputs['jan_stubs']['files'];ready=inputs['jan_stubs_ready'];subset=inputs['jan_stubs_projection']
    root=P/'jan_stubs';ids=root/'ids.txt'
    assert sha(ids)==subset['targets'] and ready['pins']==subset['pins']==PINS['jan_stubs']
    wanted={int(x) for x in ids.read_bytes().splitlines()}
    assert len(wanted)==subset['ids']
    result={};sources={};prior={}
    for i in range(1,28):
        src=f'enwiki-20250123-stub-articles{i}.xml.gz'
        filename=f'subset{i:02}.jsonl.gz'
        prev=subset['parts'][filename]
        exp=dict(**manifest[src],sha256=ready['hashes'][src])
        assert prev['source']==exp['sha256'] and prev['targets']==subset['targets']
        assert sha(root/filename)==prev['sha256']
        with gzip.open(root/filename,'rb') as stream:
            for row in map(json.loads,stream):
                pid=row['page_id']
                if pid in targets:
                    assert pid not in prior and pid in wanted
                    prior[pid]=row
        chosen={k for k,t in targets.items() if t['jan_part']==i}
        key=PROOF/f'stub{i:02}.json'
        meta=dict(source=src,signature=exp,subset=filename,subset_sha256=prev['sha256'],targets_sha256=digest(encoded(sorted(chosen))))
        if rebuild or not key.exists():
            rows,n=stub_probe(root/src,chosen,exp)
            assert n==prev['counts']['pages']
            assert len(rows)==len(chosen)
            save(key,encoded(dict(meta=meta,rows=rows,count=n)))
        record=read(key)
        assert record['meta']==meta and record['count']==prev['counts']['pages']
        assert {r['page_id'] for r in record['rows']}==chosen
        sources[i]=dict(**meta,sha256=sha(key))
        for r in record['rows']:
            pid=r['page_id']; t=targets[pid]
            assert pid not in result and (pid in prior)==(pid in wanted)
            if pid in prior:
                assert all(v==r[k] for k,v in prior[pid].items())
                assert prior[pid]['digest']==t['expected_digest']
            else:assert t['expected_digest'] is None
            result[pid]=dict(r,part=i,from_prior_subset=pid in prior)
        print(now(),'stub',i,len(result),flush=True)
    assert len(prior)==117 and result.keys()==targets.keys()
    return result,sources

def rows_from_events(targets,inputs,rebuild):
    months=defaultdict(list);owners=defaultdict(list);src={}
    signed=inputs['jan_ownership29']
    for t in targets.values():months[t['ts'][:7]].append(t['rev'])
    assert len(months)==51
    with db(threads=1,limit='420MB') as c:
        for month,revs in sorted(months.items(),reverse=True):
            assert len(revs)==len(set(revs))
            receipt=MONTH_DIR/(month+'.json')
            assert sha(receipt)==signed['proofs'][month]
            prior=read(receipt)['bind']
            folder=P/('events' if month=='2024-12' else 'earlier')
            f=folder/(month+'.parquet');meta=folder/(month+'.json')
            assert sha(meta)==prior['metadata'] and prior['month']==month and prior['script']==signed['script']
            size=read(meta)['bytes']
            stat=f.stat()
            assert stat.st_size==size and stat.st_mtime_ns<=receipt.stat().st_mtime_ns
            assert read(meta)['input']==f'2026-11.enwiki.{month}.tsv.bz2'
            if month<'2024-12':assert prior['sha256']==read(meta)['parquet_sha256']
            key=PROOF/f'{month}.json'
            fields=dict(month=month,prior_sha256=prior['sha256'],proof=sha(receipt),size=size,
                        revision_set_sha256=digest(encoded(sorted(revs))))
            if rebuild or not key.exists():
                if len(revs)>5:
                    sql="""with selected as (select unnest(?)::bigint as rev)
                            select e.page_id,e.rev,e.ts,e.parent,e.nbytes,e.content_hash,e.title,e.ns,e.source_month,e.source_row
                            from read_parquet(?) e join selected using(rev) where e.entity='revision' and e.action='create'
                            and e.ts<'2025-02-01' order by e.rev,e.source_row"""
                    args=[revs,str(f)]
                else:
                    sql="""select page_id,rev,ts,parent,nbytes,content_hash,title,ns,source_month,source_row
                        from read_parquet(?) where entity='revision' and action='create' and ts<'2025-02-01' and (
                        """+' or '.join('rev=?' for _ in revs)+') order by rev,source_row'
                    args=[str(f),*revs]
                cur=c.execute(sql,args);cols=[v[0] for v in cur.description]
                data=[]
                for row in cur.fetchall():
                    event=dict(zip(cols,row,strict=True));event['ts']=str(event['ts'])
                    data.append(event)
                assert f.stat().st_size==size and f.stat().st_mtime_ns==stat.st_mtime_ns
                save(key,encoded(dict(meta=fields,rows=data)))
            d=read(key);assert d['meta']==fields
            for event in d['rows']:
                assert event['source_month']==month and event['rev'] in revs and event['ts']<'2025-02-01'
                owners[event['rev']].append(event)
            src[month]=dict(**fields,sha256=sha(key))
            print(now(),'events',month,len(owners),flush=True)
    return owners,src

def material(rebuild):
    assert __debug__
    PROOF.mkdir(exist_ok=True)
    for n,h in PINS.items():assert sha(R/(n+'.json'))==h,n
    inputs={n:read(R/(n+'.json')) for n in PINS}
    assert sha(TARGETS)==inputs['queue_jan_targets29']['targets_sha256']
    targets={r['page_id']:r for r in json.loads(gzip.decompress(TARGETS.read_bytes()))['targets']}
    assert len(targets)==len({r['rev'] for r in targets.values()})==1329
    with ThreadPoolExecutor(max_workers=2) as pool:
        events=pool.submit(rows_from_events,targets,inputs,rebuild)
        stubs=pool.submit(rows_from_stub,targets,inputs,rebuild)
        return targets,stubs.result(),events.result()

def relation(t):
    if t['alternate_rev'] is None:return 'no_opening'
    if t['alternate_rev']!=t['rev']:return 'different_revision'
    if t['prior_quality']=='missing':return 'same_revision_unreadable'
    return 'same_revision_needs_review'

def valid(h):
    return bool(h and re.fullmatch('[0-9a-z]{1,31}',h) and int(h,36)<1<<160)

def compare(t,s,events):
    if (t['page_id'],t['rev'])!=(s['page_id'],s['rev']):raise ValueError('stub binding')
    if t['ts']>='2025-02-01' or s['ts']>='2025-02-01':raise ValueError('opening bound')
    if t['expected_digest'] is not None and s['digest']!=t['expected_digest']:raise ValueError('wrong subset digest')
    if any(ev['rev']!=t['rev'] or ev['ts']>='2025-02-01' for ev in events):raise ValueError('mixed events')
    if not all(s[k]==t[k] for k in ('title','parent','ts','nbytes')) or s['redirect'] or s['model']!='wikitext' or s['ns']!=0:
        return 'stub_metadata_mismatch',{}
    if not valid(s['digest']):return 'stub_digest_missing_or_invalid',{}
    if not events:return 'no_revision_event',{}
    if len(events)!=1:return 'multiple_revision_events',{}
    event=events[0]
    h=event.get('content_hash')
    if h and not valid(h):raise ValueError('invalid event digest')
    checks=dict(owner=event['page_id']==t['page_id'],revision=event['rev']==t['rev'],
                title=(event['title'] or '').replace(' ','_')==t['title'],namespace=event['ns']==0,
                timestamp=event['ts']==t['ts'],parent=(event['parent'] or 0)==t['parent'],
                length=event['nbytes']==t['nbytes'] if event['nbytes'] is not None else None,
                digest=int(h,36)==int(s['digest'],36) if h else None)
    if not checks['owner']:return 'different_event_owner',checks
    if not checks['timestamp'] or not checks['parent']:return 'timestamp_or_parent_mismatch',checks
    if checks['length'] is False or checks['digest'] is False:return 'event_content_mismatch',checks
    if not checks['title'] or not checks['namespace']:return 'name_or_namespace_differs',checks
    if checks['length'] is None or checks['digest'] is None:return 'event_payload_incomplete',checks
    return 'same_owner_name_metadata_and_digest',checks

def report(data,check):
    targets,(stubs,stub_inputs),(events,event_inputs)=data
    storage=read(R/'jan_stubs_storage.json')['files']
    for i,src in stub_inputs.items():
        ack=storage[src['source']]
        assert (ack['sha256'],ack['bytes'])==(src['signature']['sha256'],src['signature']['size'])
        src['raw_receipt']=ack['manifest']
    stats=Counter();by_digest=defaultdict(Counter);by_prior=defaultdict(Counter);by_relation=defaultdict(Counter)
    in_fixed=Counter();info=defaultdict(Counter);origins=Counter();out=[]
    for pid,t in sorted(targets.items()):
        s=stubs[pid];matches=events[t['rev']]
        k,fields=compare(t,s,matches)
        g=relation(t)
        stats[k]+=1
        by_relation[g][k]+=1;by_prior[t['next_check']][k]+=1
        by_digest['previous_subset' if t['expected_digest'] else 'newly_extracted'][k]+=1
        if t['in_fixed']:in_fixed[k]+=1
        for f,v in fields.items():info[f]['unknown' if v is None else 'match' if v else 'differs']+=1
        origins[s['digest_origin'] or 'missing']+=1
        out.append(encoded(dict(page_id=pid,rev=t['rev'],in_fixed=t['in_fixed'],next_check=t['next_check'],
            opening_relation=g,alternate_rev=t['alternate_rev'],stub_digest=s['digest'],stub=s,
            expected_digest=t['expected_digest'],event_check=k,checks=fields,events=matches,
            eligibility_changed=False)))
    assert sum(stats.values())==1329 and sum(by_digest['previous_subset'].values())==117
    raw=b''.join(out)
    if not check:save(DETAILS,gzip.compress(raw,mtime=0,compresslevel=4))
    assert gzip.decompress(DETAILS.read_bytes())==raw
    doc=dict(inputs=PINS,script=sha(D/'queue_jan_evidence29.py'),subset_extractor=sha(D/'stub_index.py'),
         targets_sha256=sha(TARGETS),details_sha256=sha(DETAILS),compared=len(targets),stub_parts=len(stub_inputs),
         event_months=len(event_inputs),fields=info,by_event=stats,by_next_check=by_prior,by_opening_relation=by_relation,
         by_digest_origin=by_digest,in_fixed=in_fixed,stub_digest_fields=origins,stub_sources=stub_inputs,
         event_sources=event_inputs,sampling_decision=False,integrated=False,draw_allowed=False,
         scope=[
          'Expected digests in the earlier target list are a projection of the 20250123 stub selected by a prior page ID list. No imputation into the old target file.',
          'Each compressed stub file was read sequentially and compared to its official SHA1 and previously signed SHA256. Page positions are one-based within the file.',
          'Monthly records are from the retrospective 2026-11 history product, matched by revision first and limited to the expected month before the opening. Historical ownership may be reconstructed.',
          'Monthly data checks reuse previously signed full-file hashes after checking metadata, file length and modification times. No second full-file hashing.',
          'January multistream and stub are the same export cycle. No body was read, no post-opening event was used, and no sampling eligibility was changed.'])
    if check:assert OUT.read_bytes()==encoded(doc)
    else:save(OUT,encoded(doc))
    print(now(),sha(OUT),dict(stats),dict(by_digest),flush=True)

if __name__=='__main__':
    if sys.argv[1:] not in ([],['--check'],['--refresh-check']):raise ValueError('unknown mode')
    report(material(sys.argv[1:]==['--refresh-check']),bool(sys.argv[1:]))
