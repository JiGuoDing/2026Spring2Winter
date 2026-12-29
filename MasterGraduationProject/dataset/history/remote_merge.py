"""Incremental publishing from existing opening TSVs. Never create a full local snapshot."""
from collections import Counter
import gzip
import hashlib
import itertools
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import time
import uuid
import zlib

from body_checkpoint import _verified_opening,home
from base import D,P,R,rows,sha,now,db
from land import ROOT,remote
from remote_merge_node import digest,validate_window as previous_window

if not __debug__:
    raise RuntimeError('assertions required')


def read(p):return json.loads(p.read_bytes())
def result(key):return read(R/(key+'.json'))

def validate_window(end,shadow):
    if type(end) is int and shadow is False and end in range(2508,3109,24):return
    previous_window(end,shadow)


def node_source(end):
    """Keep the bytes signed through 2484. Only widen the new worker's window."""
    validate_window(end,end==1428)
    body=(D/'remote_merge_node.py').read_bytes()
    if end>=2508:
        gate=b'range(1932,2485,24)'
        if body.count(gate)!=1:raise ValueError('unknown remote merge window')
        body=body.replace(gate,b'range(2508,3109,24)')
    return body


def save(path,value):
    """One atomic link. Never truncate an existing path, including a concurrent commit."""
    if not path.exists():
        stage=P/'remote_merge_meta'
        stage.mkdir(exist_ok=True)
        temp=stage/uuid.uuid4().hex
        with temp.open('x',encoding='utf8',newline='\n') as f:
            json.dump(value,f,indent=2,ensure_ascii=False)
            f.write('\n')
            f.flush()
            os.fsync(f.fileno())
        try:os.link(temp,path)
        except FileExistsError:pass
    if read(path)!=value:raise ValueError('different immutable receipt: '+path.name)


def prior_ties(end,entries):
    # The independent review worker may still be behind staging. Use its last
    # closed tie list, then rebuild just the missing tail from verified TSVs.
    for n in range(end,203,-24):
        index=R/f'ties{n}_sources.json'
        data=home/f'ties{n}.bin'
        if not index.is_file() or not data.is_file():continue
        info=read(index)
        assert info['through']==n and not info['extra']
        assert info['sources']==[[i,r['sha256'],h,r['counts']['opening_rows']]
                                for i,(r,h) in enumerate(entries[:n],1)]
        b=zlib.decompress(data.read_bytes())
        assert digest(b)==info['raw_sha256']
        records=json.loads(b)
        assert len(records)==info['rows']
        break
    else:raise ValueError('no prior verified tie list')
    for i in range(n+1,end+1):
        m,h=entries[i-1]
        compressed=(home/(m['job']+'.tsv.gz')).read_bytes()
        assert digest(compressed)==h
        raw=gzip.decompress(compressed).splitlines()
        assert len(raw)==m['counts']['opening_rows']
        for _,group in itertools.groupby(raw,key=lambda line:line.partition(b'\t')[0]):
            chunk=list(group)
            if len(chunk)>1:
                records.extend([[i,*s.decode('ascii').split('\t')] for s in chunk])
    raw=json.dumps(records,separators=(',',':')).encode('ascii')
    return zlib.compress(raw,9),digest(raw),len(records),len({x[1] for x in records})


def signed(end):
    tag=f'xml{end}_months18'
    prev=result(tag)
    markers=result(tag+'_storage')
    assert prev['archive_count']==end and prev['months']==18
    assert [x['host'] for x in markers]==['gpu04','gpu05','gpu04']
    for i,suffix in enumerate(('catalog','catalog','evidence')):
        marker=markers[i]
        ack=read(P/'logs'/f"{marker['host']}_{tag}_{suffix}.json")
        assert all(ack[k]==v for k,v in marker.items())
        if suffix=='catalog':
            names=[tag+'.json','catalog_'+tag+'.json']
            assert ack['hashes']=={'phase2_20261225/routing/'+f:sha(R/f) for f in names}
        else:
            assert ack['hashes']=={'phase2_20261225/population/'+tag+'.parquet':prev['opening_sha256']}
    return prev,ack['manifest']


def check_ledger(entries,previous,expected,*,stage):
    """Validate raw revision IDs, including all hidden same-second alternatives."""
    from revision_ledger import RevisionLedger
    prior=previous['archive_count']
    bound=[dict(r,_opening_sha256=h) for r,h in entries]
    ledger=RevisionLedger(home,bound,result(f'catalog_xml{prior}_months18'),previous)
    connection=db(threads=1,limit='380MB')
    try:
        connection.execute('create temp table xml(rev bigint); create temp table old_revs(rev bigint)')
        for index,(r,h) in enumerate(entries):
            if index<prior and ledger.parts:continue
            table='xml' if index>=prior else 'old_revs'
            connection.execute(f"""insert into {table} select rev from read_csv(?,header=false,delim='\t',
                quote='',escape='',columns={{'pid':'BIGINT','rev':'BIGINT','ts':'TIMESTAMP','parent':'BIGINT',
                'nbytes':'BIGINT','quality':'VARCHAR','digest':'VARCHAR','kind':'VARCHAR'}})""",
                [(home/(r['job']+'.tsv.gz')).as_posix()])
        if ledger.parts:
            ledger.check_new(connection,expected)
        else:
            full='select rev from old_revs union all select rev from xml'
            assert connection.execute(f"select count(*),count(rev) from ({full})").fetchone()==(expected,expected)
            checked=0
            for i in range(64):
                total,unique=connection.execute(f"""select count(*),count(distinct rev) from ({full})
                    where hash(rev)%64=?""",[i]).fetchone()
                assert total==unique
                checked+=total
            assert checked==expected
        if stage:
            if not ledger.current.exists():ledger.stage(connection)
        return ledger
    finally:
        connection.close()


def prepare(end,shadow=False):
    validate_window(end,shadow)
    prior=end-24
    prev,manifest=signed(prior)
    catalog=result(f'catalog_xml{prior}_months18')
    files={r['file']:r for r in rows(R/'annual_archive_routes.csv')}
    reservations=result(f'ranges_{end-23}_{end}')
    assert len(reservations)==24
    prior_routes={x['file']:x for x in catalog['routes'] if x['storage']=='sqlite+zstd'}
    assert len(prior_routes)==prior
    entries=[]
    blocks=[]
    payload=[]
    totals=Counter()
    for i in range(1,end+1):
        r,h=_verified_opening(i)
        entries.append((r,h))
        totals.update(r['counts'])
        ref=files[r['file']]
        assert r['sha256']==ref['sha256'] and r['bytes']==int(ref['source_bytes'])
        assert (r['lo'],r['hi'])==(int(ref['start_page']),int(ref['end_page']))
        src=read(P/'logs'/(r['host']+'_source_'+r['job']+'.json'))
        route=dict(file=r['file'],lo=r['lo'],hi=r['hi'],host=r['host'],storage='sqlite+zstd',
                   directory=ROOT+'/shards/'+r['job'],source_sha256=r['sha256'],
                   manifests=[src['manifest'],'phase2_20261225/'+r['receipt']])
        if i<=prior:
            assert prior_routes.pop(r['file'])==route
            if i==prior:assert not prior_routes and dict(totals)==prev['counts']
            continue
        reserved=reservations[i-prior-1]
        assert all(r[k]==reserved[k] for k in ('job','host','file','bytes','sha256'))
        catalog['routes'].append(route)
        b=(home/(r['job']+'.tsv.gz')).read_bytes()
        assert digest(b)==h
        payload.append(b)
        blocks.append([r['job'],r['lo'],r['hi'],r['counts']['opening_rows'],len(b),h])
    catalog['routes'].sort(key=lambda x:x['lo'])
    assert len(catalog['routes'])==end+2
    assert all(a['hi']<b['lo'] for a,b in itertools.pairwise(catalog['routes']))
    ties,raw_sha,nt,pt=prior_ties(prior,entries)
    assert nt-pt==prev['counts']['opening_rows']-prev['opening_ids']
    spec=dict(end=end,shadow=shadow,prior=prev['opening_sha256'],prior_manifest=manifest,
              prior_counts=[prev['opening_ids'],prev['counts']['opening_rows']],
              anchor=result('prefix_018')['frame_sha256'],inputs=blocks,ties=[len(ties),digest(ties)],
              ties_count=nt,ties_raw=raw_sha,node_sha256=digest(node_source(end)),
              audit_code=sha(D/'node_audit.py'),queue=sha(R/f'ranges_{end-23}_{end}.json'))
    if shadow:
        expected,proof=signed(end)
        assert catalog==result(f'catalog_xml{end}_months18') and dict(totals)==expected['counts']
        spec.update(reference=expected['opening_sha256'],reference_manifest=proof)
    ledger=check_ledger(entries,prev,totals['opening_rows'],stage=not shadow)
    print(now(),'verified all revisions via ledger' if ledger.parts else 'verified all revisions',
          totals['opening_rows'],flush=True)
    return spec,b''.join([*payload,ties]),catalog,dict(totals),ledger


def run_node(spec,payload):
    code=node_source(spec['end'])
    assert digest(code)==spec['node_sha256']
    header=json.dumps(spec,separators=(',',':')).encode()+b'\n'
    stream=b''.join([code,header,payload])
    bootstrap=f"import sys;exec(compile(sys.stdin.buffer.read({len(code)}),'remote_merge_node.py','exec'))"
    cmd=f'cd {ROOT} && nice -n 18 /data1/jgd/software/miniconda3/bin/python -B -c '+shlex.quote(bootstrap)
    for attempt in range(3):
        try:
            res=remote('gpu04',cmd,input=stream,stdout=subprocess.PIPE,timeout=720)
            break
        except (subprocess.CalledProcessError,subprocess.TimeoutExpired) as ex:
            if attempt==2 or getattr(ex,'returncode',255)!=255:raise
            time.sleep(15)
    return json.loads(res.stdout),len(stream)


def validate(spec,reply,counts):
    info=reply['report']
    ack=reply['ack']
    end=spec['end']
    assert info['binding']==digest(json.dumps(spec,sort_keys=True,separators=(',',':')).encode())
    assert info['opening_rows']==counts['opening_rows']
    assert info['opening_ids']==spec['prior_counts'][0]+info['added']==sum(info['opening_groups'].values())
    for key in (['checked','independent'] if spec['shadow'] else ['checked']):
        assert len(info[key])==4 and all(len(r)==4 and r[1:]==[0,0,0] for r in info[key])
        assert sum(r[0] for r in info[key])==info['opening_ids']
    folder='remote_merge_shadow1428' if spec['shadow'] else 'population'
    assert ack['host']=='gpu04' and ack['files']==1 and ack['bytes']==info['bytes']>0
    assert ack['hashes']=={f"phase2_20261225/{folder}/xml{end}_months18.parquet":info['opening_sha256']}
    label=folder if spec['shadow'] else f'xml{end}_months18_evidence'
    assert Path(ack['manifest']).parent==Path('phase2_20261225') and ack['manifest'].endswith('_'+label+'.txt')
    report=dict(archive_count=end,legacy_not_in_counts=2,routed=end+2,counts=counts,
                opening_ids=info['opening_ids'],opening_groups=info['opening_groups'],
                opening_sha256=info['opening_sha256'],months=18,full_event_check=False,sample_drawn=False)
    if spec['shadow']:
        ref=result(f'xml{end}_months18')
        assert all(report[k]==v for k,v in ref.items() if k!='opening_sha256')
    return report


def execute(end,shadow):
    started=time.monotonic()
    spec,payload,cat,counts,ledger=prepare(end,shadow)
    prepared=time.monotonic()
    reply,sent=run_node(spec,payload)
    report=validate(spec,reply,counts)
    if not shadow:ledger.commit(cat,report)
    elapsed=round(time.monotonic()-started,3)
    proof=R/('remote_merge_shadow1428.json' if shadow else f'remote_merge{end}.json')
    state=dict(n=end,**reply['report'],ack=reply['ack'],inputs=spec,stdin_bytes=sent,draw_allowed=False,sample_drawn=False)
    if proof.exists():
        old=read(proof)
        assert all(old[k]==v for k,v in state.items())
    else:
        save(proof,dict(**state,server_seconds=reply['server_seconds'],client_seconds=elapsed,
                        local_prepare_seconds=round(prepared-started,3),finished=now()))
    print(now(),'remote merge',end,'shadow',shadow,'recovered',reply['recovered'],'elapsed',elapsed,flush=True)
    return cat,report,reply['ack']


def publish_batch(start,end):
    """Publish evidence first. The last of three storage receipts is the dispatch barrier."""
    validate_window(end,False)
    assert start==end-23
    from resume_rosters import transfer
    tag=f'xml{end}_months18'
    cat,meta,ack=execute(end,False)
    print(now(),'assembled new IDs',meta['opening_ids']-result(f'xml{end-24}_months18')['opening_ids'],flush=True)
    save(P/'logs'/('gpu04_'+tag+'_evidence.json'),ack)
    save(R/('catalog_'+tag+'.json'),cat)
    save(R/(tag+'.json'),meta)
    files={'routing/'+s:R/s for s in ('catalog_'+tag+'.json',tag+'.json')}
    summaries=[]
    for host in ['gpu04','gpu05']:
        summaries.append(transfer(host,tag+'_catalog',files))
        local=read(P/'logs'/f'{host}_{tag}_catalog.json')
        assert local['hashes']=={'phase2_20261225/'+k:sha(v) for k,v in files.items()}
    summaries.append({k:v for k,v in ack.items() if k!='hashes'})
    save(R/(tag+'_storage.json'),summaries)


if __name__=='__main__':
    if sys.argv[1:]!=['--shadow1428']:raise SystemExit('use --shadow1428')
    execute(1428,True)
