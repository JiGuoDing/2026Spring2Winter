"""Verify one immutable batch without creating any new dataset artifacts on either host."""
import hashlib,json,shlex,subprocess,sys,time
from datetime import datetime,timezone
from pathlib import Path
if not __debug__:raise RuntimeError('assertions required')
D=Path(__file__).resolve().parent
P=D/'private'
R=D/'results'
def read(path):return json.loads(path.read_bytes())
def result(name):return read(R/(name+'.json'))
def digest(b):return hashlib.sha256(b).hexdigest()

def inputs():
    before,after=[result(f'xml{i}_months18') for i in (1332,1356)]
    receipt=result('mergeaudit1356')['report']
    prior=result('mergeaudit1332')['report']
    anchor=result('prefix_018')
    assert not receipt['draw_allowed'] and not receipt['sample_drawn']
    frames=[before['opening_sha256'],after['opening_sha256'],anchor['frame_sha256']]
    assert frames==[receipt['inputs'][k] for k in ('old','new','frame')]
    assert prior['inputs']['new']==frames[0] and prior['total']==before['opening_ids']
    assert anchor['cutoff']=='2025-02-01T00:00:00Z'
    for i,h in zip([1332,1356],frames):
        tag=f'xml{i}_months18'
        ack=read(P/'logs'/f'gpu04_{tag}_evidence.json')
        assert {k:ack[k] for k in ('host','manifest','files','bytes')}==result(tag+'_storage')[-1]
        assert ack['hashes']=={f'phase2_20261225/population/{tag}.parquet':h}
        assert (P/'sample'/(tag+'.parquet')).stat().st_size==ack['bytes']
    batch=result('ranges_1333_1356')
    packets=[]
    records=[]
    assert len(batch)==24
    for i,r in enumerate(batch,1333):
        job=f'p{i}'
        assert r['job']==job
        proof=read(P/'expansion'/(job+'.proof'))
        done=read(P/'expansion'/(job+'.done'))
        assert all(proof[k]==r[k] for k in ('job','bytes','file','sha256','host'))
        assert done['summary']==proof['counts'] and done['ack']['host']==proof['host']
        hashes=done['ack']['hashes']
        assert digest(''.join(f'{h}  {path}\n' for path,h in sorted(hashes.items())).encode())==proof['proof_sha256']
        b=(P/'expansion'/(job+'.tsv.gz')).read_bytes()
        assert digest(b)==hashes[f'phase2_20261225/shards/{job}/opening.tsv.gz']
        packets.append(b)
        records.append([job,proof['lo'],proof['hi'],proof['counts']['opening_rows'],len(b),digest(b)])
    assert [x[:4] for x in records]==receipt['inputs']['pieces']
    rows=sum(x[3] for x in records)
    assert before['counts']['opening_rows']+rows==after['counts']['opening_rows']==receipt['opening_rows']
    ties=result('ties1332_sources')
    tie_bytes=(P/'expansion'/'ties1332.bin').read_bytes()
    assert ties['through']==1332 and not ties['extra']
    assert ties['rows']-ties['pages']==before['counts']['opening_rows']-before['opening_ids']
    meta=dict(base=frames[0],target=frames[1],anchor=frames[2],inputs=records,rows=rows,
              prior_counts=[before['opening_ids'],before['counts']['opening_rows']],
              ties=[len(tie_bytes),digest(tie_bytes)],ties_raw=ties['raw_sha256'],ties_count=ties['rows'])
    return meta,packets,tie_bytes,ack['bytes'],receipt

def main():
    meta,packets,tie_bytes,full,receipt=inputs()
    program=(D/'incremental_proof_node.py').read_bytes()
    header=json.dumps(meta,separators=(',',':')).encode()+b'\n'
    stream=b''.join([program,header,*packets,tie_bytes])
    bootstrap=f"import sys;exec(compile(sys.stdin.buffer.read({len(program)}),'incremental_proof_node.py','exec'))"
    cmd=('cd /data1/jgd/workplace/agent_trace_dataset/phase2_20261225 && '
         'nice -n 18 /data1/jgd/software/miniconda3/bin/python -B -c '+shlex.quote(bootstrap))
    started=time.monotonic()
    reply=subprocess.run(['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=15',
                          '-o','ServerAliveInterval=20','gpu04',cmd],input=stream,
                         check=True,stdout=subprocess.PIPE,timeout=360)
    audit=json.loads(reply.stdout)
    assert audit['added']==receipt['added'] and audit['groups']==receipt['outcomes']
    assert sum(row[0] for row in audit['partitions'])==receipt['total']
    assert all(not any(row[1:]) for row in audit['partitions'])
    metrics=dict(full_parquet=full,existing_tsv_gz=sum(map(len,packets)),prior_ties=len(tie_bytes),
                 executable=len(program),header=len(header),stdin=len(stream),
                 less_upload=full-len(stream),less_local_snapshot=full,
                 percent_less_upload=round(100*(full-len(stream))/full,4))
    summary=dict(finished_utc=datetime.now(timezone.utc).isoformat(),seconds=round(time.monotonic()-started,3),
                 scripts={p.name:digest(p.read_bytes()) for p in [Path(__file__),D/'incremental_proof_node.py']},
                 baseline=1332,checkpoint=1356,scope='logical comparison, no server publication',
                 bytes=metrics,inputs=meta,verification=audit,
                 full_parquet_binary_equivalence_tested=False,draw_allowed=False,sample_drawn=False)
    print(json.dumps(metrics))
    if sys.argv[1:]==['--save']:
        with (R/'incremental_proof1356.json').open('x',encoding='utf8') as out:
            json.dump(summary,out,indent=2)
    else:print(json.dumps(audit))

if __name__=='__main__':main()
