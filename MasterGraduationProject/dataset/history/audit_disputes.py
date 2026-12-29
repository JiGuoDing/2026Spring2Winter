"""Read back both the evidence and the original records. Do not modify either population."""
from run_evidence import *
def audit():
    item=read(R/'openingDisputes68.json')['report']
    assert item['inputs']['script']==sha(D/'node_disputes.py')
    assert sum(item['codes'].values())==sum(item['decisions'].values())==item['original']==48467
    assert sum(item['body_checks'].values())==sum(x[1] for x in item['added_by_size'])==item['decisions']['check']
    assert sum(v for k,v in item['codes'].items() if k.startswith('out_'))==item['decisions']['out']
    assert item['inputs']['population']==read(R/'openingHistory01.json')['report']['sha256']
    assert item['inputs']['body']==read(R/'bodyMatch68.json')['report']['matched_sha256']
    assert item['inputs']['actions']==read(R/'dispute_actions.json')['sha256']
    assert item['inputs']['last']==read(R/'dispute_source.json')['sha256']
    body=read(R/'xml68_months18.json')
    code="""import sys,json
from pathlib import Path
sys.path[:0]=['runtime/python313','control']
import duckdb
from node_audit import digest
pins=%r
for k,v in pins.items():assert digest(Path(k))==v
c=duckdb.connect(config={'threads':2,'memory_limit':'5GB','preserve_insertion_order':False})
def q(sql):return c.execute(sql).fetchall()
c.execute('''create view d as from 'openingDisputes68/ledger.parquet';
create view r as from 'openingHistory01/opening.parquet';
create view x as from 'population/xml68_months18.parquet';
create view a as from 'dispute_inputs/actions.parquet' ''')
assert q('''select count(*) from (from d full join (select page_id,outcome from r where outcome in
 ('review','older_conflict','title_collision','title_unclear','id_dispute')) r using(page_id) where d.outcome is distinct from r.outcome)''')==[(0,)]
assert q("select count(*) from d where decision='out' and code='out_other_space' and (possible_main<>0 or last_space=0 or roster_ns=0 or changes>0)")==[(0,)]
assert q("select count(*) from d where decision='out' and code='out_terminal_delete' and (last_event<'2025-01-25' or n_at_last<>1 or final_deletes<>1)")==[(0,)]
matched=q('''select d.code,count(*),count(*) filter(x.ties<>1 or x.parent is distinct from coalesce(a.parent,0)
    or x.ts is distinct from a.ts or x.digest is distinct from a.content_hash or x.nbytes is distinct from a.nbytes
    or x.quality<>'ok' or x.kind<>'no_directive' or a.page_id is null or x.rev is distinct from d.rev)
    from d join x using(page_id) left join a on a.page_id=d.page_id and a.rev=d.rev
    where d.decision='check' group by 1 order by 1''')
assert not sum(row[2] for row in matched),matched
added=q('''select code,count(*),count(*) filter(discontinuities>0),count(*) filter(last_event>='2024-12-02'),
    count(*) filter(last_edit>='2024-12-02') from d where decision='check' group by 1 order by 1''')
print(json.dumps(dict(checked=matched,added_and_discontinuities_recent_events_recent_edits=added,
    absent=q("select outcome,code,count(*) from d where last_event is null group by 1,2 order by 1,2"),
    blocked_body=q("select body,count(*) from d where code='hold_body' group by 1"),
    clients_dec02=q("select client,sum(visits),sum(if(page_id is null,visits,0)) from 'partitions/views/20241202.parquet' group by 1 order by 1"))))
"""%{'openingDisputes68/ledger.parquet':item['sha256'],'dispute_inputs/actions.parquet':item['inputs']['actions'],
      'openingHistory01/opening.parquet':item['inputs']['population'],'population/xml68_months18.parquet':body['opening_sha256']}
    data=json.loads(remote('gpu04',f'cd {ROOT} && nice -n 15 /data1/jgd/software/miniconda3/bin/python -B -',input=code.encode(),stdout=subprocess.PIPE).stdout)
    assert sum(row[1] for row in data['checked'])==item['body_checks']['text_match']
    assert sum(row[2] for row in data['absent'])==item['original']-item['last_seen']
    js(R/'disputes_checked.json',dict(utc=now(),ledger_sha256=item['sha256'],**data))
    print(data)
if __name__=='__main__':audit()
