"""Compare coverage, burstiness and sensitivity to title-only records without assigning those records."""
from run_evidence import *
def audit(n):
    label=f'revisedHeat{n:02}'
    info=read(R/(label+'.json'))['report']
    assert info['inputs']['script']==sha(D/'node_heat.py') and info['inputs']['n']==n
    assert info['inputs']['ledger']==read(R/'disputes_checked.json')['ledger_sha256']
    assert info['thresholds']==[1,n,n*10,n*100] and len(info['pins'])==len(info['days'])==n
    assert info['days']==[(date(2024,12,2)+timedelta(days=i)).strftime('%Y%m%d') for i in range(n)]
    assert sum(a[3] for a in info['classes'])==info['provisional']
    stable=dict(zip(info['stable_columns'],info['stable']))
    assert sum(k for _,_,k in info['matrix'])==stable['pages']
    assert sum(k for i,j,k in info['matrix'] if i!=j)==stable['band_changed']
    assert sum(k for i,j,k in info['matrix'] if not i and j)==stable['from_zero']
    assert all(i<=j for i,j,k in info['matrix'])
    code="""import sys,json
from pathlib import Path
sys.path[:0]=['runtime/python313','control']
import duckdb
from node_audit import digest
f=Path('%s/heat.parquet')
assert digest(f)==%r
n=%d
c=duckdb.connect(config={'threads':2,'memory_limit':'5GB','preserve_insertion_order':False})
def q(sql):return c.execute(sql).fetchall()
c.execute(f'''create view all_pages as from '{f}';
create macro b(x) as case when x=0 then 0 when x<{n} then 1 when x<{n}*10 then 2 when x<{n}*100 then 3 else 4 end;
create view audited as select *,b(id_visits+missing_title_id) alt,
   case when nbytes<4096 then 0 when nbytes<65536 then 1 else 2 end size_group from all_pages where coverage='stable' ''')
assert q('''select count(*),sum(same_title),sum(id_visits),count(*) filter(b(same_title)<>b(id_visits)),
  count(*) filter(id_band is distinct from b(id_visits) or exact_band is distinct from b(same_title)) from audited''')==[%r]
assert q('select count(*) from all_pages where coverage<>\\'stable\\' and (id_band is not null or exact_band is not null)')==[(0,)]
print(json.dumps(dict(
  alternate_title_assignment=q('select count(*) filter(alt<>id_band),count(*) filter(alt<>id_band and id_band=0),count(*) filter(id_band=0) from audited')[0],
  size_matrix=q('select size_group,count(*),count(*) filter(id_band<>exact_band),count(*) filter(id_band<>alt) from audited group by 1 order by 1'),
  count_and_active_days=q('select id_band,count(*),count(*) filter(active_days=1),count(*) filter(active_days=%d),sum(id_visits) from audited group by 1 order by 1'),
  coverage=q('select cohort,coverage,count(*),count(*) filter(observed_days=0),sum(id_visits) from all_pages group by 1,2 order by 1,2'))))
"""%(label,info['sha256'],n,(*info['stable'][:4],0),n)
    data=json.loads(remote('gpu04',f'cd {ROOT} && nice -n 15 /data1/jgd/software/miniconda3/bin/python -B -',input=code.encode(),stdout=subprocess.PIPE).stdout)
    assert data['alternate_title_assignment'][1]==stable['zero_with_missing']
    js(R/(label+'_checked.json'),dict(utc=now(),heat_sha256=info['sha256'],**data))
    print(data)
if __name__=='__main__':audit(int(sys.argv[1]))
