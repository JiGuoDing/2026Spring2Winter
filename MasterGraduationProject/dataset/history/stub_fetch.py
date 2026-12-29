"""Acquire the 27 archived article metadata pieces. Read XML as data, never execute it."""
from base import *
import requests,time
url='https://wikimedia.bytemark.co.uk/wikimedia.org/dumps/enwiki/20250123/'
folder=P/'jan_stubs'
index=R/'jan_stubs.json'
def fetch():
    folder.mkdir(exist_ok=True)
    ensure_space(180)
    s=requests.Session()
    s.headers.update({'User-Agent':'PublicDataThesisAudit/1.0 (academic historical data inventory)','Accept-Encoding':'identity'})
    if not index.exists():
        r=s.get(url+'dumpstatus.json',timeout=40);r.raise_for_status()
        job=r.json()['jobs']['xmlstubsdump']
        m=s.get(url+'enwiki-20250123-sha1sums.txt',timeout=40);m.raise_for_status()
        assert '79c0a706a347be49cc26f2d8b0b58514878f91d6  enwiki-20250123-stub-articles.xml.gz' in m.text.splitlines()
        parts={}
        for i in range(1,28):
            name=f'enwiki-20250123-stub-articles{i}.xml.gz'
            a=job['files'][name]
            assert a['sha1']+'  '+name in m.text.splitlines() and a['size']>0
            parts[name]=dict(sha1=a['sha1'],size=a['size'])
        js(index,dict(url=url,updated=job['updated'],files=parts,utc=now()))
    checks={}
    for k,rec in json.loads(index.read_bytes())['files'].items():
        assert Path(k).name==k
        final=folder/k;tmp=folder/(k+'.part');total=rec['size']
        if not final.exists():
            while not tmp.exists() or tmp.stat().st_size<total:
                for attempt in range(10):
                    pos=tmp.stat().st_size if tmp.exists() else 0
                    end=min(total,pos+32*2**20)-1
                    try:
                        with s.get(url+k,headers={'Range':f'bytes={pos}-{end}'},stream=True,timeout=(20,80)) as z:
                            if z.status_code==429:
                                wait=z.headers.get('Retry-After','90')
                                time.sleep(max(90,int(wait) if wait.isdigit() else 90))
                            z.raise_for_status()
                            assert z.status_code==206 and z.headers.get('Content-Range')==f'bytes {pos}-{end}/{total}'
                            with tmp.open('ab') as dest:
                                for b in z.iter_content(512*1024):
                                    assert pos+len(b)<=end+1
                                    dest.write(b);pos+=len(b)
                            assert pos==end+1
                            break
                    except requests.RequestException as err:
                        if attempt==9:raise
                        print(now(),k,type(err).__name__,flush=True)
                        time.sleep(min(180,(attempt+1)*10))
            with tmp.open('rb') as f:assert tmp.stat().st_size==total and hashlib.file_digest(f,'sha1').hexdigest()==rec['sha1']
            tmp.rename(final)
        with final.open('rb') as f:assert final.stat().st_size==total and hashlib.file_digest(f,'sha1').hexdigest()==rec['sha1']
        checks[k]=sha(final)
        js(R/'jan_stubs_ready.json',dict(utc=now(),pins=sha(index),verified=len(checks),hashes=checks))
        print(now(),k,total,flush=True)
if __name__=='__main__':fetch()
