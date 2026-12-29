"""Post-hoc audit of the eight export matches. No changes to identity rules."""
import gzip
from dispute_trace import D,P,R,sha,report,read,query,duckdb,routes,json,fingerprint

WORKER="""
import sqlite3
results=[]
for job,proof,h,keys in payload:
    name=Path(proof)
    assert name.parent==Path('.') and sha(name)==h
    index=Path('shards')/job/'index.sqlite'
    assert index.resolve()==Path(base)/index
    members={k:v for v,k in (s.split('  ',1) for s in name.read_text().splitlines())}
    pin=members[str(Path(base).name+'/'+str(index))]
    assert sha(index)==pin
    conn=sqlite3.connect(index.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)
    try:
        conn.execute('pragma query_only=on')
        for pid,rev in keys:
            pairs=conn.execute('select rev,ts,parent,bytes,status,digest,kind from revision where rev=? and page=?',
                                (rev,pid)).fetchall()
            results.append([pid,rev,job,pin,pairs])
    finally:
        conn.close()
print(json.dumps(results))
"""

def run():
    prior=report('dispute_trace732')
    assert prior['script_sha256']==sha(D/'dispute_trace.py')
    cases={x[0]:x for x in prior['retrospective_only']['exceptions'] if x[2]}
    assert len(cases)==8
    c=duckdb.connect(config={'threads':2,'memory_limit':'750MB','temp_directory':''})
    src={}
    def use(file,h):
        assert sha(file)==h
        src[file.relative_to(D).as_posix()]=h
        return file.as_posix()
    def query_rows(sql):
        return c.execute(sql).fetchall()
    def roster(name,tag,ids):
        directory=P/name/read(P/name/'verified_directory.json')['directory']
        info=report(tag)
        part='pages_067.parquet'
        assert info['complete'] and len(info['parts'])==68
        f=use(directory/part,info['parts'][part])
        return query_rows(f"""select page_id,rev,nbytes,ns,is_redirect from '{f}'
            where page_id in ({','.join(str(i) for i in ids)}) order by page_id""")
    feb=roster('roster','roster_verified',cases)
    assert len(feb)==8 and all((rev,ns,redirect)==tuple(cases[pid][i] for i in (2,3,4))
                             for pid,rev,size,ns,redirect in feb)
    jan=roster('roster_jan23','jan23/roster_verified',[78919599])
    assert jan==[(78919599,1270278808,197,0,False)]
    part=report('jan_stubs_projection')['parts']['subset27.jsonl.gz']
    archive=report('snapshot_storage')['files']['27']
    assert part['source']==archive['source']
    with gzip.open(use(P/'jan_stubs/subset27.jsonl.gz',part['sha256']),'rb') as f:
        stub,=[row for row in map(json.loads,f) if row['page_id']==78919599]
    block=use(P/'jan_all/part27.parquet',archive['sha256'])
    assert query_rows(f"""select rev,parent,cast(ts as varchar),nbytes,redirect,wiki from '{block}'
            where page_id=78919599""")==[(stub['rev'],stub['parent'],stub['ts'],stub['nbytes'],False,True)]
    assert stub['rev']==1270278808 and stub['nbytes']==197 and stub['ns']==0 and not stub['redirect']
    jan_,feb_=[use(P/'events'/f'{m}.parquet',prior['local_pins'][f'private/events/{m}.parquet'])
               for m in ('2025-01','2025-02')]
    targets=sorted({x[1] for x in feb}|{v[9] for v in cases.values() if v[9]}|{stub['parent']})
    events=query_rows(f"""select page_id,rev,ts::varchar,coalesce(parent,0),nbytes,content_hash,ns,
       ts>='2025-02-01' and ts<=timestamp '2025-02-01 09:31:21' inside_export
       from read_parquet({[jan_,feb_]!r}) where entity='revision' and rev in ({','.join(map(str,targets))})
       order by rev""")
    assert len(set(r[1] for r in events))==len(events)
    mapped={r[1]:r for r in events}
    assert all(t in mapped for t in targets)
    ev=mapped[stub['rev']]
    assert ev[2:6]==(stub['ts'],stub['parent'],stub['nbytes'],stub['digest'])
    root=mapped[stub['parent']]
    assert root[0]==ev[0] and root[3]==0 and root[2]<ev[2]
    acts=query_rows(f"""select page_id,ts::varchar,ns from '{jan_}' where entity='page'
      and action='create' and page_id in (78919599,79058132) order by page_id""")
    assert len(acts)==2 and acts[0][1]==root[2]
    routing=routes(732,events)
    jobs={}
    output=[]
    for pid,rev,*rest in events:
        state,volume=routing[pid]
        if state!='ordinary':continue
        job=volume['directory'].split('/')[-1]
        proof=read(P/'expansion'/(job+'.proof'))
        assert proof['sha256']==volume['source_sha256'] and proof['file']==volume['file']
        assert volume['manifests'][-1]=='phase2_20261225/'+proof['receipt']
        jobs.setdefault((volume['host'],job,proof['receipt'],proof['proof_sha256']),[]).append((pid,rev))
    for host in ('gpu04','gpu05'):
        tasks=[[job,receipt,pin,keys] for (owner,job,receipt,pin),keys in sorted(jobs.items()) if owner==host]
        if tasks:output.extend(query(host,WORKER,tasks))
    verified={}
    for pid,rev,job,pin,hits in output:
        assert len(hits)<=1 and mapped[rev][0]==pid
        if hits:
            h=hits[0]
            assert h[0]==rev
            verified[rev]=[h[1:4]==list(mapped[rev][2:5]),h[5]==mapped[rev][5] and h[5] is not None,h[4],h[6]]
    detail=[]
    for pid,rev,size,ns,redirect in feb:
        e=mapped[rev]
        detail.append(dict(page_id=pid,export_rev=rev,export_ns=ns,export_redirect=redirect,
                     event_owner=e[0],event_utc=e[2],event_parent=e[3],event_ns=e[6],size_matches=e[4]==size,
                     after_boundary_by_export_end=e[7],first_observed_after_opening=cases[pid][9],
                     event_owner_xml=verified.get(rev)))
    result=dict(checkpoint=732,source=sha(R/'dispute_trace732.json'),coverage='only 8 February roster matches',
        after_cutoff_diagnostic_only=True,eligibility_changed=False,draw_allowed=False,sample_drawn=False,
        january_roster=jan,creation_events=acts,jan_stub_matches_event=True,jan_parent=root[:5],
        parent_xml=verified.get(root[1]),details=detail,index_proof=fingerprint(output),event_proof=fingerprint(events),
        inputs=src,script=sha(D/'dispute_trace_versions.py'))
    c.close()
    print(json.dumps(result,ensure_ascii=False))
    target=R/'dispute_trace_versions732.json'
    if target.exists():assert read(target)==json.loads(json.dumps(result))
    else:
        with target.open('x',encoding='utf-8',newline='\n') as stream:json.dump(result,stream,indent=2)

if __name__=='__main__':run()

