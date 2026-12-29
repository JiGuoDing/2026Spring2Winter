"""Fill the older end of the frozen visibility window. Never write a partial owned by fetch.py."""
from base import *
import time,requests
def run():
    conf=json.loads((R/'sampling_design.json').read_bytes())
    days=sorted((r for r in rows(T/'results/traffic_sources.csv') if r['source'].startswith('views-') and conf['traffic_start']<=r['day']<=conf['traffic_end_inclusive']),key=lambda r:r['day'])
    assert len(days)==len({x['file'] for x in days})==60
    def free(r):
        dest=source(r['file'])
        return not dest.exists() and not Path(str(dest)+'.incomplete').exists()
    for row in days:
        todo=[r for r in days if free(r)]
        if len(todo)<6:break
        if not free(row):continue
        ensure_space(170)
        name=row['file']
        assert name=='pageviews-'+row['day'].replace('-','')+'-user.bz2' and row['url'].startswith('https://dumps.wikimedia.org/other/pageview_complete/')
        dest=P/'raw'/name
        temp=P/'raw'/(name+'.early')
        total=int(row['bytes'])
        h=hashlib.sha256()
        if temp.exists():
            with temp.open('rb') as f:
                while buf:=f.read(2**20):h.update(buf)
        offset=temp.stat().st_size if temp.exists() else 0
        retries=0
        print(now(),name,offset,total,flush=True)
        while offset<total:
            if not free(row) or len([r for r in days if free(r)])<4:return
            end=min(offset+64*2**20,total)-1
            try:
                with requests.get(row['url'],headers={'User-Agent':'PublicDataThesisAudit/1.0 (academic historical data inventory)','Range':f'bytes={offset}-{end}','Accept-Encoding':'identity'},stream=True,timeout=(18,90)) as response:
                    if response.status_code==429:
                        wait=response.headers.get('Retry-After','90')
                        time.sleep(max(int(wait) if wait.isdigit() else 90,90))
                    response.raise_for_status()
                    assert response.status_code==206 and response.headers['Content-Range']==f'bytes {offset}-{end}/{total}'
                    with temp.open('ab') as f:
                        for b in response.iter_content(2**20):
                            assert offset+len(b)<=end+1
                            f.write(b);h.update(b);offset+=len(b)
                if offset!=end+1:raise requests.RequestException('short response')
                retries=0
            except requests.RequestException as ex:
                retries+=1
                print(now(),name,str(ex)[:100],flush=True)
                if retries>=7:raise
                time.sleep(min(15*retries,90))
        assert temp.stat().st_size==total and not (row.get('local_sha256') and row['local_sha256']!=h.hexdigest())
        if not free(row) or len([r for r in days if free(r)])<4:return
        temp.rename(dest)
        js(P/'raw'/(name+'.meta'),dict(file=name,url=row['url'],sha256=h.hexdigest(),utc=now()))
        print(now(),'completed',name,flush=True)
if __name__=='__main__':run()
