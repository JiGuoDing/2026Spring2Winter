"""Inspect already published revisions via GET. Save only a derived profile per run.
No submitted SQL, execution of source SQL, author fields, result content or raw query text."""
from windows import *
from dependency import profile
from collections import defaultdict
def data():
 p=get('window.json',Q+'run/1184060/output/0/json',1000000)
 validate(p)
 d=json.loads(p.read_bytes())
 assert d['meta']==dict(run_id=1184060,rev_id=1220313,query_id=112750)
 assert len(d['rows'])==232
 return [dict(zip(fields,line,strict=True)) for line in d['rows']]
def english(r):return r['query_database'] in ('enwiki','enwiki_p')
def targets(rows):
 shared=set.intersection(*[{x['query_id'] for x in rows if x['day_start_s']==t} for t in dates])
 return [r for r in rows if english(r) or r['query_id'] in shared]
def extract(r,s):
 n=r['run_id'];url=Q+f'run/{n}/meta'
 p=R/f'window_{n}.json'
 if p.exists():return json.loads(p.read_bytes())
 time.sleep(1)
 resp=s.get(url,timeout=(8,20),allow_redirects=False)
 resp.raise_for_status()
 assert resp.status_code==200
 j=resp.json()
 q,v,run=j['query'],j['rev'],j['run']
 assert q['published'] and (q['id'],v['id'],run['id'])==(r['query_id'],r['revision_id'],n)
 assert v['query_database']==r['query_database']
 for t,part in [('registered_s',run),('revision_s',v)]:
  assert datetime.fromtimestamp(r[t],timezone.utc).replace(tzinfo=None)==datetime.fromisoformat(part['timestamp'])
 sql=v['sql']
 info=(run.get('extra') or {}).get('resultsets') or []
 counts=[k.get('rowcount') for k in info]
 out=dict(run=n,query=q['id'],rev=v['id'],state=run['status'],code=r['status_at_export'],db=r['query_database'],ts=r['registered_s'],
          sql_digest=hashlib.sha256(sql.encode()).hexdigest(),resultsets=len(info),rows='|'.join(map(str,counts)),parsed=0,tables='',groups='',unknown='',table_count='',multi='',has_join='',relative_time='',qualified='')
 try:out.update(profile(sql))
 except (ValueError,RecursionError,sqlglot.errors.SqlglotError):pass
 p.write_text(json.dumps(out),encoding='utf-8')
 (R/(p.name+'.meta')).write_text(json.dumps(dict(path=p.name,url=url,utc=datetime.now(timezone.utc).isoformat(),size=p.stat().st_size,sha256=hashlib.sha256(p.read_bytes()).hexdigest())),encoding='utf-8')
 return out
def fetch():
 a=targets(data());s=requests.Session();s.headers.update({'User-Agent':UA})
 for i,r in enumerate(a):
  try:o=extract(r,s)
  except requests.RequestException as e:
   print('not fetched',r['run_id'],type(e).__name__,flush=True)
   if e.response is not None and e.response.status_code in [403,429]:break
   continue
  if i%10==0:print(i,len(a),o['state'],flush=True)
if __name__=='__main__':fetch()
