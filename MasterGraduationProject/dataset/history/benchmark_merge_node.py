"""Isolated benchmark entry. Only the three fixed historical batches are writable."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import socket
import sys
import time
import zlib

ROOT=Path('/data1/jgd/workplace/agent_trace_dataset/phase2_20261225')
sys.path[:0]=['runtime/python313','control']
from node_audit import preflight,record,digest


def receive(spec,stream,core):
    bins=[]
    spans=[]
    assert len(spec['inputs'])==24
    for i,(job,lo,hi,count,size,h) in enumerate(spec['inputs'],spec['end']-23):
        assert job==f'p{i}' and type(lo)==type(hi)==int and 0<lo<=hi and count>0
        bins.append(core.read_packet(stream,size,h))
        spans.append((lo,hi))
    spans.sort()
    assert all(a[1]<b[0] for a,b in zip(spans,spans[1:]))
    raw=zlib.decompress(core.read_packet(stream,*spec['ties']))
    tied=json.loads(raw)
    assert core.digest(raw)==spec['ties_raw'] and len(tied)==spec['ties_count']
    assert not stream.read(1)
    return bins,tied


def publish(label,paths):
    proofs=list(ROOT.glob('UPLOAD_SHA256_*_'+label+'.txt'))
    if not proofs:
        return record(label,paths,'历史快照远端合并计时复核','仅在基准测试目录写入，不替换正式数据')
    proof,=proofs
    checks={str(p.relative_to(ROOT.parent)):digest(p) for p in sorted(paths)}
    assert proof.read_text().splitlines()==[h+'  '+p for p,h in checks.items()]
    return dict(host=socket.gethostname(),files=len(paths),bytes=sum(p.stat().st_size for p in paths),
                manifest=str(proof.relative_to(ROOT.parent)),hashes=checks)


def main(core):
    start=time.monotonic()
    assert __debug__ and os.nice(0)>=15 and Path.cwd()==ROOT
    preflight()
    data=sys.stdin.buffer
    args=json.loads(data.readline())
    mode=args['mode']
    spec=args['spec']
    n=spec['end']
    assert type(n)==int and n in (1476,1500,1524) and spec['benchmark'] and not spec['shadow']
    assert socket.gethostname().split('.')[0]==args['host']
    assert args['host']=='gpu04' or mode=='catalog' and args['host']=='gpu05'
    core.bound_file(ROOT/'control'/'node_audit.py',spec['audit_code'])
    label='benchmark_merge'+str(n)
    work=ROOT/label
    assert work.resolve()==work
    work.mkdir(exist_ok=True)
    dest=work/f'xml{n}_months18.parquet'
    receipt=work/'verified.json'
    lock=work/'benchmark.lock'
    assert all(p.resolve()==p for p in (lock,dest,receipt))
    binding=core.digest(json.dumps(spec,sort_keys=True,separators=(',',':')).encode())
    with lock.open('ab') as writer:
        fcntl.flock(writer,fcntl.LOCK_EX)
        if mode=='merge':
            bins,tied=receive(spec,data,core)
            replay=receipt.exists()
            if replay:
                result=json.loads(receipt.read_bytes())
                assert result['binding']==binding
            else:
                if dest.exists():raise FileExistsError(dest.name)
                # Use exactly the production computation, writer and self-check.
                # Only the output folder differs. Reference comparison runs later.
                result=core.rebuild(spec,bins,tied,work,binding,start)
            assert core.uuid.UUID(result['relative']).hex==result['relative']
            core.install(work/result['relative']/'snapshot.parquet',dest,result['opening_sha256'])
            ack=publish(label,[dest])
            assert list(ack['hashes'].values())==[result['opening_sha256']]
            answer=dict(report=result,ack=ack,recovered=replay)
        elif mode=='catalog':
            folder=work/'routing'
            assert folder.resolve()==folder
            folder.mkdir(exist_ok=True)
            paths=[]
            for prefix in ('catalog_',''):
                name=f'{prefix}xml{n}_months18.json'
                blob=core.read_packet(data,*args['expected'][name])
                p=folder/name
                assert p.resolve()==p
                if not p.exists():
                    with p.open('xb') as f:
                        f.write(blob)
                        f.flush()
                        os.fsync(f.fileno())
                core.bound_file(p,args['expected'][name][1])
                paths.append(p)
            assert not data.read(1)
            answer=dict(ack=publish(label+'_catalog',paths))
        elif mode=='readback':
            import duckdb
            assert not data.read(1)
            result=json.loads(receipt.read_bytes())
            assert result['binding']==binding
            core.recheck(dest,args['ack']['manifest'],result['opening_sha256'])
            verified=time.monotonic()
            ref=ROOT/'population'/dest.name
            core.recheck(ref,spec['reference_manifest'],spec['reference'])
            with duckdb.connect(config={'threads':2,'memory_limit':'10GB','temp_directory':''}) as db:
                db.execute(f"create view candidate as from '{dest}';create view original as from '{ref}'")
                checked=core.compare(db,'original',result['opening_ids'])
            answer=dict(partitions=checked,reread_seconds=round(verified-start,3))
        else:raise ValueError('unsupported benchmark')
        answer['seconds']=round(time.monotonic()-start,3)
        print(json.dumps(answer))
