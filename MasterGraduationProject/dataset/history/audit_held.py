"""Verify the immutable receipts, membership delta and the 15 disclosed dates by a second source scan."""
from run_evidence import *
def audit():
    files={k:read(R/(k+'.json'))['report'] for k in ['scope72','heldIdentity72','scopeDays15Trial','openingDisputes68']}
    s,h,t,d=[files[k] for k in files]
    assert s['inputs']['held']==h['sha256'] and h['inputs']['ledger']==d['sha256']
    assert t['inputs']['scope']==s['sha256'] and t['inputs']['script']==sha(D/'node_window72_first.py')
    assert h['inputs']['script']==sha(D/'node_held.py') and h['inputs']['resolver']==sha(D/'held_chain.py')
    assert s['inputs']['script']==sha(D/'node_scope.py')
    assert h['pending']==h['decisions']['unconfirmed_outside']+h['decisions']['hold']
    assert sum(h['decisions'].values())==sum(h['december'].values())==d['decisions']['hold']==4994
    assert sum(n for _,_,n in h['routes'])==sum(n for _,_,n in h['previous'])==4994
    assert s['rows']==s['body_matched']+s['pending_bodies']==t['rows']==6969757-s['withheld_from_previous']+h['decisions']['check']
    assert len(t['days'])==15 and not t['complete_calendar']
    days=read(R/'scopeDays72.json')['days']
    assert all(days[k]['sha256']==t['day_hashes'][k] for k in t['days'])
    assert sum(days[k]['id_visits'] for k in t['days'])==t['recorded_id_visits']
    code="""import sys,json
from pathlib import Path
sys.path[:0]=['runtime/python313','control']
from node_audit import digest
import duckdb
for f,h in %r.items():assert digest(Path(f))==h
dates=%r
c=duckdb.connect(config={'threads':2,'memory_limit':'5GB','preserve_insertion_order':False})
def q(sql):return c.execute(sql).fetchall()
c.execute('''create view h as from 'heldIdentity72/held.parquet';
  create view l as from 'openingDisputes68/ledger.parquet';
  create view s as from 'scope72/candidates.parquet';
  create view x as from 'population/xml72_months18.parquet';
  create view r as from 'scopeDays15Trial/scores.parquet';
  create temp table reviewed as from s where cohort='reviewed';
  create view ev as from 'population/jan22_31.parquet' ''')
assert q('''select count(*) from h full join (from l where decision='hold') l using(page_id)
 where h.prior_code is distinct from l.code''')==[(0,)]
assert q('''select count(*) from reviewed full join (from h where decision='check') h using(page_id)
 where h.proposed_rev is distinct from reviewed.rev or h.proposed_title is distinct from reviewed.title
 or h.proposed_size is distinct from reviewed.nbytes''')==[(0,)]
assert q('''select count(*) from reviewed a join h using(page_id) join x using(page_id)
   where x.rev is distinct from a.rev or x.ts is distinct from h.proposed_ts or x.digest is distinct from h.proposed_hash
   or x.kind<>'no_directive' or x.quality<>'ok' or x.parent is distinct from h.proposed_parent or x.ties<>1''')==[(0,)]
assert q('''select count(*) from reviewed a join ev e on e.ns=0 and e.title=a.title and a.page_id<>e.page_id''')==[(0,)]
assert q('''select count(*) from h where decision='check' and outcome='older_conflict' and
  (dec_rev is distinct from jan_rev or dec_size is distinct from jan_size or dec_title is distinct from jan_title
   or dec_redirect or jan_redirect or after_dec<>0)''')==[(0,)]
assert q("select count(heat_band),count(*) from r")==[(0,6971119)]
inputs=['partitions/views/'+day+'.parquet' for day in dates]
c.execute(f'''create temp table direct as select a.page_id,sum(v.visits) v_sum,
 sum(if(a.title=v.title,v.visits,0)) named,count(distinct v.day_utc) filter(v.visits>0) seen
 from read_parquet({inputs!r}) v join reviewed a using(page_id)
 where a.last_day is null or v.day_utc>a.last_day group by 1''')
assert q('''select count(*) from r left join direct using(page_id) where r.cohort='reviewed'
   and (coalesce(v_sum,0)<>r.visits or coalesce(named,0)<>r.same_title or coalesce(seen,0)<>r.active_days)''')==[(0,)]
route=q('''select h.route,count(*),count(*) filter(r.visits>0),sum(r.visits),sum(r.same_title),max(r.visits)
 from h join r using(page_id) where r.cohort='reviewed' group by 1 order by 4 desc''')
concentration=q('''with ranked as (select visits,row_number() over (order by visits desc,page_id) pos
 from r where cohort='reviewed') select sum(visits),sum(visits) filter(pos<=10),sum(visits) filter(pos<=100) from ranked''')[0]
collision=q('''with pairs as (select h.page_id,count(e.page_id) by_title from h left join ev e
    on h.proposed_title=e.title and e.ns=0 and e.page_id<>h.page_id
    where h.route='candidate_paired_birth' and h.rival_claim group by 1)
  select count(*),count(*) filter(by_title>0) from pairs''')[0]
lost=q('''select m.assessment,count(*) from 'revisedHeat07/heat.parquet' prev
   anti join s using(page_id) join 'bodyMatch72/matched.parquet' m using(page_id) group by 1 order by 1''')
print(json.dumps(dict(routes=route,reviewed_visits_top10_top100=concentration,birth_rivals_and_guard_titles=collision,withdrawn=lost)))
"""%({'scope72/candidates.parquet':s['sha256'],'heldIdentity72/held.parquet':h['sha256'],
    'scopeDays15Trial/scores.parquet':t['sha256'],'openingDisputes68/ledger.parquet':d['sha256'],
    'population/xml72_months18.parquet':h['inputs']['body'],'population/jan22_31.parquet':h['inputs']['events']},t['days'])
    obj=json.loads(remote('gpu04',f'cd {ROOT} && nice -n 15 /data1/jgd/software/miniconda3/bin/python -B -',input=code.encode(),stdout=subprocess.PIPE).stdout)
    assert sum(z[1] for z in obj['withdrawn'])==s['withheld_from_previous']
    assert sum(z[1] for z in obj['routes'])==h['decisions']['check']
    assert sum(z[3] for z in obj['routes'])==next(z[-1] for z in t['groups'] if z[0]=='reviewed')
    js(R/'held_checked.json',dict(utc=now(),scope=s['sha256'],held=h['sha256'],days=t['days'],**obj))
    print(obj)
if __name__=='__main__':audit()
