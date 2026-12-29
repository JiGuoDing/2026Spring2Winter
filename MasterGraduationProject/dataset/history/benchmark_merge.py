"""Isolated, append-only timings on three signed historical checkpoints."""
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
import json
import re
import shlex
import subprocess
import time

import remote_merge as m

BATCHES=(1476,1500,1524)
clock=time.monotonic


def dump(name,value):
    with (m.R/f'benchmark_merge{name}.json').open('x',encoding='utf8') as f:
        json.dump(value,f,indent=2,ensure_ascii=False)
        f.write('\n')


def decode(mode,data):
    # The independent DuckDB reader may emit a progress bar on stdout.
    # Do not relax parsing of the production-style merge or catalog receipts.
    if mode!='readback':return json.loads(data)
    prefix,sep,tail=data.partition(b'{')
    assert sep and (not prefix.strip() or re.search(rb'\d+%',prefix))
    reply=json.loads(sep+tail)
    reply['progress_bytes']=len(prefix)
    return reply


def rpc(host,mode,spec,payload=b'',**options):
    assert spec['end'] in BATCHES and spec['benchmark'] and not spec['shadow']
    assert host=='gpu04' or (host=='gpu05' and mode=='catalog')
    core=(m.D/'remote_merge_node.py').read_bytes()
    shim=(m.D/'benchmark_merge_node.py').read_bytes()
    assert m.digest(core)==spec['node_sha256'] and m.digest(shim)==spec['shim_sha256']
    args=dict(host=host,mode=mode,spec=spec,**options)
    wire=core+shim+json.dumps(args,separators=(',',':')).encode()+b'\n'+payload
    bootstrap=("import sys,types;core=types.ModuleType('remote_merge_node');"
               f"exec(compile(sys.stdin.buffer.read({len(core)}),'remote_merge_node.py','exec'),core.__dict__);"
               f"exec(compile(sys.stdin.buffer.read({len(shim)}),'benchmark_merge_node.py','exec'));main(core)")
    cmd=f"cd {m.ROOT} && nice -n 18 /data1/jgd/software/miniconda3/bin/python -B -c "+shlex.quote(bootstrap)
    started=clock()
    out=m.remote(host,cmd,input=wire,stdout=subprocess.PIPE,timeout=720)
    reply=decode(mode,out.stdout)
    reply.update(client_s=round(clock()-started,3),stdin_bytes=len(wire))
    return reply


def prepare(end,entries):
    assert end in BATCHES and len(entries)==end-24
    started=clock()
    prev,manifest=m.signed(end-24)
    after,refproof=m.signed(end)
    reservations=m.result(f'ranges_{end-23}_{end}')
    blocks=[]
    payload=[]
    totals=Counter(prev['counts'])
    assert len(reservations)==24
    for i,expected in enumerate(reservations,end-23):
        r,h=m._verified_opening(i)
        assert all(r[k]==expected[k] for k in ('job','host','file','bytes','sha256'))
        b=(m.home/(r['job']+'.tsv.gz')).read_bytes()
        assert m.digest(b)==h
        payload.append(b)
        blocks.append([r['job'],r['lo'],r['hi'],r['counts']['opening_rows'],len(b),h])
        entries.append((r,h))
        totals.update(r['counts'])
    assert dict(totals)==after['counts']
    assert [b[:4] for b in blocks]==m.result(f'mergeaudit{end}')['report']['inputs']['pieces']
    ties,raw,nt,pt=m.prior_ties(end-24,entries)
    assert nt-pt==prev['counts']['opening_rows']-prev['opening_ids']
    spec=dict(end=end,shadow=False,benchmark=True,prior=prev['opening_sha256'],prior_manifest=manifest,
              prior_counts=[prev['opening_ids'],prev['counts']['opening_rows']],
              anchor=m.result('prefix_018')['frame_sha256'],inputs=blocks,ties=[len(ties),m.digest(ties)],
              ties_count=nt,ties_raw=raw,node_sha256=m.sha(m.D/'remote_merge_node.py'),
              shim_sha256=m.sha(m.D/'benchmark_merge_node.py'),audit_code=m.sha(m.D/'node_audit.py'),
              queue=m.sha(m.R/f'ranges_{end-23}_{end}.json'),
              reference=after['opening_sha256'],reference_manifest=refproof)
    prepared=clock()
    ledger=m.check_ledger(entries,prev,totals['opening_rows'],stage=False)
    assert ledger.parts and ledger.draft is None
    timings=dict(inputs_s=round(prepared-started,3),ledger_s=round(clock()-prepared,3),
                 ledger_parts=len(ledger.parts),ledger_total=totals['opening_rows'],ledger_parent=ledger.parent)
    return spec,b''.join([*payload,ties]),after,timings


def check_parts(parts,total):
    assert len(parts)==4 and all(len(r)==4 and r[0]>=0 and r[1:]==[0,0,0] for r in parts)
    assert sum(r[0] for r in parts)==total


def verify_ack(ack,host,label,hashes,size):
    assert ack['host']==host and ack['files']==len(hashes)
    assert ack['hashes']==hashes and ack['bytes']==size>0
    assert ack['manifest'].startswith('phase2_20261225/UPLOAD_SHA256_')
    assert ack['manifest'].endswith('_'+label+'.txt')


def run(spec,payload,ref,timings):
    n=spec['end']
    label=f'benchmark_merge{n}'
    name=f'xml{n}_months18'
    prefix=f'phase2_20261225/{label}/'
    started=m.now()
    print(started,n,'sending',len(payload),timings,flush=True)
    merge=rpc('gpu04','merge',spec,payload)
    report=merge['report']
    assert report['binding']==m.digest(json.dumps(spec,sort_keys=True,separators=(',',':')).encode())
    assert report['opening_rows']==ref['counts']['opening_rows']==timings['ledger_total']
    assert report['opening_ids']==ref['opening_ids']==spec['prior_counts'][0]+report['added']
    assert report['opening_groups']==ref['opening_groups']
    check_parts(report['checked'],report['opening_ids'])
    verify_ack(merge['ack'],'gpu04',label,{prefix+name+'.parquet':report['opening_sha256']},report['bytes'])
    dump(f'{n}_merge',dict(spec=spec,local=timings,merge=merge,started=started,finished=m.now()))
    print(m.now(),n,'merge receipt',merge['client_s'],flush=True)
    assert not merge['recovered']
    catname=f'catalog_{name}.json'
    meta=(m.R/(name+'.json')).read_bytes().replace(ref['opening_sha256'].encode(),report['opening_sha256'].encode())
    assert json.loads(meta)==dict(ref,opening_sha256=report['opening_sha256'])
    files={catname:(m.R/catname).read_bytes(),name+'.json':meta}
    packets={p:[len(b),m.digest(b)] for p,b in files.items()}
    hashes={prefix+'routing/'+p:digest for p,(_,digest) in packets.items()}
    stream=b''.join(files.values())
    catalogs={}
    for host in ('gpu04','gpu05'):
        catalogs[host]=rpc(host,'catalog',spec,stream,expected=packets)
        verify_ack(catalogs[host]['ack'],host,label+'_catalog',hashes,len(stream))
    dump(f'{n}_catalog',dict(end=n,catalogs=catalogs,finished=m.now()))
    print(m.now(),n,'catalogs',*[v['client_s'] for v in catalogs.values()],flush=True)
    reread=rpc('gpu04','readback',spec,ack=merge['ack'])
    check_parts(reread['partitions'],ref['opening_ids'])
    assert reread['partitions']==report['checked']
    dump(f'{n}_readback',dict(end=n,readback=reread,finished=m.now()))
    print(m.now(),n,'readback',reread['client_s'],flush=True)


def main():
    if any(m.R.glob('benchmark_merge*_merge.json')):
        raise FileExistsError('Use benchmark_merge_report.py to verify immutable measurements offline')
    started=clock()
    entries=[]
    info=m.result('ties1452_sources')
    assert info['through']==1452 and not info['extra']
    for i,(k,src,h,count) in enumerate(info['sources'],1):
        r=m.read(m.home/f'p{i:02}.proof')
        assert i==k and r['sha256']==src and r['counts']['opening_rows']==count
        entries.append((r,h))
    assert len(entries)==1452
    seed=round(clock()-started,3)
    print(m.now(),'seed',seed,flush=True)
    futures=[]
    with ThreadPoolExecutor(max_workers=3) as workers:
        for n in BATCHES:
            spec,data,after,local=prepare(n,entries)
            local.update(shared_seed_s=seed,seed_source=m.sha(m.R/'ties1452_sources.json'))
            futures.append(workers.submit(run,spec,data,after,local))
        for task in futures:task.result()


if __name__=='__main__':main()
