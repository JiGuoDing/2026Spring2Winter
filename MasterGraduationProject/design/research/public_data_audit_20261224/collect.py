"""Read-only, cached feasibility sample. Run in this directory. Never run downloaded code."""
from pathlib import Path
import hashlib,requests,re,sys,json,time,csv
from datetime import datetime,timezone
from bs4 import BeautifulSoup
R=Path('raw');R.mkdir(exist_ok=True)
UA='PublicDataThesisAudit/1.0 (academic source feasibility check; interactive research via OpenAI Codex)'
H='https://dumps.wikimedia.org/other/mediawiki_history/2026-11/enwiki/'
T='https://dumps.wikimedia.org/other/mediawiki_content_history/enwiki/2026-12-01/xml/7z/'
E='https://en.wikipedia.org/wiki/Wikipedia:Request_a_query'
Q='https://quarry.wmcloud.org/'
F='https://huggingface.co/datasets/Linq-AI-Research/FinDER/resolve/'
S='c4c1b6454aef7f0bb1c37235c7f52ce644642da0'
def write(f,rows):
 rows=list(rows)
 if not rows:raise ValueError(f)
 with open(f,'w',encoding='utf-8-sig',newline='') as o:
  w=csv.DictWriter(o,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def get(name,url,limit=200_000_000):
 p=R/name
 if p.exists():return p
 for n in range(2):
  try:
   sec=requests.utils.urlparse(url).hostname in ('www.sec.gov','data.sec.gov')
   with requests.get(url,headers={'User-Agent':UA},stream=True,timeout=(12,45),allow_redirects=not sec) as a:
    a.raise_for_status()
    if a.is_redirect:raise ValueError('unexpected redirect')
    h=hashlib.sha256()
    with (R/(name+'.tmp')).open('wb') as o:
     for part in a.iter_content(2**18):
      o.write(part);h.update(part)
      if o.tell()>limit:raise ValueError('too big')
    (R/(name+'.tmp')).rename(p)
    (R/(name+'.meta')).write_text(json.dumps(dict(path=name,url=url,utc=datetime.now(timezone.utc).isoformat(),size=p.stat().st_size,sha256=h.hexdigest()),ensure_ascii=False),encoding='utf-8')
    print(name,p.stat().st_size,flush=True)
    return p
  except Exception as e:
   print(name,type(e).__name__,str(e).split(' for url')[0][:50],flush=True)
   if isinstance(e,requests.HTTPError) and e.response.status_code<500:break
   time.sleep(2)
 return None
def soup(p):
 return BeautifulSoup(p.read_bytes(),'lxml',from_encoding='utf-8')
def wiki():
 for name,u in [('events.html',H),('text.html',T),('SHA256SUMS',T+'SHA256SUMS'),('community.html',E),('archive1.html',E+'/Archive_1')]:
  get(name,u)
 for m in ('2001-01','2001-02'):
  name='2026-11.enwiki.'+m+'.tsv.bz2';get(name,H+name)
 s=soup(R/'community.html')
 print(sorted(set(a['href'] for a in s.select('a[href]') if 'Archive_' in a['href'] and 'Request_a_query' in a['href']))[:30])
def finance():
 for part in ('data/train-00000-of-00001.parquet','10-k.zip'):
  for ref in (S,'main'):
   p=get(part.split('/')[-1],F+ref+'/'+part)
   if p:break
if __name__=='__main__':
 {'wiki':wiki,'finance':finance}[sys.argv[1]]()

