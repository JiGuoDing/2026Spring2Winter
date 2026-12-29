"""Build independent partitions. One uploader per host, up to two low-priority CPU workers."""
from land import *
from expand_sources import batch
import py7zr,time,re,threading
from concurrent.futures import ThreadPoolExecutor,as_completed
home=P/'expansion'
home.mkdir(exist_ok=True)
def metadata(i,r,host):
    path=source(r['file'])
    job='p'+str(i+1).zfill(2)
    with py7zr.SevenZipFile(path) as z:
        a=z.header.main_streams; files=z.list()
        assert len(files)==len(a.packinfo.packsizes)==len(a.unpackinfo.folders)==1 and a.packinfo.packpos==0
        coder,=a.unpackinfo.folders[0].coders
        assert coder['method']==b'!' and files[0].uncompressed<50*10**9
        prop=coder['properties'][0]
        assert prop<30
        lo,hi=map(int,re.search(r'p(\d+)p(\d+)\.xml',path.name).groups())
        return dict(host=host,job=job,file=path.name,lo=lo,hi=hi,sha256=r['official_sha256'],bytes=path.stat().st_size,
                   dict_size=(2+(prop&1))<<(prop//2+11),packed=a.packinfo.packsizes[0],raw=files[0].uncompressed)
def process(host,m):
    job=m['job'];dest=home/(job+'.done')
    if dest.exists():return
    print(now(),'decode',host,job,flush=True)
    cmd=f'cd {ROOT}/control && nice -n 15 python3 -B pack_history.py {job}'
    reply=remote(host,cmd,stdout=subprocess.PIPE)
    data=json.loads(reply.stdout)
    js(dest,data)
    print(now(),'complete',host,job,data['summary'],flush=True)
def ingest_host(host,seq):
    control=host+'_wm_decoder'
    if not (P/'logs'/(control+'.json')).exists():send(host,'wm_decoder',{'control/pack_history.py':D/'pack_history.py'})
    with ThreadPoolExecutor(max_workers=2) as pool:
        tasks=[]
        for i,r in enumerate(seq):
            if (i%2==0)!=(host=='gpu04'):continue
            path=source(r['file'])
            while not path.is_file():
                if (P/'logs/expand_sources.err').stat().st_size:raise ValueError('acquisition failed')
                time.sleep(15)
            assert valid(path,r)
            m=metadata(i,r,host);job=m['job']
            label='source_'+job
            tmp=home/(job+'.json')
            if not tmp.exists():js(tmp,m)
            if not (P/'logs'/(host+'_'+label+'.json')).exists():
                send(host,label,{'inputs/'+path.name:path,'inputs/'+tmp.name:tmp})
            tasks.append(pool.submit(process,host,m))
        for t in as_completed(tasks):t.result()
def run():
    with ThreadPoolExecutor(max_workers=2) as pool:
        tasks=[pool.submit(ingest_host,h,batch()) for h in ('gpu04','gpu05')]
        for t in as_completed(tasks):t.result()
if __name__=='__main__':run()
