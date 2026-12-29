"""Repair interruption by transferring missing files only. Never touch partial uploads or existing files."""
from stage_partitions import *
def complete(key):
    assert len(key)==8 and key.isdecimal()
    label='daily_'+key
    assert label in json.loads((R/'partition_transfer.json').read_bytes())['problems']
    files=verify_group(label,json.loads((R/'partition_transfer_plan.json').read_bytes())[label])
    marker=P/'logs'/('gpu04_'+label+'.json')
    assert not marker.exists()
    exp={k:sha(v) for k,v in files.items()}
    code=f"""from node_audit import *
expected={exp!r}
missing=[]
paths=[]
for name,h in expected.items():
    p=ROOT/name
    assert p.resolve()==p and ROOT in p.parents
    if p.exists():
        assert p.is_file() and digest(p)==h
        paths.append(p)
    else:missing.append(name)
"""
    def probe(end):
        return json.loads(remote('gpu04',f'cd {ROOT}/control && nice -n 15 python3 -B -',
            input=(code+end).encode(),stdout=subprocess.PIPE,timeout=180).stdout)
    missing=probe("print(json.dumps(missing))")
    assert len(missing)<len(files)
    print(now(),'missing',missing,flush=True)
    if missing:send('gpu04','repair_'+key+'_'+str(len(missing)),{k:files[k] for k in missing})
    ack=probe(f"""assert not missing
assert not list(ROOT.glob('UPLOAD_SHA256_*_{label}.txt'))
print(json.dumps(record('{label}',paths,'本机已关闭的日分区，断连后仅补缺件','重新验收访问量、关联及键核验文件')))
""")
    assert ack['hashes']=={'phase2_20261225/'+k:v for k,v in exp.items()}
    js(marker,ack)
    print(now(),'group verified',ack['bytes'],flush=True)
if __name__=='__main__':complete(sys.argv[1])
