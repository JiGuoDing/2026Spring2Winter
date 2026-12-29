"""Reconnect a roster transfer. Keep earlier temp files untouched and publish only SHA-256-verified files."""
from store_coverage import rosters,group,read
from land import *
from placement import host_for
import time
REMOTE=r'''
from node_audit import *
import signal
preflight()
label=sys.argv[1]
files=json.loads(sys.argv[2])
daily=re.fullmatch('daily_(202412[0-9]{2}|202501[0-9]{2}|202502(?:0[1-9]|1[0-9]|2[0-8])|2025030[1-7])',label)
history=re.fullmatch(r'history289_(latest|events)_([0-9]{3})',label)
stub=re.fullmatch('jan_stubs_(raw[0-9]{2}|preview16|projection|main[0-9]{2}|collisions)',label)
priority=label=='opening_priority230'
body=re.fullmatch(r'source_p([1-9][0-9]{2,3})',label)
catalog=re.fullmatch(r'(xml[1-9][0-9]{2,3}_months18)_(catalog|evidence)',label)
if catalog:assert int(catalog[1][3:-9]) in range(156,3109,24)
if body:assert 157<=int(body[1])<=3108 and len(files)==2
assert daily or stub or body or catalog or priority or history or re.fullmatch('(feb01|jan23|dec01)_table_0[0-9]',label)
paths=[]
for key,(size,h) in files.items():
    if history:
        assert socket.gethostname().split('.')[0]=='gpu04'
        assert re.fullmatch(r'history289/'+history[1]+r'/20[012][0-9]-(0[1-9]|1[0-2])\.(parquet|json)',key)
    elif priority:assert key=='priority/p230.tsv.gz'
    elif body:
        assert key=='inputs/p'+body[1]+'.json' or re.fullmatch(r'inputs/enwiki-2026-12-01-p[0-9]+p[0-9]+\.xml\.7z',key)
    elif catalog:
        tag=catalog[1]
        if catalog[2]=='evidence':assert key=='population/'+tag+'.parquet'
        else:assert key in ['routing/'+tag+'.json','routing/catalog_'+tag+'.json']
    elif stub:
        part=stub.group(1)
        if part.startswith('raw'):
            number=int(part[-2:])
            assert 1<=number<=27 and key=='stub_raw/enwiki-20250123-stub-articles%d.xml.gz'%number
        elif part.startswith('main'):
            num=int(part[-2:])
            assert 1<=num<=27 and key in ('stubmain/part%02d.parquet'%num,'stubmain/part%02d.json'%num)
        elif part=='collisions':
            assert key in ('stubmain/holders.parquet','stubmain/holders.json')
        else:
            folder='stub16' if part=='preview16' else 'stub23'
            assert re.fullmatch(folder+r'/(subset[0-9]{2}\.jsonl\.gz|files\.json|info\.json|ids\.txt)',key)
    elif daily:
        assert key in ['partitions/'+folder+'/'+daily.group(1)+end for folder in ('views','joint','view_keys') for end in ('.json','.parquet')]
    else:assert key.startswith('rosters/'+label.split('_')[0]+'/')
    assert '..' not in Path(key).parts
    p=ROOT/key
    assert p.resolve()==p and ROOT in p.parents
    p.parent.mkdir(exist_ok=True,parents=True)
    paths.append(p)
    if not p.exists():
        pending=p.with_name(p.name+('.resume_v2' if stub or body or catalog else '.resume_20261225'))
        assert pending.resolve()==pending
        if not pending.exists():
            with pending.open('xb') as dst:
                if p.name=='enwiki-20250201-page.sql.gz':
                    previous=p.with_name(p.name+'.upload.1363756')
                    if previous.exists():
                        assert previous.resolve()==previous and 0<previous.stat().st_size<size
                        with previous.open('rb') as src:shutil.copyfileobj(src,dst,2**20)
        with pending.open('ab') as dst:
            fcntl.flock(dst,fcntl.LOCK_EX|fcntl.LOCK_NB)
            off=pending.stat().st_size
            assert off<=size
            print(json.dumps([key,off]),flush=True)
            remaining=size-off
            while remaining:
                if stub or body or catalog or history:signal.alarm(150)
                buf=sys.stdin.buffer.read(min(remaining,2**20))
                if stub or body or catalog or history:signal.alarm(0)
                if not buf:raise EOFError(key)
                dst.write(buf)
                remaining-=len(buf)
            dst.flush()
            os.fsync(dst.fileno())
            assert pending.stat().st_size==size and digest(pending)==h
            os.link(pending,p)
    else:
        assert p.stat().st_size==size and digest(p)==h
        print(json.dumps([key,size]),flush=True)
old=list(ROOT.glob('UPLOAD_SHA256_*_'+label+'.txt'))
if old:
    assert len(old)==1
    hashes={str(p.relative_to(BASE)):digest(p) for p in paths}
    assert old[0].read_text().splitlines()==[hashes[k]+'  '+k for k in sorted(hashes)]
    ack=dict(host=socket.gethostname(),files=len(paths),bytes=sum(p.stat().st_size for p in paths),
        manifest=str(old[0].relative_to(BASE)),hashes=hashes)
else:
    origin='一月公开修订元数据与定向核验索引' if stub else ('期初前日访问量与关联分区' if daily else '历史页面表分组传输，保持原有临时文件不变')
    if body or catalog or priority:origin='固定顺序的历史正文分卷及路由目录'
    if daily:origin='统一时间轴日访问量与关联分区，按模拟发布时间读取'
    if history:origin='2001年1月至2025年1月历史事件和逐页末次观察分区'
    ack=record(label,paths,origin,'按原件和已验证的分区摘要续传')
print(json.dumps(ack),flush=True)
'''
def transfer(host,label,files):
    stub=label.startswith(('jan_stubs_','source_p','xml','opening_priority','history289_'))
    if label.startswith('source_p'):assert host==host_for(int(label[8:]))
    elif label.startswith('xml'):assert host in ('gpu04','gpu05') and (host=='gpu04' or label.endswith('_catalog'))
    else:assert host==('gpu05' if label.startswith('jan_stubs_raw') else 'gpu04')
    marker=P/'logs'/(host+'_'+label+'.json')
    if marker.exists():return group(host,label,files)
    r=R/'jan23' if label.startswith('jan23') else R/'dec01' if label.startswith('dec01') else R
    parts={} if stub or label.startswith('daily_') else read(r/'roster_verified.json')['parts']
    source={} if stub or label.startswith('daily_') else read(r/'roster_source.json')
    info={}
    for k,p in files.items():
        h=parts.get(p.name)
        if not h:h=source['sha256'] if p.name.endswith('.sql.gz') else sha(p)
        info[k]=[p.stat().st_size,h]
    cmd=f'cd {ROOT}/control && nice -n 15 python3 -B -c '+shlex.quote(REMOTE)+' '+label+' '+shlex.quote(json.dumps(info))
    args=['ssh','-T','-o','ConnectTimeout=25','-o','ServerAliveInterval=15','-o','ServerAliveCountMax=6','-o','BatchMode=yes',host,cmd]
    for i in range(10):
        try:
            with subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE) as proc:
                for k,p in files.items():
                    key,off=json.loads(proc.stdout.readline())
                    assert key==k and 0<=off<=info[k][0]
                    print(now(),label,key,off,info[k][0],flush=True)
                    with p.open('rb') as src:
                        src.seek(off)
                        shutil.copyfileobj(src,proc.stdin,2**20)
                    proc.stdin.flush()
                ack=json.loads(proc.stdout.readline())
                proc.stdin.close()
                if proc.wait():raise OSError('connection failed')
            assert ack['hashes']=={'phase2_20261225/'+k:x[1] for k,x in info.items()}
            js(marker,ack)
            return group(host,label,files)
        except (OSError,json.JSONDecodeError) as ex:
            print(now(),label,'connection closed',str(ex)[:110],flush=True)
            if i==9:raise
            time.sleep(30+10*i)
if __name__=='__main__':rosters(transfer)
