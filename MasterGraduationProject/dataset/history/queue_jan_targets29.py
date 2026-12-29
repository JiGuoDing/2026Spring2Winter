"""Plan a disjoint queue of stable-roster cases using only signed local January evidence."""
import gzip,json,sys
from collections import Counter,defaultdict
from base import db,P,D,R,sha,now
from jan_ranges import save,encoded,read,digest
from jan_download29 import RAW
from queue_jan_targets29_index import select,DIR,HOME,LOCATORS,MAP_HASH,INDEX_HASH

TARGETS=DIR/'targets.json.gz'
OUTPUT=R/'queue_jan_targets29.json'
PIN={'jan_joint29_storage':'6680c1c1a7a50d5c8bf3a84c2efbc5903689c49ba4df1031854b43c8d5a4f002',
     'jan_extra29':'e9b13b907134f1b6fee3ee7415afe9c2496fb474b5285d40c68e6d7e4fac3756',
     'jan_ranges3108':'a4020b02f7fe12e5f120032c417f179b03ec6067d6a246c03e9dc8e62663ebb7',
     'tail_january3108':'2340594740997581097c99fd35c80893fdc80f8a0ff61dd0b6b4b587fc24f472',
     'jan_stubs_projection':'2a730b6097dda268a84095a7bd644c5824272e495a6e0ab5e7a7cd375836c069',
     'jan_stubs_ready':'e53090d95308917606e38ef81ef92d22a245a1c34f29fc5de0c74bda064b2cd2'}
LOC_HASH='3d647598ed235e3b5b30ec238a64900ca756ba0bc04dc20f5b415d2c10e64b4f'

def cache(blocks,inputs):
    f=HOME/'jan_joint29_receipts.json'
    for ack in inputs['jan_joint29_storage']['receipts'].values():
        assert sha(f)==ack['ack']['hashes']['phase2_20261225/jan_joint29/jan_joint29_receipts.json']
    signed={r['key']:r for r in read(f)}
    assert len(signed)==403
    for j in inputs['jan_ranges3108']['batch']:
        xml=j['xml'];k=j['key']
        if not any((xml,b[0]) in blocks for s in j['spans'] for b in s['blocks']):continue
        p=RAW/k/'index.json';assert sha(p)==signed[k]['hashes']['index.json']
        index=read(p)
        assert index['xml']==xml and index['key']==k
        for b in index['blocks']:
            key=(xml,b['start'])
            if key not in blocks:continue
            item=blocks[key];assert 'cached' not in item and item['end'] in (None,b['end'])
            item.update(cached=k,offset=b['offset'],size=b['size'],sha256=b['sha256'])
    f=HOME/'extra29/index.json'
    assert sha(f)==inputs['jan_extra29']['sha256'][f.relative_to(D).as_posix()]
    for b in read(f)['blocks']:
        key=b['xml'],b['start']
        if key not in blocks:continue
        item=blocks[key];assert 'cached' not in item and item['end']==b['end']
        item.update(cached='extra29',offset=b['local_offset'],size=b['retained_bytes'],sha256=b['block_sha256'])

def records(chosen,inputs):
    stubs=defaultdict(list);full=defaultdict(list)
    parts=inputs['jan_stubs_projection']['parts']
    files=[]
    bound=inputs['tail_january3108']['inputs']
    for i in range(1,28):
        proof=P/'jan_all'/f'part{i:02d}.json'
        assert sha(proof)==bound[proof.relative_to(D).as_posix()]
        m=read(proof)
        f=proof.with_suffix('.parquet')
        assert m['source']==inputs['jan_stubs_ready']['hashes'][m['original']]
        assert sha(f)==bound[f.relative_to(D).as_posix()]==m['sha256']
        files.append(str(f))
        sample=P/'jan_stubs'/f'subset{i:02d}.jsonl.gz'
        assert sha(sample)==parts[sample.name]['sha256'] and parts[sample.name]['source']==m['source']
        with gzip.open(sample,'rb') as r:
            for obj in map(json.loads,r):
                if obj['page_id'] in chosen:full[obj['page_id']].append(obj)
    with db(threads=1,limit='520MB') as c:
        res=c.execute("""with wanted as (select unnest(?)::bigint page_id)
             select page_id,rev,ts,parent,nbytes,redirect,wiki,filename
             from read_parquet(?,filename=true) join wanted using(page_id) order by page_id,rev""",[sorted(chosen),files])
        for pid,rev,t,parent,n,redirect,wiki,filename in res.fetchall():
            stubs[pid].append(dict(rev=rev,ts=str(t),parent=parent or 0,nbytes=n,redirect=redirect,wiki=wiki,
                                   jan_part=[p.replace('\\','/') for p in files].index(filename.replace('\\','/'))+1))
    return stubs,full

def reject(row,loc,s,f):
    if not loc:return 'no_index_entry'
    if not s:return 'no_stub'
    if len(s)!=1:return 'ambiguous_stub'
    r=s[0]
    if r['rev']!=row['jan_rev']:return 'stub_revision'
    if r['nbytes']!=row['jan_bytes']:return 'stub_length'
    if r['redirect'] or not r['wiki'] or r['ts']>='2025-02-01':return 'stub_role_or_time'
    if loc['title']!=row['jan_title']:return 'index_title'
    if len(f)>1:return 'ambiguous_subset'
    if f:
        a=f[0]
        if (a['rev'],a['title'],a['nbytes'],a['parent'] or 0,a['ts'],a['model'],a['ns'],a['redirect'])!=(
            r['rev'],row['jan_title'],r['nbytes'],r['parent'],r['ts'],'wikitext',0,False):return 'subset_disagrees'
    return None

def run(check):
    assert __debug__ and sha(LOCATORS)==LOC_HASH
    chosen=select()
    for n,h in PIN.items():assert sha(R/(n+'.json'))==h
    inputs={n:read(R/(n+'.json')) for n in PIN}
    doc=json.loads(gzip.decompress(LOCATORS.read_bytes()))
    assert doc['queue']==MAP_HASH and doc['index']==INDEX_HASH and doc['script']==sha(D/'queue_jan_targets29_index.py')
    loc={r['page_id']:r for r in doc['rows']}
    assert loc.keys() | set(doc['missing'])==chosen.keys()
    blocks={};targets=[];held=[]
    stubs,full=records(chosen,inputs)
    for pid,row in sorted(chosen.items()):
        item=dict(page_id=pid,rev=row['jan_rev'],candidate_title=row['jan_title'],alternate_rev=row['opening_rev'],
                  next_check=row['next_check'],previous=row['next_check'],in_fixed=row['in_fixed'],prior_kind=row['kind'],
                  prior_quality=row['quality'],dec_rev=row['dec_rev'],prior_source=row['source'],prior_assessment=row['assessment'])
        reason=reject(row,loc.get(pid),stubs[pid],full[pid])
        if reason:
            held.append(dict(**item,reason=reason,index_record=loc.get(pid),stubs=stubs[pid],subset=full[pid]))
            continue
        item.update(loc[pid]);item.update(stubs[pid][0])
        item.update(title_source='roster',expected_digest=full[pid][0]['digest'] if full[pid] else None)
        targets.append(item)
        key=(item['xml'],item['start'])
        b=blocks.setdefault(key,dict(source=item['source'],xml=item['xml'],start=item['start'],end=item['end_inclusive'],pages=[]))
        assert b['end']==item['end_inclusive']
        b['pages'].append(pid)
    cache(blocks,inputs)
    ordered=sorted(blocks.values(),key=lambda b:(b['source'],b['start']))
    assert len(targets)+len(held)==1329 and len({r['rev'] for r in targets})==len(targets)
    data=gzip.compress(encoded(dict(targets=targets,held=held,blocks=ordered)),mtime=0)
    out=encoded(dict(pins=PIN,queue_sha256=MAP_HASH,index_sha256=INDEX_HASH,locators_sha256=LOC_HASH,
         script=sha(D/'queue_jan_targets29.py'),targets_sha256=digest(data),selected=len(chosen),
         targets=len(targets),held=len(held),reasons=Counter(r['reason'] for r in held),
         by_route=Counter(r['next_check'] for r in targets),fixed=sum(r['in_fixed'] for r in targets),
         same_revision_as_opening=sum(r['alternate_rev']==r['rev'] for r in targets),
         original_stub_digest_available=sum(bool(r['expected_digest']) for r in targets),blocks=len(ordered),
         cached=sum('cached' in b for b in ordered),extra29=sum(b.get('cached')=='extra29' for b in ordered),
         bytes_needed=sum(b['end']-b['start']+1 for b in ordered if b['end'] is not None and 'cached' not in b),
         open_ends=sum(b['end'] is None and 'cached' not in b for b in ordered),draw_allowed=False,
         integrated=False,retrieved_bodies=False,
         limits='Stable roster evidence, not an opening revision decision. Different-opening category may include same revision with missing or unequal length.'))
    if check:assert TARGETS.read_bytes()==data and OUTPUT.read_bytes()==out
    else:save(TARGETS,data);save(OUTPUT,out)
    print(now(),sha(OUTPUT),out.decode()[-730:])

if __name__=='__main__':run(sys.argv[1:]==['--check'])
