"""Two independent implementations of the derived revision listing on bounded slices."""
from collect import *
from collections import Counter
import bz2,sqlite3
def read(f):return list(csv.DictReader(open(f+'.csv',encoding='utf-8-sig')))
def run():
 out=[];checks=[]
 for month,lo,hi in [('2001-01',10,354),('2001-02',10,354),('2024-02',75901582,75994485),('2026-11',84529819,84900564)]:
  n=R/f'2026-11.enwiki.{month}.tsv.bz2'
  if n.exists():buf=bz2.decompress(n.read_bytes());file='body_join'
  else:
   buf=bz2.BZ2Decompressor().decompress(Path(str(n)+'.part').read_bytes());file='recent_join'
  lines=buf.split(b'\n')[:-1];data=[x.decode().split('\t') for x in lines]
  assert all(len(x)==78 and x[0]=='enwiki' for x in data)
  rows=[a for a in data if a[2]=='revision']
  joined={x['revision']:x for x in read(file) if x['month']==month}
  if not joined:continue
  sample={x[60]:x for x in rows if x[28].isdigit() and lo<=int(x[28])<=hi}
  assert set(joined)<=set(sample)
  miss=[v for k,v in sample.items() if k not in joined]
  t=list(joined.values())
  out.append(dict(month=month,range_from=lo,range_to=hi,eligible=len(sample),joined=len(t),same_page_time=sum(x['page_ok']==x['time_ok']=='True' for x in t),nonempty=sum(x['body']=='True' for x in t),empty_known=sum(x['body']=='False' and x['declared']==x['source']=='0' for x in t),missing_content=sum(x['body']=='False' and x['declared']!='0' for x in t),same_digest=sum(x['sha1_equal']=='True' for x in t),declared_size_ok=sum(x['declared']==x['source'] and x['source']!='' for x in t),parsed_size_ok=sum(x['bytes_ok']=='True' for x in t),not_found=len(miss),missing_deleted=sum(x[70]=='true' for x in miss),missing_other=sum(x[70]!='true' for x in miss)))
  # Prefix only. Check 637's derived listing on slices, never claim a complete global day.
  times=[x[4] for x in data]
  c=sqlite3.connect(':memory:');c.execute('create table ev(kind,ts,rid,ns,title)')
  c.executemany('insert into ev values(?,?,?,?,?)',((v[2],v[4],v[60],v[31],v[29]) for v in data))
  for mins in [30,60,90]:
   start=month+'-01 00:00:00';end=month+f'-01 {mins//60:02d}:{mins%60:02d}:00'
   if end>max(times):continue
   one=sorted((x[60],x[31],x[29]) for x in rows if start<=x[4]<end)
   two=c.execute("select rid,ns,title from ev where kind='revision' and ts>=? and ts<? order by rid,ns,title",(start,end)).fetchall()
   assert one==two
   checks.append(dict(section='637',month=month,minutes=mins,sorted_input=times==sorted(times),rows=len(one),distinct_ids=len({e[0] for e in one}),mainspace=sum(e[1]=='0' for e in one),empty_title=sum(not e[2] for e in one),agree=one==two,result_sha256=hashlib.sha256(json.dumps(one).encode()).hexdigest()))
  c.close()
 write('aligned.csv',out);write('adaptation.csv',checks)
 print(*out,sep='\n')
if __name__=='__main__':run()
