"""Read-only metadata from specific public references; no SQL submission or execution."""
from collect import *
import collections
def frame():
 rows=list(csv.DictReader(open('community.csv',encoding='utf-8-sig')))
 pool=collections.defaultdict(list);selected={}
 for r in rows:
  for q in r['quarry'].split('|'):
   if q:pool[q].append(r['section'])
 def key(i):return hashlib.sha256(('linked-v1-'+i).encode()).hexdigest()
 for r in sorted(rows,key=lambda x:(x['sample']!='1',key(x['section']))):
  for q in sorted(filter(None,r['quarry'].split('|')),key=key):
   if q not in selected:selected[q]=r['section'];break
  if len(selected)==200:break
 assert len(selected)==200
 write('query_frame.csv',(dict(qid=k,section=v,other_mentions='|'.join(pool[k])) for k,v in selected.items()))
 return selected
def obtain(pairs):
 s=requests.Session();s.headers.update({'User-Agent':UA})
 for num,(name,url) in enumerate(pairs):
  p=R/name
  if p.exists():continue
  time.sleep(1)
  try:
   resp=s.get(Q+url,timeout=(6,15),allow_redirects=False)
   if resp.status_code in (403,429): print('stop',resp.status_code);break
   if resp.status_code!=200:print(name,resp.status_code);continue
   data=resp.json()
   if not data.get('query',{}).get('published'):print('unpublished',name);continue
   for k in ['latest_run','run']:
    if data.get(k):data[k].pop('extra',None)
   for k in ['author','description','title']:data['query'].pop(k,None)
   p.write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
   (R/(name+'.meta')).write_text(json.dumps(dict(path=name,url=Q+url,utc=datetime.now(timezone.utc).isoformat(),size=p.stat().st_size,sha256=hashlib.sha256(p.read_bytes()).hexdigest())),encoding='utf-8')
   if num%20==0:print(num,name,flush=True)
  except (requests.RequestException,ValueError) as e:print(name,type(e).__name__)
def sample():
 qs=frame()
 obtain([(f'qquery_{q}_meta',f'query/{q}/meta')for q in qs])
if __name__=='__main__':sample()
