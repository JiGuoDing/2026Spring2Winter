from query_meta import *
p=R/'qhistory_27382'
if not p.exists():p=get(p.name,Q+'history/27382')
links=[tr.select_one('a')['href'].split('/')[-2:] for tr in soup(p).select('tr')[1:] if tr.select_one('a')]
assert len(links)>=30
chosen=links[:15]+links[-15:]
if 'fetch' in sys.argv:
 obtain([(f'qrun_{n}_meta',f'run/{n}/meta') for _,n in chosen])
for x,y in [('1123041','1089169'),('1162499','1127567')]:
 for u in [f'history/27382/{x}/{y}',f'run/{y}/status',f'run/{y}/output/0/json']:
  if not (R/('q'+u.replace('/','_'))).exists():time.sleep(1);get('q'+u.replace('/','_'),Q+u)
out=[]
for i,(a,n) in enumerate(chosen):
 f=R/f'qrun_{n}_meta'
 if not f.exists():continue
 j=json.loads(f.read_bytes());r=j['run'];v=j['rev'];q=j['query']
 assert str(r['id'])==n and str(v['id'])==a and q['id']==27382 and q['published']
 row=dict(window='recent' if i<15 else 'early',query=27382,rev=a,run=n,registered=r['timestamp'],revision=v['timestamp'],state=r['status'],db=v['query_database'],sql_sha256=hashlib.sha256(v['sql'].strip().encode()).hexdigest(),output_rows='',reviews='',accept='',decline='',reject='')
 if n in ['1089169','1127567']:
  meta=json.loads((R/f'qrun_{n}_status').read_bytes())
  assert r['status']==meta['status'] and datetime.fromtimestamp(int(meta['timestamp']),timezone.utc).replace(tzinfo=None)==datetime.fromisoformat(r['timestamp'])
  assert soup(R/f'qhistory_27382_{a}_{n}').select_one('#code').text.strip().replace('\r\n','\n')==v['sql'].strip().replace('\r\n','\n')
  d=json.loads((R/f'qrun_{n}_output_0_json').read_bytes())
  assert d['meta']==dict(query_id=27382,run_id=int(n),rev_id=int(a))
  row['output_rows']=len(d['rows'])
  for k in ['reviews','accept','decline','reject']:row[k]=sum(int(x[d['headers'].index(k)] or 0) for x in d['rows'])
 out.append(row)
write('quarry_runs.csv',out);print(len(links),len(out),len({x['sql_sha256'] for x in out}))

