"""Compile reproducibility inventory; no user credentials or question text in published tables."""
from collect import *
from collections import Counter
from crosscheck import read
def summarise():
 rows=read('sql_audit'); dates={x['section']:x['day'] for x in read('community')}
 gaps=[]
 for r in rows:
  d=dates[r['section']]
  if r['registered'] and d:
   gap=(datetime.fromisoformat(r['registered']).date()-datetime.strptime(d,'%Y%m%d').date()).days
   gaps.append(dict(section=r['section'],qid=r['query'],discussion_date=d,latest=r['registered'],days=gap))
 write('registration_gaps.csv',gaps)
 print('days',len(gaps),sum(abs(x['days'])<=1 for x in gaps),sum(x['days']< -1 for x in gaps),sum(x['days']>1 for x in gaps),sum(abs(x['days'])>30 for x in gaps))
 print('states',Counter(x['status'] for x in rows))
 print('timestamps',Counter(x['registered'][:4] for x in rows))
 print('dbs',Counter(x['db'] for x in rows).most_common(8))
 print('distinct_sql',len(set(x['sql_sha256'] for x in rows if x['sql_sha256'])))
 print('parse',sum(x['parsed']=='1' for x in rows))
 print('groups',Counter(g for x in rows for g in x['groups'].split('|')))
 print('event_only',sum(x['groups']=='event' and x['multi']=='0' for x in rows))
 print('multi',sum(x['multi']=='1' for x in rows),'join',sum(x['has_join']=='1' for x in rows),'relative',sum(x['relative_time']=='1' for x in rows))
 print('states by time',Counter((x['registered'][:4],x['status']) for x in rows))
 print('present',sum(bool(x['registered']) and bool(x['sql_sha256']) and bool(x['db']) for x in rows))
 print('runtime',sum(x['revision_time']!=x['registered'] for x in rows))
 print('tables',Counter(name for x in rows for name in x['tables'].split('|') if name).most_common(12))
 assert len(rows)==len(set(x['query'] for x in rows))==200
 assert len(read('community'))==337 and len(read('sample200'))==200 and len(read('diagnostics30'))==30
 assert len(read('quarry_runs'))==30
 assert len(read('finance_evidence'))==5703 and len(read('finance_pairs'))==40 and len(read('finance_originals'))==20
 assert all(x['period_in_body']==x['cik_match']=='True' for x in read('finance_pairs'))
 logs=read('log_summary')
 assert len(logs)==2 and sum(int(x['valid']) for x in logs)==86013133
 for x in logs:
  assert int(x['valid'])+int(x['invalid_incl_blank'])+int(x['other_day'])==int(x['rows'])
  day=datetime.strptime(x['archive'][3:11],'%Y%m%d').date().isoformat()
  for key,kind in [('main','primary'),('other','other')]:
   assert int(x[key])==sum(int(y['visits']) for y in read('log_match') if y['kind']==kind and y['hour'].startswith(day))
 assert len(read('decisions'))==257
 assert len(read('title_case'))==3 and sum(x['multiset_equal']=='True' for x in read('title_case'))==1
 assert len(read('adaptation'))==12
 assert sum(int(x['all_refs_in_sec']) for x in read('finance_originals'))==132
 for x in read('aligned'):
  assert int(x['eligible'])==int(x['joined'])+int(x['not_found'])
  assert int(x['joined'])==int(x['nonempty'])+int(x['empty_known'])+int(x['missing_content'])
 assert len(read('aligned'))==4 and all(x['agree']=='True' for x in read('adaptation'))
 assert sum(int(x['bytes']) for x in read('wm_files'))==337404305788
 window=read('window_disposition')
 byid={x['run_id']:x for x in window}
 assert len(window)==len(byid)==232
 assert len({x['query_id'] for x in window})==58
 assert not {x['query_id'] for x in window}&{x['query'] for x in rows}
 assert sum(x['reason']!='outside_enwiki' for x in window)==51
 assert all(x['admitted']=='0' for x in window)
 ps=read('window_profiles')
 assert len(ps)==66
 for a in ps:
  b=byid[a['run']]
  assert (a['rev'],a['query'],a['db'],a['code'],a['ts'])==(b['revision_id'],b['query_id'],b['query_database'],b['status_at_export'],b['registered_s'])
  assert {'1':'failed','4':'complete','5':'superseded','6':'stopped'}[a['code']]==a['state']
 for scope in ('all','enwiki'):
  h=[x for x in read('window_hours') if x['scope']==scope]
  assert len(h)==48 and sum(int(x['runs']) for x in h)==(232 if scope=='all' else 51)
 fp={a['run']:a for a in read('window_hashes')}
 assert len(fp)==17
 for fn,n in [('window_pairs',11),('window_sql_pairs',12)]:
  pairs=read(fn)
  assert len(pairs)==n
  for a in pairs:
   u,v=fp[a['previous']],fp[a['current']]
   assert (u['nrows'],v['nrows'])==(a['before'],a['after'])
   for k,field in [('ordered','same_ordered'),('unordered','same_multiset')]:
    assert str(u[k]==v[k])==a[field]
 relevant=[a for a in pairs if a['schema_lookup']=='0']
 assert len(relevant)==11 and sum(a['same_multiset']=='True' for a in relevant)==2
 assert len(set(a['query'] for a in relevant if a['same_multiset']=='True'))==1
 print('Window consistency checks passed')
def manifest():
 meta=[]
 for f in sorted(R.glob('*.meta')):
  j=json.loads(f.read_bytes())
  p=R/j['path']
  assert p.stat().st_size==j['size']
  with p.open('rb') as stream: assert hashlib.file_digest(stream,'sha256').hexdigest()==j['sha256']
  meta.append(j)
 for p in sorted(R.glob('*.part')):
  meta.append(dict(path=p.name,url=H+p.name.removesuffix('.part'),utc=datetime.fromtimestamp(p.stat().st_mtime,timezone.utc).isoformat(),size=p.stat().st_size,sha256=hashlib.sha256(p.read_bytes()).hexdigest()))
 write('sources.csv',meta)
 print('Sources:',len(meta),'bytes',sum(x['size'] for x in meta))
 paths=sorted([p for p in Path('.').rglob('*') if p.is_file() and p.parts[0] not in ('raw','.deps','__pycache__') and p.name!='SHA256SUMS.txt'])
 Path('SHA256SUMS.txt').write_text(''.join(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.as_posix()+'\n' for p in paths),encoding='utf-8')
if __name__=='__main__':summarise();manifest()

