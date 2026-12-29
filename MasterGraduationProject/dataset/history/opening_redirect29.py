"""Audit the 192 opening redirect exclusions on local evidence only.

No new full-archive decode. Run python -B opening_redirect29.py [--check].
"""
import argparse,ctypes as ct,gzip,hashlib,json,os,sqlite3
from collections import Counter,defaultdict
from contextlib import closing
from pathlib import Path
from tail_january import D,P,R,WORK,duckdb,read,pin,require,digest
from redirect_source import classify

OUT=R/'opening_redirect29.json'
OPEN='2025-02-01'
START='2025-01-22'
PARSER='a69549aa93ad96caf1679ad26debbbb199cc97bc9037d69fd06677212e8a9901'
PACK='d9570289f91074846254b9991d19c02b1d643a9c99242fb53d91641f1847b94f'
ZSTD='48368ab0ca622d0ec12f41ce85d91f22866bf5da92c77a69a06483564c93816c'

def select(c,sql,args):
    cur=c.execute(sql,args)
    columns=[x[0] for x in cur.description]
    return [dict(zip(columns,r,strict=True)) for r in cur.fetchall()]

def group(rows):
    result=defaultdict(list)
    for r in rows:result[r['page_id']].append(r)
    return result

def by_page(rows):
    out={x['page_id']:x for x in rows}
    require(len(out)==len(rows),'duplicate ID')
    return out

def revision(r):
    return tuple(r[k] for k in ('page_id','rev','ts','parent','nbytes'))

def validate(p,x,events):
    require(x['kind'] in ('direct','qualified') and x['ties']==1 and x['quality']=='ok' and
            x['digest'] and START<=x['ts']<OPEN,'invalid source classification')
    require((p['page_id'],p['rev'],p['event_ts'],p['event_parent'],p['event_bytes'])==revision(x)
            and p['event_hash']==x['digest'] and p['nbytes']==x['nbytes'],'candidate evidence')
    require(all(START<=v['ts']<OPEN and v['page_id']==x['page_id'] for v in events),'window or page')
    heads=[r for r in events if r['ts']>=x['ts'] and r['entity']=='revision']
    require(len(heads)==1,'ambiguous or superseded')
    e=heads[0]
    require(e['action']=='create' and revision(e)==revision(x) and
            (e['ns'],e['title'],e['digest'])==(0,p['title'],x['digest']),'event or title')
    require(not [v for v in events if v['entity']=='page' and v['ts']>=x['ts']],'late page action')

def trace(events,head,stub):
    """Trace every transitional edit, independently of the subsequent roster."""
    edits=[e for e in events if e['entity']=='revision' and e['action']=='create']
    index={e['rev']:e for e in edits}
    require(len(index)==len(edits) and edits,'duplicate or missing revision')
    chain=[]
    rev=head
    while rev in index:
        e=index.pop(rev)
        require(not chain or e['ts']<=chain[-1]['ts'],'reversed chain')
        chain.append(e)
        rev=e['parent']
    require(not index and rev not in {e['rev'] for e in chain},'branch, cycle or gap')
    require(stub['page_id']==chain[-1]['page_id'] and stub['wiki'] and stub['ts']<OPEN,
            'January metadata')
    if rev==stub['rev'] and stub['ts']<=chain[-1]['ts']:relation='parent_of_first'
    elif any(revision(e)==revision(stub) for e in chain):relation='in_chain'
    else:relation='unlinked'
    return relation,[r['rev'] for r in chain[::-1]]

def legacy_text(records):
    """Read only the existing 19 legacy version payloads from the immutable bootstrap."""
    # Use the installed and pinned local Git runtime. Do not index the rest of the store.
    dll=Path(os.environ['LOCALAPPDATA'])/'Programs/Git/ucrt64/bin/libzstd.dll'
    require(digest(dll)==ZSTD,'local zstd version')
    z=ct.CDLL(str(dll))
    z.ZSTD_decompress.argtypes=[ct.c_void_p,ct.c_size_t,ct.c_void_p,ct.c_size_t]
    z.ZSTD_decompress.restype=ct.c_size_t
    path=P/'text/bootstrap.sqlite'
    results={}
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)) as conn:
        conn.execute('pragma query_only=on')
        for x in records:
            result=conn.execute("""select page,rev,ts,parent,v.nbytes,v.digest,payload from version v
                join body using(digest) where rev=?""",(x['rev'],)).fetchone()
            require(result and result[:5]==revision(x) and result[5]==x['digest'],'legacy binding')
            n=x['nbytes'];blob=result[6]
            require(0<n<2**20,'size limit')
            out=ct.create_string_buffer(n)
            require(z.ZSTD_decompress(out,n,blob,len(blob))==n and
                    int.from_bytes(hashlib.sha1(out.raw).digest(),'big')==int(x['digest'],36),'legacy digest')
            kind,target,fragment=classify(out.raw.decode('utf8'))
            require(kind==x['kind'],'legacy parser result')
            results[x['page_id']]=dict(body_sha256=hashlib.sha256(out.raw).hexdigest(),
                                       kind=kind,target=target,fragment=fragment)
    return results

def load(c,pins):
    joint=read(R/'jan_joint29_storage.json',pins,'6680c1c1a7a50d5c8bf3a84c2efbc5903689c49ba4df1031854b43c8d5a4f002')
    frame=read(R/'tail_frame29.json',pins,'2c175f7a8dc528ec820230abf9f31c8acf83407bf3ea6edd71287431ff394b36')
    require(joint['joined']['assessment']['redirect']==frame['assessment']['redirect']==192,'scope')
    with gzip.open(pin(WORK/'tail_frame29.jsonl.gz',pins,frame['overlay_sha256'])) as f:
        earlier=by_page([r for r in map(json.loads,f) if r['assessment']=='redirect'])
    src=read(R/'candidate_inputs29.json',pins,frame['inputs']['candidate_inputs29'])
    with gzip.open(pin(WORK/'candidate_inputs29.json.gz',pins,src['data_sha256'])) as f:
        d=json.load(f)
    selected=by_page([dict(zip(d['columns'],r,strict=True)) for r in d['rows'] if r[0] in earlier])
    proj=read(R/'tail_projection3108.json',pins,frame['inputs']['tail_projection3108'])
    item=proj['files']['review']
    table=pin(D/item['path'],pins,item['sha256'])
    rows=select(c,"""select page_id,rev,ts::varchar as ts,parent,nbytes,digest,quality,kind,ties,scope,source_job
          from read_parquet(?) where need='pending' and comparison='redirect' order by page_id""",[str(table)])
    require(len(rows)==192 and by_page(rows).keys()==selected.keys()==earlier.keys(),'key set')
    pin(D/'redirect_source.py',pins,PARSER)
    pin(D/'pack_history.py',pins,PACK)
    for job in sorted({r['source_job'] for r in rows}):
        spec=proj['sources'][job]
        if job.startswith('legacy_'):
            old=read(R/'tail_legacy3108.json',pins,proj['pins']['results/tail_legacy3108.json'])
            require(old['pins']['redirect_source.py']==PARSER,'legacy parser')
        else:
            rec=read(P/'tail29'/(job+'.proof'),pins,spec['proof'])
            control=rec['spec']['control']
            require(control['redirect_source.py']==PARSER and control['pack_history.py']==PACK and
                    rec['spec']['job']==job and rec['hashes'][f'phase2_20261225/shards/{job}/opening.tsv.gz']
                    ==spec['opening_sha256'],'archive binding')
    return rows,selected,earlier,src

def examine(c):
    pins={}
    pin(Path(__file__).resolve(),pins)
    rows,cands,earlier,src=load(c,pins)
    ids=list(cands)
    old=legacy_text([x for x in rows if x['scope']=='legacy'])
    require(len(old)==19,'legacy set')
    bridge=pin(P/'sample/jan22_31.parquet',pins,src['pins']['population/jan22_31.parquet'])
    events=group(select(c,"""select page_id,title,ns,ts::varchar as ts,entity,action,rev,parent,nbytes,
                         content_hash as digest from read_parquet(?) where page_id in ? order by page_id,ts,rev""",
                        [str(bridge),ids]))
    passed=read(R/'superseded3108.json',pins,'51488609fd01fe1bd08abc10ba0c9985e5c0f76e818aadde87fb10f20fd27a67')
    parts=[str(pin(P/'jan_all'/f'part{int(i):02}.parquet',pins,a['sha256']))
           for i,a in sorted(passed['report']['inputs']['files'].items())]
    require(len(parts)==27,'January partitions')
    stubs=by_page(select(c,"""select page_id,rev,parent,ts::varchar as ts,nbytes,redirect,wiki
                       from read_parquet(?) where page_id in ?""",[parts,ids]))
    require(stubs.keys()==cands.keys(),'stub coverage')
    info=read(R/'moves27.json',pins,'be6f83dd6c7ca8d9b58feb66ac814c684a8dd047ca1c25aa7adfa1eb86ef9700')
    with gzip.open(pin(P/'moves27/log.jsonl.gz',pins,info['sha256'])) as f:
        names={p['title'] for p in cands.values()}
        names.update(('Draft:' if e['ns']==118 else '')+e['title'] for items in events.values() for e in items)
        logs=[l for l in map(json.loads,f) if START<=l['at_utc']<OPEN and
              (l['src'] in names or l['dst'] in names)]
    report=[]
    for x in rows:
        pid=x['page_id'];p=cands[pid];s=stubs[pid];ee=events[pid]
        require((earlier[pid]['rev'],earlier[pid]['source_job'])==(x['rev'],x['source_job']),'frame binding')
        validate(p,x,ee)
        relation,chain=trace(ee,x['rev'],s)
        actions=[e for e in ee if e['entity']=='page']
        corroborating=[]
        for a in actions:
            name=('Draft:' if a['ns']==118 else '')+a['title']
            matches=[l for l in logs if l['at_utc']==a['ts'] and l['kind']==a['action']=='move' and l['dst']==name]
            corroborating.append(dict(action=a,matching_logs=matches))
        report.append(dict(**x,title=p['title'],heat_evidence=p['evidence'],january_stub=s,
               stub_relation=relation,chain=chain,movements=corroborating,local_reread=old.get(pid),
               role='earlier_redirect_and_opening_redirect' if s['redirect'] else 'became_redirect',
               destination_needs_review=x['kind']=='qualified'))
    # Keep post-cutoff diagnostics separate from all classifications above.
    post=read(R/'frame_after29.json',pins,'6b383c6ef2e5163a9a0976516b90451cecdd5fdf466a3ac5014b26e68bfddc76')
    with gzip.open(pin(WORK/'post_only29.jsonl.gz',pins,post['details_sha256'])) as f:
        later=by_page([r for r in map(json.loads,f) if r['page_id'] in cands])
    require(later.keys()==cands.keys(),'diagnostic scope')
    changed=[]
    for x in report:
        diag=later[x['page_id']]
        require(diag['rev']==x['rev'] and diag['after_state']=='redirect','post comparison')
        if diag['rev']!=diag['after_rev']:changed.append(diag)
        else:require(diag['alt']==diag['page_id'] and diag['alt_redirect'] and diag['alt_ns']==0,'post ownership')
    require(len(changed)==1,'post revision changes')
    change=changed[0]
    feb=pin(P/'events/2025-02.parquet',pins,post['inputs']['partitions/events/2025-02.parquet'])
    details=select(c,"""select source_row,page_id,ts::varchar as ts,title,ns,rev,parent from read_parquet(?)
         where entity='revision' and action='create' and rev=? and page_id=? and parent=?""",
         [str(feb),change['after_rev'],change['page_id'],change['rev']])
    require(len(details)==1 and OPEN<=details[0]['ts']<'2025-02-02','post child')
    summary=dict(count=len(rows),local_payload_reread=len(old),signed_classification_only=len(rows)-len(old),
        kinds=Counter(x['kind'] for x in rows),roles=Counter(x['role'] for x in report),
        stub_relations=Counter(x['stub_relation'] for x in report),movement_pages=sum(bool(x['movements']) for x in report),
        movements=sum(len(x['movements']) for x in report),
        unique_log_matches=sum(len(a['matching_logs'])==1 for x in report for a in x['movements']),
        heat_evidence=Counter(x['heat_evidence'] for x in report),start=min(x['ts'] for x in report),end=max(x['ts'] for x in report))
    return dict(inputs=pins,legacy_decoder_sha256=ZSTD,rows=report,summary=summary,
          post_diagnostic_only=dict(same_revision_redirects=len(rows)-len(changed),changed=change,direct_child=details[0]),
          opening_exclusive_utc=OPEN,draw_allowed=False,integrated=False,membership_changed=False,
          limits=['Direct and qualified both match a redirect directive at the start of verified revision text. A colon in the link changes target interpretation, not the source role.',
                  'This checks revision declarations, not destination validity, link chains, page survival, access eligibility, or effective redirects after rendering.',
                  'January XML is a previous observation. Role comparisons do not prove the absence of intervening changes.',
                  'February data are diagnostic only and do not determine opening role.'])

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--check',action='store_true')
    args=p.parse_args()
    with duckdb.connect(config={'threads':1,'memory_limit':'400MB','temp_directory':''}) as c:
        doc=examine(c)
    raw=(json.dumps(doc,sort_keys=True,ensure_ascii=False,separators=(',',':'))+'\n').encode()
    if args.check:require(OUT.read_bytes()==raw,'proof changed')
    else:
        with OUT.open('xb') as f:f.write(raw)
    print(doc['summary'],digest(OUT))

if __name__=='__main__':main()
