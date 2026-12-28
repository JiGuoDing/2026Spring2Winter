"""Check the authorised read-only query locally, or validate its downloaded JSON."""
from crosscheck import *
import sqlglot
dates=[1706745600,1793491200]
fields='day_start_s day_rows run_id registered_s status_at_export revision_id revision_s query_database query_id parent_id'.split()
def test_sql():
 sql=Path('run_window.sql').read_text()
 assert len(sqlglot.parse(sql,read='mysql'))==1
 c=sqlite3.connect(':memory:')
 c.create_function('FROM_UNIXTIME',1,lambda n:n)
 c.create_function('UNIX_TIMESTAMP',1,lambda n:n)
 c.executescript('''create table query_run(id,query_rev_id,status,timestamp);
 create table query_revision(id,timestamp,query_database,query_id);
 create table "query"(id,parent_id,published);
 insert into "query" values (1,2,1),(2,null,0);
 insert into query_revision values(12,0,'test',1),(13,0,'test',2);''')
 for j,t in enumerate(dates):
  c.executemany('insert into query_run values(?,?,0,?)',[(10*j+i,v,t+k) for i,(k,v) in enumerate([(-1,12),(0,12),(0,12),(1,13),(86399,12),(86400,12)])])
 cur=c.execute(sql)
 assert [a[0] for a in cur.description]==fields
 rows=cur.fetchall()
 assert [x[2] for x in rows]==[1,2,4,11,12,14]
 assert all(x[1]==3 and x[-1] is None for x in rows)
 assert [datetime.fromtimestamp(t,timezone.utc).isoformat() for t in dates]==['2024-02-01T00:00:00+00:00','2026-11-01T00:00:00+00:00']
 c.close()
 print('Local boundary and publication filter checks passed')
def validate(f):
 d=json.loads(Path(f).read_bytes())
 assert d['headers']==fields
 rows=[dict(zip(fields,row,strict=True)) for row in d['rows']]
 assert len(set(int(x['run_id']) for x in rows))==len(rows)
 assert set(int(x['day_start_s']) for x in rows)==set(dates)
 out=[]
 for t in dates:
  a=[x for x in rows if int(x['day_start_s'])==t]
  assert all(int(x['day_rows'])==len(a) and t<=int(x['registered_s'])<t+86400 for x in a)
  counts=Counter(int(x['registered_s']) for x in a)
  out.append(dict(day=datetime.fromtimestamp(t,timezone.utc).date().isoformat(),rows=len(a),queries=len(set(x['query_id'] for x in a)),revisions=len(set(x['revision_id'] for x in a)),tied_rows=sum(v for v in counts.values() if v>1),db_missing=sum(not x['query_database'] for x in a),enwiki=sum(x['query_database'] in ['enwiki','enwiki_p'] for x in a),revision_different=sum(x['revision_s']!=x['registered_s'] for x in a),hours=len(set((s-t)//3600 for s in counts)),states=json.dumps(dict(Counter(str(x['status_at_export']) for x in a)),sort_keys=True)))
 write('window_summary.csv',out)
 print(out)
if __name__=='__main__':
 test_sql()
 if len(sys.argv)==2:validate(sys.argv[1])
