"""Check public result digests only for runs with a repeated English query and exact SQL."""
from window_evidence import *
def digest(v):
 return hashlib.sha256(json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
def fingerprint(x,s):
 n=x['run'];url=Q+f'run/{n}/output/0/json'
 p=R/f'fingerprint_{n}.json'
 if p.exists():return json.loads(p.read_bytes())
 time.sleep(1)
 with s.get(url,timeout=(8,25),allow_redirects=False,stream=True) as res:
  res.raise_for_status()
  assert res.status_code==200
  body=bytearray()
  for chunk in res.iter_content(65536):
   body.extend(chunk)
   if len(body)>20_000_000:raise ValueError('size limit')
 j=json.loads(body)
 assert j['meta']==dict(query_id=x['query'],run_id=n,rev_id=x['rev'])
 assert x['resultsets']==1 and len(j['rows'])==int(x['rows'])
 f=dict(run=n,ordered=digest([j['headers'],j['rows']]),unordered=digest([j['headers'],sorted(map(digest,j['rows']))]),nrows=len(j['rows']))
 p.write_text(json.dumps(f),encoding='utf-8')
 (R/(p.name+'.meta')).write_text(json.dumps(dict(path=p.name,url=url,utc=datetime.now(timezone.utc).isoformat(),size=p.stat().st_size,sha256=hashlib.sha256(p.read_bytes()).hexdigest())),encoding='utf-8')
 return f
def run():
 rows=data()
 assert len(set(x['query_id'] for x in rows))==58
 a=targets(rows)
 samples=[json.loads((R/f"window_{x['run_id']}.json").read_bytes()) for x in a]
 assert len(samples)==66
 write('window_profiles.csv',samples)
 key=lambda x:(x['ts']//86400,x['db'],x['query'],x['sql_digest'])
 eng=[x for x in samples if x['db'] in ('enwiki','enwiki_p')]
 assert len(eng)==51
 print('states',Counter((x['code'],x['state']) for x in samples))
 s=requests.Session();s.headers.update({'User-Agent':UA})
 hashes={};prev={};pairs=[];summary=[];hour=[];dispositions=[]
 # Compare the same revision text across forks independently of query identity.
 crosskey=lambda x:(x['ts']//86400,x['db'],x['sql_digest'])
 allfreq=Counter(map(crosskey,eng))
 last={};allpairs=[]
 audit_examples={i:next(x['sql_digest'] for x in eng if x['run']==i) for i in (824791,824792,1164663)}
 for t in dates:
  day=datetime.fromtimestamp(t,timezone.utc).date().isoformat()
  for scope in ('all','enwiki'):
   group=[x for x in rows if x['day_start_s']==t and (scope=='all' or english(x))]
   for h in range(24):
    b=[x for x in group if (x['registered_s']-t)//3600==h]
    hour.append(dict(day=day,scope=scope,hour=h,runs=len(b),queries=len(set(x['query_id']for x in b))))
  cur=[x for x in eng if t<=x['ts']<t+86400]
  for q in sorted(set(x['query'] for x in cur)):
   b=[x for x in cur if x['query']==q]
   summary.append(dict(day=day,query=q,runs=len(b),span_s=b[-1]['ts']-b[0]['ts'],db='|'.join(sorted(set(x['db']for x in b))),distinct_sql=len(set(x['sql_digest']for x in b)),exact_returns=len(b)-len(set(map(key,b))),statuses='|'.join(x['state'] for x in b),tables='|'.join(sorted(set(i for x in b for i in x['tables'].split('|') if i)))))
  for x in cur:
   k=key(x)
   if allfreq[crosskey(x)]>1 and x['resultsets']==1 and x['rows'].isdigit():
    try:hashes[x['run']]=fingerprint(x,s)
    except requests.RequestException as e:
     if e.response is not None and e.response.status_code in (403,429):raise
     print('unavailable',x['run'])
   if k in prev:
    y=prev[k];h1=hashes.get(y['run']);h2=hashes.get(x['run'])
    pairs.append(dict(day=day,query=x['query'],previous=y['run'],current=x['run'],gap_s=x['ts']-y['ts'],before=y['rows'],after=x['rows'],same_ordered=h1['ordered']==h2['ordered'] if h1 and h2 else '',same_multiset=h1['unordered']==h2['unordered'] if h1 and h2 else ''))
   prev[k]=x
   ck=crosskey(x)
   if ck in last:
    y=last[ck];h1=hashes.get(y['run']);h2=hashes.get(x['run'])
    allpairs.append(dict(day=day,previous=y['run'],current=x['run'],prev_query=y['query'],query=x['query'],gap_s=x['ts']-y['ts'],schema_lookup=int(x['sql_digest']==audit_examples[1164663]),before=y['rows'],after=x['rows'],same_ordered=h1['ordered']==h2['ordered'] if h1 and h2 else '',same_multiset=h1['unordered']==h2['unordered'] if h1 and h2 else ''))
   last[ck]=x
 profiles={x['run']:x for x in samples}
 for r in rows:
  x=profiles.get(r['run_id'])
  reason='outside_enwiki'
  if english(r):
   if x['state'] in ('failed','stopped'):reason='failed_or_stopped'
   elif x['sql_digest']==audit_examples[1164663]:reason='schema_lookup'
   elif x['sql_digest'] in (audit_examples[824791],audit_examples[824792]):reason='page_random_and_links_updated'
   elif not x['resultsets']:reason='no_result_metadata'
   elif x['parsed']==0:reason='parse_unresolved'
   elif 'links' in x['groups']:reason='relation_history_required'
   elif 'logs' in x['groups']:reason='log_or_view_required'
   elif x['groups']=='event':reason='historical_fields_unverified'
   else:reason='other_dependencies_unverified'
  dispositions.append(dict(**r,inspected=int(bool(x)),reason=reason,admitted=0))
 write('window_disposition.csv',dispositions)
 write('window_hours.csv',hour)
 write('window_queries.csv',summary)
 write('window_pairs.csv',pairs)
 write('window_sql_pairs.csv',allpairs)
 write('window_hashes.csv',hashes.values())
 print('disposition',Counter(x['reason']for x in dispositions))
 print('pairs',Counter((x['day'],x['same_multiset']) for x in pairs))
 print('fingerprints',len(hashes))
if __name__=='__main__':run()
