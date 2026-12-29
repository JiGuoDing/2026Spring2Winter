"""Inspect only the syntax and checksums of pre-opening uncertain source revisions on both hosts."""
import gzip,sys,re,inspect,json
from collections import Counter,defaultdict
from concurrent.futures import ThreadPoolExecutor
from ties_identity29 import D,R,P,BASE,CLASSIFIER,sha,save,now,read,encoded,digest,routes
from redirect_source import classify
DETAIL=BASE/'uncertain_identity29_sources.json.gz'
OUT=R/'uncertain_identity29.json'
PINS={
 'identity_projection29':'2a5dc61998929ac627bbfffee4bf2e79a418dad0cd2229b172562a019970c2ae',
 'queue_map29':'8ad244351aa3252ff3bd3615bf84bffa554bba347bf19049a104c511c51ef8e8',
 'catalog_xml3108_months18':'b250970ba47845d29d4ec6ac8688439a3fc4c8303037035723e8f87be3861486',
 'absent_identity29':'81e3817a851315d340a83075cbadef29880055b3ab13a6a9af12abc64a15b9a9'}
HELPER='9f0bf7aff9d183acd1c4c9cff97bca2f80916951d9c8623d07e13c17136312cc'

def syntax(raw):
    """Return whitelisted structural facts only. Do not resolve the destination."""
    assert classify(raw)[0]=='uncertain'
    text=raw.lstrip('\ufeff \t\r\n')
    trimmed=re.sub(r'\A(?:<!--.*?-->\s*)+','',text,flags=re.S)
    prefix=re.match(r'#(\s*)redirect(\s*:?\s*)',trimmed,re.I)
    assert prefix
    rest=trimmed[prefix.end():]
    token=re.match(r'\[\[(.*?)\]\]',rest,re.S)
    payload=token.group(1) if token else ''
    name=payload.partition('|')[0].partition('#')[0].strip(' _')
    tail=rest[token.end():] if token else rest
    flags=dict(leading_bom=raw.startswith('\ufeff'),leading_comment=trimmed!=text,comment_anywhere='<!--' in text,
        xml_like=bool(re.search(r'<[/!?a-zA-Z]',trimmed)),hash_gap=bool(prefix[1]),has_colon_separator=':' in prefix[2],
        link=bool(token),name=bool(name),pipe='|' in payload,fragment='#' in payload,colon=':' in name,
        braces=bool(re.search('[{}]',payload)),angle=bool(re.search('[<>]',payload)),controls=bool(re.search(r'[\x00-\x1f]',payload)),
        nested_bracket=bool(re.search(r'[\[\]]',payload)),amp='&' in name,percent='%' in name,
        possible_entity=bool(re.search(r'&(?:#(?:[xX][0-9a-fA-F]+|\d+)|[A-Za-z][A-Za-z0-9]+);',payload)),
        possible_escape=bool(re.search(r'%[0-9a-fA-F]{2}',name)),comment_after='<!--' in tail,
        template_after='{{' in tail,has_other_content=bool(tail.strip()),replacement_char='\ufffd' in text)
    # Mirror the unchanged classifier in priority order. Do not infer effective redirect behavior.
    if flags['leading_comment']:kind='leading_comment'
    elif flags['hash_gap']:kind='space_after_hash'
    elif not flags['link']:kind='no_immediate_complete_link'
    elif flags['pipe']:kind='piped_link'
    elif any(flags[k] for k in ('braces','angle','nested_bracket','controls')):kind='link_markup_or_control'
    elif not name:kind='empty_local_name'
    elif flags['possible_entity']:kind='possible_entity'
    elif flags['amp'] and flags['percent']:kind='ampersand_and_percent'
    elif flags['amp']:kind='literal_ampersand'
    elif flags['possible_escape']:kind='possible_percent_escape'
    elif flags['percent']:kind='literal_percent'
    else:kind='other'
    return dict(reason=kind,flags=sorted(k for k,v in flags.items() if v))

CLI=r"""
import ctypes as ct,sqlite3
from contextlib import closing
z=ct.CDLL('libzstd.so.1')
z.ZSTD_decompress.argtypes=[ct.c_void_p,ct.c_size_t,ct.c_void_p,ct.c_size_t]
z.ZSTD_decompress.restype=ct.c_size_t
result={};total=0;size_read=0
for job,info in args.items():
    folder=root/'shards'/job
    manifest=root.parent/info['receipt']
    assert digest(manifest)==info['manifest_hash']
    rows={x.split('  ',1)[1]:x.split('  ',1)[0] for x in manifest.read_text().splitlines()}
    ix=folder/'index.sqlite'
    assert ix.resolve()==ix and (folder/'body.zst').resolve()==folder/'body.zst'
    assert digest(ix)==rows[ix.relative_to(root.parent).as_posix()]==info['index_sha256']
    with closing(sqlite3.connect(ix.as_uri()+'?mode=ro&immutable=1',uri=True)) as c,(folder/'body.zst').open('rb') as f:
        c.execute('pragma query_only=ON');c.execute('pragma temp_store=memory');c.execute('pragma cache_size=-25000')
        groups={}
        for p in info['pages']:
            q=c.execute('''select page as page_id,rev,ts,parent,bytes as nbytes,status as quality,digest,kind,block,offset
                from revision where page=? and ts=(select max(ts) from revision where page=? and ts<'2025-02-01')
                order by rev''',[p,p])
            names=[d[0] for d in q.description]
            entry,=[dict(zip(names,x)) for x in q.fetchall()]
            assert entry['quality']=='ok' and entry['kind']=='uncertain'
            groups.setdefault(entry['block'],[]).append(entry)
        for block,objects in sorted(groups.items()):
            addr,n,size,h=c.execute('select addr,compressed,raw,sha256 from block where id=?',[block]).fetchone()
            f.seek(addr)
            assert 0<n<67108864 and 0<size<67108864
            data=f.read(n);assert len(data)==n
            buf=ct.create_string_buffer(size)
            assert z.ZSTD_decompress(buf,size,data,n)==size
            decoded=buf.raw
            assert hashlib.sha256(decoded).hexdigest()==h
            total+=1;size_read+=n
            for entry in objects:
                p=entry['page_id'];assert p not in result
                i=entry['offset'];length=entry['nbytes']
                assert 0<=i<i+length<=size
                body=decoded[i:i+length]
                assert int(hashlib.sha1(body).hexdigest(),16)==int(entry['digest'],36)
                entry.update(syntax(body.decode()))
                entry.update(raw_sha256=hashlib.sha256(body).hexdigest(),block_sha256=h,job=job)
                result[p]=entry
print(json.dumps(dict(rows=result,blocks=total,compressed=size_read)))
"""

def selected():
    assert __debug__ and sha(D/'ties_identity29.py')==HELPER and sha(D/'redirect_source.py')==CLASSIFIER
    for n,h in PINS.items():assert sha(R/(n+'.json'))==h,n
    src=BASE/'queue_map29.jsonl.gz'
    assert sha(src)==read(R/'queue_map29.json')['data_sha256']
    with gzip.open(src) as f:items={r['page_id']:r for r in map(json.loads,f) if r['kind']=='uncertain'}
    assert len(items)==186
    prior=BASE/'identity_projection29.json.gz'
    assert sha(prior)==read(R/'identity_projection29.json')[prior.name]
    projected={x['page_id']:x for x in json.loads(gzip.decompress(prior.read_bytes())) if x['page_id'] in items}
    source=BASE/'absent_identity29.jsonl.gz'
    assert sha(source)==read(R/'absent_identity29.json')['details_sha256']
    with gzip.open(source) as f:group={r['page_id']:r for r in map(json.loads,f) if r['evidence_group']=='linked_birth_check_directive'}
    assert len(group)==83 and group.keys()<=items.keys()==projected.keys()
    for p,t in items.items():
        x=projected[p]
        assert x['rev']==t['opening_rev'] and x['quality']=='ok' and x['kind']=='uncertain' and x['ties']==1
        if p in group:assert group[p]['concordant_creation_and_head'] and group[p]['last_rev']==x['rev']
    return items,projected,group

def dump():
    from tail_frame_store29 import execute
    items,ix,focus=selected();receipts,plans=routes(items)
    classifier=(D/'redirect_source.py').read_text(encoding='utf8').split('def scan(')[0]
    code=classifier+'\n'+inspect.getsource(syntax)+'\n'+CLI
    parts={}
    with ThreadPoolExecutor(max_workers=2) as pool:
        workers={h:pool.submit(execute,h,code,v) for h,v in plans.items()}
        for h,w in workers.items():
            parts[h]=w.result()
            print(now(),h,len(parts[h]['rows']),parts[h]['blocks'],flush=True)
    spec=dict(receipts=receipts,plans=plans,inputs=PINS,classifier=CLASSIFIER,helper=HELPER,
              cli=digest(CLI.encode()),syntax=digest(inspect.getsource(syntax).encode()),parts=parts)
    raw=gzip.compress(encoded(spec),mtime=0)
    save(DETAIL,raw)
    print(now(),sha(DETAIL),flush=True)
ROSTER='34db6f0416535c8200be651501339ab0da8222170a90d949810d3547a33ad08a'
LATER=BASE/'uncertain_identity29_diagnostic.json.gz'
ROSTER_QUERY=r"""
sys.path.insert(0,'runtime/python313')
import duckdb
base=root/'rosters/feb01'
assert digest(base/'roster_verified.json')==args['manifest']
meta=json.loads((base/'roster_verified.json').read_bytes())
assert meta['complete'] and meta['dump_footer'].endswith('2025-02-01  9:31:21')
files=[]
for f,h in meta['parts'].items():
    assert digest(base/f)==h
    files.append(str(base/f))
c=duckdb.connect(config={'threads':1,'memory_limit':'2GB','temp_directory':''})
q=c.execute('''select page_id,rev,ns,is_redirect,nbytes from read_parquet(?)
           where page_id in (select unnest(?)::bigint) order by page_id''',[files,args['pages']])
names=[f[0] for f in q.description]
print(json.dumps([dict(zip(names,r)) for r in q.fetchall()]))
"""
def later():
    from tail_frame_store29 import execute
    items,ix,focus=selected()
    rows=execute('gpu04',ROSTER_QUERY,dict(manifest=ROSTER,pages=sorted(items)))
    assert len(rows)==len({r['page_id'] for r in rows}) and {r['page_id'] for r in rows}<=items.keys()
    data=dict(rows=rows,roster=ROSTER,query=digest(ROSTER_QUERY.encode()),used_for_selection=False)
    save(LATER,gzip.compress(encoded(data),mtime=0))
    print(now(),sha(LATER),len(rows))

SOURCE_HASH='b7f82eaef69ad7515dfb06bc70f95359bb587acf2787246e8528ad6a303e8c4c'
LATER_HASH='cdaefcf13d44c84b7f2419f0e2b3c227960db2497144b5d7ac88c78905a468cb'

def compare(r,later):
    if not later:return 'absent'
    if r['page_id']!=later['page_id']:raise ValueError('page mismatch')
    if r['rev']!=later['rev']:return 'different_revision'
    if r['nbytes']!=later['nbytes']:return 'different_length'
    if not later['is_redirect']:return 'same_version_not_redirect'
    return 'same_version_redirect_ns_'+str(later['ns'])

def stats(rows):
    return dict(pages=len(rows),reason=Counter(r['reason'] for r in rows),
                flags=Counter(k for r in rows for k in r['flags']),
                post_diagnostic=Counter(r['later_check'] for r in rows),
                january_same_revision_redirect=sum(r['january_same_revision_redirect'] for r in rows),
                january_prior_revision_redirect=sum(r['january_prior_revision_redirect'] for r in rows))

def report(check):
    items,ix,focus=selected()
    assert sha(DETAIL)==SOURCE_HASH and sha(LATER)==LATER_HASH
    evidence=json.loads(gzip.decompress(DETAIL.read_bytes()))
    later=json.loads(gzip.decompress(LATER.read_bytes()))
    assert evidence['inputs']==PINS and evidence['cli']==digest(CLI.encode()) and evidence['helper']==HELPER
    assert evidence['classifier']==CLASSIFIER and evidence['syntax']==digest(inspect.getsource(syntax).encode())
    assert later['roster']==ROSTER and later['query']==digest(ROSTER_QUERY.encode()) and not later['used_for_selection']
    by_id={r['page_id']:r for r in later['rows']}
    assert len(by_id)==len(later['rows']) and by_id.keys()<=items.keys()
    rows=[];blocks=set();hosts={}
    for host,part in evidence['parts'].items():
        assert host in ('gpu04','gpu05')
        hosts[host]=dict(pages=len(part['rows']),blocks=part['blocks'],compressed=part['compressed'])
        for p,r in part['rows'].items():
            pid=int(p);q=items[pid];expected=ix[pid]
            assert r['page_id']==pid and pid in evidence['plans'][host][r['job']]['pages']
            assert all(r[k]==expected[k] for k in ('rev','page_id','ts','parent','nbytes','digest','quality','kind'))
            assert r['ts']<'2025-02-01' and r['quality']=='ok' and r['kind']=='uncertain'
            blocks.add((host,r['job'],r['block']))
            rows.append(dict(page_id=pid,rev=r['rev'],reason=r['reason'],flags=r['flags'],prior=q['next_check'],
                    linked_birth=pid in focus,classification_retained=r['kind'],later_check=compare(r,by_id.get(pid)),
                    january_same_revision_redirect=bool(q['jan_redirect'] and q['jan_rev']==r['rev']),
                    january_prior_revision_redirect=bool(q['jan_redirect'] and q['jan_rev']!=r['rev'])))
    assert len(rows)==len({r['page_id'] for r in rows})==len(items)
    assert len(blocks)==sum(h['blocks'] for h in hosts.values())
    rows.sort(key=lambda r:r['page_id'])
    groups=sorted({r['prior'] for r in rows})
    info=dict(all_uncertain=stats(rows),linked_birth=stats([r for r in rows if r['linked_birth']]),
              by_prior={g:stats([r for r in rows if r['prior']==g]) for g in groups},rows=rows,
              by_host=hosts,shards=len(evidence['receipts']),unique_blocks=len(blocks),
              script=sha(D/'uncertain_identity29.py'),detail_sha256=SOURCE_HASH,post_diagnostic_sha256=LATER_HASH,
              sources=PINS,helper=HELPER,parser=CLASSIFIER,later_roster=ROSTER,used_later_for_selection=False,
              eligibility_changed=False,integrated=False,draw_allowed=False,
              limits=['Source syntax after XML decoding, no MediaWiki rendering or destination validity check.',
                      'Ampersands, entity-like strings, percent symbols and pipes can influence target parsing. A fragment flag records a # character only.',
                      'The February page table is a retrospective diagnostic and cannot decide opening membership or the opening namespace.',
                      'Each selected block was read once after index and receipt verification. No other bodies were inspected or exported.'])
    if not check:save(OUT,encoded(info))
    assert OUT.read_bytes()==encoded(info)
    print(now(),sha(OUT),info['shards'],info['unique_blocks'],info['all_uncertain'],info['linked_birth'])

if __name__=='__main__':
    if sys.argv[1:]==['--extract']:dump()
    elif sys.argv[1:]==['--diagnostic']:later()
    elif sys.argv[1:] in ([],['--check']):report(bool(sys.argv[1:]))
    else:raise ValueError('unknown mode')
