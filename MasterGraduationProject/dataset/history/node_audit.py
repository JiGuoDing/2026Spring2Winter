"""On the two archive hosts, create isolated, append-only releases. Python 3.8."""
import os,sys,shutil,json,tarfile,hashlib,fcntl,datetime,socket,subprocess,re
from pathlib import Path
BASE=Path('/data1/jgd/workplace/agent_trace_dataset')
ROOT=BASE/'phase2_20261225'
OLD=BASE.parent/'wm_history_20261225'
def preflight():
    os.umask(0o022)
    assert socket.gethostname().split('.')[0] in ('gpu04','gpu05')
    assert BASE.parent.resolve()==BASE.parent and BASE.resolve()==BASE and ROOT.resolve()==ROOT
    assert shutil.disk_usage(str(BASE.parent)).free>10**12
    BASE.mkdir(exist_ok=True)
    ROOT.mkdir(exist_ok=True)
def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda:f.read(2**20),b''):h.update(b)
    return h.hexdigest()
def record(label,files,origin,why):
    assert re.fullmatch('[a-zA-Z0-9_.-]+',label)
    paths=sorted(files)
    assert paths and all(p.is_file() and p.resolve()==p and ROOT in p.parents for p in paths)
    stamp=datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))
    key='UPLOAD_SHA256_'+stamp.strftime('%Y%m%d')+'_'+label+'.txt'
    check=ROOT/key
    hashes={str(p.relative_to(BASE)):digest(p) for p in paths}
    with check.open('x') as w:
        for name,h in hashes.items():w.write(h+'  '+name+'\n')
    subprocess.run(['sha256sum','--quiet','-c',str(check)],cwd=str(BASE),check=True)
    n=sum(p.stat().st_size for p in paths)
    tag=stamp.strftime('%Y-%m-%d %H:%M')+' Asia/Shanghai'
    suffix=str(check.relative_to(BASE))
    msg=('\n### '+tag+' · '+label+'\n\n- 操作者为 Codex，毕业设计历史库建设 20261225。\n- 来源为 '+origin+
         '。\n- 操作为新增并校验数据分区。\n- 涉及目录为 phase2_20261225，逐文件路径见 '+suffix+
         '。\n- '+why+'。未修改旧版数据。\n- 已通过 sha256sum -c，共 '+str(len(paths))+' 件、'+str(n)+
         ' 字节。\n- 回查清单为 '+suffix+'。\n')
    with (BASE/'AUDIT_LOG.md').open('a',encoding='utf8') as log:
        fcntl.flock(log,fcntl.LOCK_EX)
        log.write(msg);log.flush()
        with (BASE/'INDEX.md').open('a',encoding='utf8') as idx:
            idx.write('\n- '+tag+' 新增 '+label+'，'+str(len(paths))+' 件，'+str(n)+' 字节。建设中，独立于冻结版本，原始数据未纳入 Git。详见 ['+key+']('+suffix+')。\n')
    return dict(host=socket.gethostname(),files=len(paths),bytes=n,manifest=suffix,hashes=hashes)
def receive():
    preflight()
    files=[]
    with tarfile.open(fileobj=sys.stdin.buffer,mode='r|') as tar:
        for entry in tar:
            assert entry.isfile() and re.fullmatch(r'[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)*',entry.name)
            dest=ROOT/entry.name
            assert dest.resolve()==dest and ROOT in dest.resolve().parents and '..' not in dest.parts
            dest.parent.mkdir(parents=True,exist_ok=True)
            tmp=dest.with_name(dest.name+'.upload.'+str(os.getpid()))
            with tmp.open('xb') as out:shutil.copyfileobj(tar.extractfile(entry),out,2**20)
            assert tmp.stat().st_size==entry.size and not dest.exists()
            tmp.rename(dest);files.append(dest)
    print(json.dumps(record(sys.argv[1],files,'本机 MasterGraduationProject/dataset/history 和已核对的公开数据原件','保存统一数据集的建设版本和复建依据')))
def legacy():
    preflight()
    assert socket.gethostname()=='gpu05'
    files=[]
    for item in json.loads((ROOT/'control/gpu05_sources.json').read_bytes())['files']:
        p=OLD/item['name']
        dst=ROOT/'legacy'/item['name']
        dst.parent.mkdir(exist_ok=True)
        assert p.stat().st_size==item['bytes'] and not dst.exists()
        tmp=dst.with_suffix('.copying')
        with p.open('rb') as src,tmp.open('xb') as f:shutil.copyfileobj(src,f,4<<20)
        assert digest(tmp)==item['sha256']
        tmp.rename(dst);files.append(dst)
        for ext in ('.json',''):
            p=OLD/(item['name'][:-7]+ext)
            dst=ROOT/'legacy'/p.name
            with p.open('rb') as src,dst.open('xb') as f:shutil.copyfileobj(src,f,4<<20)
            assert digest(dst)==digest(p)
            files.append(dst)
    print(json.dumps(record('wm_bootstrap',files,str(OLD),'将已有两包历史正文及原件纳入相同的双机版本目录')))
