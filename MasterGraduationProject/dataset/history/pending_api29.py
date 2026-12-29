"""Check only unresolved version IDs, anonymously, without changing the candidate frame."""
from base import P,R,D,now,sha
from trace_january_blocks import HEADER
from jan_ranges import encoded,digest,read,save
from collections import Counter,defaultdict
import gzip,hashlib,json,requests,sys,time
from redirect_source import classify

HOME=P/'tail3108'
DIR=HOME/'pending_api29'
OUTPUT=R/'pending_api29.json'
URL='https://en.wikipedia.org/w/api.php'
SOURCE='e02abc958928dfd67778e5dbf31163a03d173c07f46955ea55354a14028a63a0'
MAX_RESPONSE=16*1024**2
BATCH=20
def inputs():
    assert __debug__ and sha(R/'opening_roles29.json')==SOURCE
    info=read(R/'opening_roles29.json')
    path=HOME/'opening_roles29.jsonl.gz'
    assert sha(path)==info['details_sha256']
    with gzip.open(path,'rb') as f:
        wanted=[r for r in map(json.loads,f) if r['role']=='unresolved']
    assert len(wanted)==len({r['page_id'] for r in wanted})==len({r['rev'] for r in wanted})==431
    assert Counter(r['body'] for r in wanted)==info['unresolved_by_reason']
    return sorted(wanted,key=lambda r:r['page_id'])

def args_for(revs):
    assert len(revs)==len(set(revs)) and 1<=len(revs)<=BATCH
    return dict(action='query',format='json',formatversion=2,prop='revisions',
                revids='|'.join(map(str,revs)),rvprop='ids|timestamp|size|sha1|contentmodel|content',rvslots='main',maxlag=5)

def split(query,revs):
    result={}
    for a in query.get('badrevids',[]):
        r=int(a['revid'] if isinstance(a,dict) else a)
        assert r in revs and r not in result
        result[r]=dict(status='badrevids')
    for page in query.get('pages',[]):
        for record in page.get('revisions',[]):
            r=record['revid']
            assert r in revs and r not in result
            result[r]=dict(status='visible',reported_page=page.get('pageid'),reported_ns=page.get('ns'),
                           reported_title=page.get('title'),metadata=record)
    return result

def fetch():
    wanted=inputs();DIR.mkdir(exist_ok=True)
    batches=[wanted[i:i+BATCH] for i in range(0,len(wanted),BATCH)]
    counts=Counter()
    with requests.Session() as c:
        for i,batch in enumerate(batches):
            path=DIR/f'batch{i:02}.json.gz'
            revs=[v['rev'] for v in batch]
            params=args_for(revs)
            if not path.exists():
                for attempt in range(4):
                    time.sleep(1.5+attempt*10)
                    c.cookies.clear()
                    with c.get(URL,params=params,headers=HEADER,stream=True,timeout=(12,40),allow_redirects=False) as response:
                        if response.status_code in (403,429):raise RuntimeError('service refusal '+str(response.status_code))
                        if response.status_code in (502,503,504):continue
                        response.raise_for_status()
                        assert response.status_code==200 and 'application/json' in response.headers.get('Content-Type','')
                        buf=bytearray()
                        for chunk in response.iter_content(65536):
                            if len(buf)+len(chunk)>MAX_RESPONSE:raise ValueError('bad response size')
                            buf.extend(chunk)
                        data=json.loads(buf)
                        if data.get('error',{}).get('code')=='maxlag':continue
                        assert not data.get('error') and not data.get('warnings') and 'query' in data and 'continue' not in data
                        result=split(data['query'],revs)
                        assert result.keys()==set(revs)
                        raw=dict(utc=now(),url=URL,params=params,source=SOURCE,sha256=digest(buf),body=data)
                        save(path,gzip.compress(encoded(raw),mtime=0))
                        break
                else:raise RuntimeError('transient error')
            obj=json.loads(gzip.decompress(path.read_bytes()))
            assert obj['params']==params and obj['source']==SOURCE and obj['url']==URL
            found=split(obj['body']['query'],revs)
            assert found.keys()==set(revs)
            counts.update(r['status'] for r in found.values())
            print(now(),i+1,len(batches),dict(counts),flush=True)
def immutable_query():
    if (DIR/'fetchA.err').exists():
        raise RuntimeError('Stopped on HTTP 429. No more public API requests in this collection.')
    fetch()

PINS={'jan_owner_path29':'d08c909c09f4da532ce13ee3e036202ebb035c3ab341baa14f1e26a779ae4b92',
      'jan_reconcile29':'d1f85bbc1b1be7d4621800198f05a9b71535c1df09b4a163608fd59fcfe6fdae',
      'jan_extra29':'e9b13b907134f1b6fee3ee7415afe9c2496fb474b5285d40c68e6d7e4fac3756',
      'tail_ties29':'9c7844d92046a8fc351186826c7ba83fe32b7f007cd91ecc194cc0256ad6f319',
      'feb_targets29':'b3bf0aab87ae83b1344c2f4e4d4261ac1353822abc55d82ca32be254dc92e14d'}
ERROR_HASH='92d3b266609585e780f4ef95b61dc833841e5255ec957f49a2ae3c7f5aea7ac5'
DETAILS=DIR/'observations.jsonl.gz'

def only(items):
    v,=items
    return v

def read_text_block(path,entry,extra):
    k,n,h=('local_offset','retained_bytes','block_sha256') if extra else ('offset','size','sha256')
    with path.open('rb') as f:
        f.seek(entry[k])
        raw=f.read(entry[n])
    assert len(raw)==entry[n] and digest(raw)==entry[h]
    return raw

def reread(p,jan,event,meta,block,folder,extra):
    from jan_repair_verify import verify_block
    assert jan['verified'] and jan['reason']=='ok' and jan['page_id']==p and jan['kind']=='no_directive'
    assert (jan['rev'],jan['parent'],jan['ts'],jan['nbytes'],jan['digest'])==(
            event['rev'],event['parent'],event['ts'],event['nbytes'],event['content_hash'])
    assert event['page_id']!=p
    assert meta['rev']==jan['rev'] and meta['page_id']==p and meta['nbytes']==jan['nbytes']
    assert meta['ns']==0 and meta['is_wikitext'] and not meta['is_redirect']
    raw=read_text_block(folder/('selected.bin' if extra else 'blocks.bin'),block,extra)
    row=only(verify_block(raw,{p:dict(jan,title=meta['title'],expected_digest=event['content_hash'],end_inclusive=block['end'])}))
    assert row['verified'] and row['event_digest_verified'] and row['raw_sha256']==jan['raw_sha256']
    return dict(rev=jan['rev'],ts=jan['ts'],parent=jan['parent'],nbytes=jan['nbytes'],expected_digest=jan['digest'],
                raw_sha256=row['raw_sha256'],title=meta['title'],event_owner=event['page_id'],kind=row['kind'],
                jan_batch=folder.name,jan_block=block['start'],jan_block_hash=digest(raw))

def old_data(wanted):
    for n,h in PINS.items():assert sha(R/(n+'.json'))==h
    path=HOME/'feb29/targets.json.gz'
    assert sha(path)==read(R/'feb_targets29.json')['target_sha256']
    refs={r['page_id']:r for r in json.loads(gzip.decompress(path.read_bytes()))}
    recon=read(R/'jan_reconcile29.json')
    owner=read(R/'jan_owner_path29.json')
    source=HOME/'jan_owner_path29.jsonl.gz'
    assert sha(source)==owner['details_sha256']
    with gzip.open(source) as f:owners={r['page_id']:r for r in map(json.loads,f) if r['prior']=='review_mismatch'}
    extra=read(R/'jan_extra29.json')
    special=only([r for r in read(R/'tail_ties29.json')['rows'] if r['assessment']=='different_revision'])
    assert len(owners)==27 and special['page_id']==12899072
    data={}
    for item in wanted:
        p=item['page_id'];rev=item['rev']
        if item['body'].startswith('february_'):
            ref=refs[p]
            assert ref['rev']==rev and ref['expected_digest'] and ref['ts']<'2025-02-01'
            data[p]={k:ref[k] for k in ('rev','ts','parent','title','nbytes','expected_digest')}
            continue
        if item['body']=='review_mismatch':
            x=owners[p]
            key=x['batch']
            assert x['event_payload_matches'] and x['assessment']=='corroborated_only'
            event=x['event'];pre=x['pre']
            assert all(pre[m]['exact_candidate'] and pre[m]['heads']==[p] for m in ('dec01','jan23'))
            assert not any(pre[m] for m in ('direct_children','later_revisions','page_actions','title_or_revision_logs'))
            meta=pre['jan23']['candidate']
            assert meta==pre['dec01']['candidate']
            receipt=HOME/'recovery29/receipts'/(key+'.json')
            assert sha(receipt)==recon['proofs'][key]
            folder=HOME/'recovery29/selected'/key
            hashes=read(receipt)['hashes']
            for name in ('index.json','records.json'):assert sha(folder/name)==hashes[name]
            jan=only([r for r in read(folder/'records.json')['rows'] if r['page_id']==p])
            block=only([b for b in read(folder/'index.json')['blocks'] if p in b['pages']])
            assert block['start']==jan['block']
            val=reread(p,jan,event,meta,block,folder,False)
            def role(stage):
                r=pre[stage]['other']
                if not r:return 'absent'
                if r['ns']!=0:return 'other_namespace'
                return 'redirect' if r['is_redirect'] else 'other_head'
            val.update(alternate_dec=role('dec01'),alternate_jan=role('jan23'),
                       retrospective_created_late=x['retrospective_clock']['created_at_or_after_opening'])
        else:
            assert item['body']=='hold_revision_conflict' and p==special['page_id']
            folder=HOME/'extra29'
            for name in ('index.json','checks.jsonl.gz'):
                assert sha(folder/name)==extra['sha256'][(folder/name).relative_to(D).as_posix()]
            with gzip.open(folder/'checks.jsonl.gz') as f:jan=only([r for r in map(json.loads,f) if r['page_id']==p])
            block=only([b for b in read(folder/'index.json')['blocks'] if p in b['pages']])
            meta=special['rosters']['jan23']
            assert meta==special['rosters']['dec01']
            event=only([r for r in special['retrospective_events'] if r['rev']==rev])
            assert event['page_id']==special['archive_match']['page_id']
            val=reread(p,jan,dict(event,content_hash=event['digest']),meta,block,folder,True)
            val.update(alternate_dec='not_checked_here',alternate_jan='not_checked_here')
        assert val['rev']==rev
        data[p]=val
    return data

def check_visible(ref,current):
    meta=current['metadata'];main=meta.get('slots',{}).get('main',{})
    if 'content' not in main or 'texthidden' in meta or 'suppressed' in meta:return dict(verdict='no_public_content')
    text=main['content']
    body=text.encode('utf-8')
    h=hashlib.sha1(body).hexdigest()
    tests=dict(rev=meta['revid']==ref['rev'],parent=meta.get('parentid')==ref['parent'],
        ts=meta.get('timestamp')==ref['ts'].replace(' ','T')+'Z' and ref['ts']<'2025-02-01',
        nbytes=len(body)==meta.get('size')==ref['nbytes'],sha1=h==meta.get('sha1') and int(h,16)==int(ref['expected_digest'],36),
        model=main.get('contentmodel')=='wikitext' and main.get('contentformat')=='text/x-wiki')
    if 'raw_sha256' in ref:tests['same_january_bytes']=digest(body)==ref['raw_sha256']
    kind=classify(text)[0]
    verdict='field_mismatch' if not all(tests.values()) else ('plain_exact' if kind=='no_directive' else 'role_'+kind)
    return dict(verdict=verdict,fields=tests,kind=kind,raw_sha256=digest(body))

def report(check):
    wanted=inputs();refs=old_data(wanted)
    assert sha(DIR/'fetchA.err')==ERROR_HASH
    assert 'service refusal 429' in (DIR/'fetchA.err').read_text(encoding='utf8')
    found={};proofs={};seen_time=[]
    batches=sorted(DIR.glob('batch*.json.gz'))
    assert len(batches)==15
    for i,path in enumerate(batches):
        revs=[r['rev'] for r in wanted[i*BATCH:(i+1)*BATCH]]
        assert path.name==f'batch{i:02}.json.gz'
        obj=json.loads(gzip.decompress(path.read_bytes()))
        assert obj['source']==SOURCE and obj['url']==URL and obj['params']==args_for(revs)
        assert 'continue' not in obj['body'] and 'error' not in obj['body'] and 'warnings' not in obj['body']
        batch=split(obj['body']['query'],revs)
        assert batch.keys()==set(revs) and not found.keys()&batch.keys()
        found.update(batch)
        proofs[path.name]=sha(path)
        seen_time.append(obj['utc'])
    assert seen_time==sorted(seen_time) and len(found)==300
    summary=defaultdict(Counter);out=[]
    for i,item in enumerate(wanted):
        p=item['page_id'];rev=item['rev'];ref=refs[p]
        r=found.get(rev)
        row=dict(page_id=p,rev=rev,earlier=item['body'],body_source='january' if 'raw_sha256' in ref else 'monthly_event',
            batch=i//BATCH,reference=ref)
        if not r:row.update(status='batch_refused_429' if i//BATCH==15 else 'not_requested')
        elif r['status']=='badrevids':row.update(status='badrevids')
        else:
            row.update(status='visible',reported_page=r['reported_page'],reported_ns=r['reported_ns'],
                       same_title=(r['reported_title'] or '').replace(' ','_')==ref['title'].replace(' ','_'),
                       current_same_page=r['reported_page']==p,**check_visible(ref,r))
            if 'event_owner' in ref:row['current_matches_retrospective_owner']=ref['event_owner']==r['reported_page']
        summary[item['body']][row['status']]+=1
        out.append(row)
    conflicts=[r for r in out if 'event_owner' in r['reference']]
    visible=[r for r in out if r['status']=='visible']
    assert len(conflicts)==28
    blob=gzip.compress(b''.join(encoded(r) for r in out),mtime=0)
    doc=dict(script=sha(D/'pending_api29.py'),source=SOURCE,pins=PINS,details_sha256=digest(blob),
             endpoint=URL,anonymous=True,fields=args_for([1])['rvprop'],maxlag=5,batch_size=BATCH,pause_seconds=1.5,
             batches=proofs,first=seen_time[0],last=seen_time[-1],error_log_sha256=ERROR_HASH,
             completed_batches=len(proofs),stop_http=429,attempted=320,planned=len(wanted),returned=len(found),
             status=Counter(r['status'] for r in out),by_earlier=summary,
             visible_payload=Counter(r['verdict'] for r in visible),visible_current_same_page=sum(r['current_same_page'] for r in visible),
             conflicts=dict(total=len(conflicts),verified_january_bodies=len(conflicts),matching_preopening_rosters=len(conflicts),
                api=Counter(r['status'] for r in conflicts),
                visible_current_matches_retrospective=sum(r.get('current_matches_retrospective_owner',False) for r in conflicts),
                same_january_bytes=sum(r.get('fields',{}).get('same_january_bytes',False) for r in conflicts),
                alternate_jan=Counter(r['reference']['alternate_jan'] for r in conflicts),
                alternate_dec=Counter(r['reference']['alternate_dec'] for r in conflicts)),
             limits=['Reported API owner and title cannot establish the owner at opening. These checks do not substitute page IDs or assign visits.',
                     'badrevids does not prove historical deletion. The last refused batch and later unattempted revisions are separate.',
                     'Ordered by page ID. The completed prefix cannot estimate coverage of the omitted revisions.',
                     'January bytes were reread from signed blocks under the original candidate page IDs. Only payload fields were compared across IDs.',
                     'Response files retain parsed JSON. Their file hashes cover canonical stored material. The recorded initial wire hash is for provenance only.'],
             eligible_changed=False,used_for_selection=False,draw_allowed=False,integrated=False)
    if not check:save(DETAILS,blob);save(OUTPUT,encoded(doc))
    assert DETAILS.read_bytes()==blob and OUTPUT.read_bytes()==encoded(doc)
    print(doc['status'],doc['visible_payload'],doc['conflicts'],sha(OUTPUT))

if __name__=='__main__':
    if sys.argv[1:]==['--fetch']:immutable_query()
    elif sys.argv[1:] in ([],['--check']):report(bool(sys.argv[1:]))
    else:raise ValueError('unsupported option')
