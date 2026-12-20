"""Recalculate receipt counts and paired estimates from the archived JSON. Standard library only.
Use: python -B audit_raw.py <receipts.zip> <tables> <new_output_directory>
"""
from pathlib import Path
from zipfile import ZipFile
from collections import defaultdict,Counter
from statistics import median,mean
import json,csv,hashlib,math,sys
assert __debug__
zipfile,tab,dest=map(Path,sys.argv[1:])
data=ZipFile(zipfile)
def dec(p):return json.loads(data.read(p))
def digest(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
def csvrows(p):
    with (tab/p).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def write(name,rows):
    with (dest/name).open('x',encoding='utf-8-sig',newline='')as stream:
        w=csv.DictWriter(stream,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
def close(a,b,what=''):
    assert math.isclose(float(a),float(b),rel_tol=1e-10,abs_tol=.0002),(a,b,what)
def key(r):return r['phase'],r['event'],int(r['round']),r['arm']
def tally(x):return sum(t['tool']==x for t in calls)
def total(x,k):return sum(t[k] for t in calls if t['tool']==x)
assert data.testzip() is None
entries=data.read('evidence.sha256').decode().splitlines()
assert len(set(data.namelist()))==len(entries)+1==len(data.namelist())
for line in entries:
    h,p=line.split('  ',1)
    assert hashlib.sha256(data.read(p)).hexdigest()==h
seen=set()
requests=Counter()
def reconcile(client,server,source):
    sums=lambda seq:Counter((i['id'],i['tool'],i['service_ms']) for i in seq)
    assert sums(client)==sums(server)
    for c in client:
        assert c['id'] not in seen
        seen.add(c['id'])
        requests[source+'/'+c['tool']]+=1
cal=dec('precalibration/lock.json')
cid={v['id'] for v in cal['server']}
reconcile([q for q in map(json.loads,data.read('precalibration/gpu04_scale_calls.jsonl').splitlines()) if q['id'] in cid],cal['server'],'calibration')
tasks={key(r):r for r in csvrows('tasks.csv')}
bydelivery={(*key(r),r['role']):r for r in csvrows('deliveries.csv')}
assert len(tasks)==640 and len(bydelivery)==704
all_rows={}
reuses=Counter()
migrations=[]
rounds=Counter()
order=Counter()
actual_by_delivery={}
terms='sql rag calls sql_ms rag_ms backend_ms sql_server_ms rag_server_ms model_ms other_ms wall_ms selection_ms warm_ms warm_other_ms inclusive_ms update_ms model_turns output_tokens metadata_bytes'.split()
for phase,events in [('controlled',18),('autonomous',18),('short',4)]:
    base='formal-'+phase+'-scale/'
    lock=dec(base+'lock.json')
    assert lock['formal'] and len(lock['cases'])==4*events and lock['backend']=='scale'
    assert lock['status']['snapshots']==9 and lock['status']['background']==90910 and lock['status']['query_only'] and lock['status']['write_blocked']
    assert digest(dec(base+'rubric.json'))==lock['rubric']
    for p in data.namelist():
        if p.startswith(base+'preflight_'):
            pf=dec(p)
            reconcile(pf['client'],pf['server'],'preflight')
    if phase=='short':assert lock['calibration']==digest(cal)
    for case in lock['cases']:
        event=case['event'];rnd=case['round']
        folder=base+event+'_r'+str(rnd)+'/'
        ack=dec(folder+'accepted.json')
        blob=dec(folder+ack['file'])
        assert digest(blob)==ack['digest'] and ack['lock']==digest(lock) and case==blob['case']
        assert case['order']==[r['arm'] for r in blob['rows']] and len(set(case['order']))==4
        if phase!='controlled':
            first={r['target']['timing']['inference'][0].get('input_hash') for r in blob['rows']}
            assert len(first)==1 and None not in first
        if phase=='short':
            assert len({(r['initial_hash'],digest(r['objects']),r['budget_bytes'])for r in blob['rows']})==1
        block=[]
        for pos,r in enumerate(blob['rows'],1):
            arm=r['arm'];k=(phase,event,rnd,arm)
            assert k not in all_rows
            assert (r['event'],r['round'],r['position'],r['lock'])==(event,rnd,pos,ack['lock'])
            order[phase,event,arm,pos]+=1
            rounds[phase,arm]+=1
            calls=[];gens=[];wall=0;update=0
            warm=r['warm'];block+=warm['gpu04']
            if phase=='short':assert r['used_bytes']<=r['budget_bytes']==r['full_bytes']*65//100
            for role in (['target','competing'] if phase=='short' else ['target']):
                t=r[role];tim=t['timing']
                ref=bydelivery[(*k,role)]
                chk=Counter(x['tool'] for x in tim['gpu04'])
                actual_by_delivery[(*k,role)]=chk['sql']+chk['rag']
                assert actual_by_delivery[(*k,role)]==int(ref['calls'])
                close(tim['wall_ms'],ref['wall_ms'])
                if phase!='controlled':
                    assert ref['review']==digest([ack['lock'],event,rnd,pos,role,digest(t.get('answer_text')or '')])[:24]
                if role=='competing' and r['competing_resp_hit']:
                    assert not tim['gpu04'] and not tim['inference']
                    assert t['answer_text']==cal['bank'][r['second_task']]['answer']
                    reuses[phase,arm,'whole_answer']+=1
                for a in t['trace']:
                    if a['action']!='reuse':continue
                    assert not a['calls'] and a['same_result'] and a['source_key']==a['key']
                    assert a['source_permission']==a['permission'] and not a['pending']
                    assert a['current_generation']>=a['origin_generation']>=1
                    old=a['origin_generation']<a['current_generation'] or (role=='competing' and not any(q.get('key')==a['key'] and q['action']=='read'for q in t['trace']))
                    cross=a['origin_branch']!=a['branch']
                    reuses[phase,arm,('historical' if old else 'same_request')+('_cross' if cross else '_same')]+=1
                    if cross or (event=='E14' and a['step'] in ['rag_t5_ops_overview','sql_t5_inv']):
                        migrations.append(dict(phase=phase,event=event,round=rnd,method=arm,role=role,step=a['step'],origin=a['origin_branch'],used_in=a['branch'],historical=old,cross=cross,cache_key=digest(a['key'])))
                wall+=tim['wall_ms'];update+=tim.get('update_ms_included',0)
                calls+=tim['gpu04'];gens+=tim['inference']
                close(tim['local_residual_ms']+sum(c['client_ms'] for c in tim['gpu04'])+sum(c['latency_ms']for c in tim['inference']),tim['wall_ms'])
            block+=calls
            sql=tally('sql');rag=tally('rag')
            sqlms=total('sql','client_ms');ragms=total('rag','client_ms')
            llm=sum(c['latency_ms']for c in gens)
            sel=r.get('selection_ms',0)
            close(wall,r['wall']);close(wall+warm['wall_ms']+sel,r['inclusive'])
            raw=dict(sql=sql,rag=rag,calls=sql+rag,sql_ms=sqlms,rag_ms=ragms,backend_ms=sqlms+ragms,
                     sql_server_ms=total('sql','service_ms'),rag_server_ms=total('rag','service_ms'),
                     model_ms=llm,other_ms=wall-llm-sqlms-ragms,wall_ms=wall,selection_ms=sel,warm_ms=warm['wall_ms'],
                     warm_other_ms=warm['non_remote_ms'],inclusive_ms=wall+sel+warm['wall_ms'],update_ms=update,
                     model_turns=len(gens),output_tokens=sum(c.get('generated',0)for c in gens),metadata_bytes=warm['metadata_bytes'])
            for col in terms:close(raw[col],tasks[k][col],(k,col))
            all_rows[k]=raw
        reconcile(block,blob['server'],phase)
assert len(all_rows)==len(order)==640 and set(order.values())=={1}
assert sum(rounds.values())==640 and sorted(rounds.values())==[16]*4+[72]*8
assert len(seen)==json.loads((tab/'summary.json').read_bytes())['requests_verified']
# Separate grouping implementation, keyed by case, independent of the paired-report code.
diffs=Counter()
for d in csvrows('attribution.csv'):
    diffs[d['phase'],d['event'],int(d['round']),d['baseline'],d['method'],d['role']]+=int(d['delta'])
for ref in csvrows('pairs.csv'):
    prefix=(ref['phase'],ref['event'],int(ref['round']))
    b=ref['baseline'];t=ref['method']
    for role in (['target','competing'] if prefix[0]=='short' else ['target']):
        delta=actual_by_delivery[(*prefix,b,role)]-actual_by_delivery[(*prefix,t,role)]
        assert delta==diffs[(*prefix,b,t,role)]
    for col in terms:close(all_rows[(*prefix,b)][col]-all_rows[(*prefix,t)][col],ref[col])
def accepted(group,subset):
    if subset=='all_runs':return True
    metric='steps' if subset.endswith('steps')else 'dual'
    return all(tasks[k][metric]=='True' for k in group)
checks=[]
for comp in csvrows('comparisons.csv'):
    phase=comp['phase'];b=comp['baseline'];t=comp['method'];subset=comp['subset']
    pairgroup=defaultdict(list)
    for p,event,r,arm in all_rows:
        if p!=phase or arm!=b:continue
        group=[k for k in all_rows if k[0:2]==(p,event) and (k[2]==r or subset.endswith('all_rounds')) and (subset.startswith('four') or k[3] in [b,t])]
        if accepted(group,subset):
            pairgroup[event].append((all_rows[p,event,r,b],all_rows[p,event,r,t]))
    n=sum(map(len,pairgroup.values()))
    assert n==int(comp['n']) and len(pairgroup)==int(comp['events'])
    for col in terms:
        if not n:
            assert comp[col]==comp[col+'_fraction']==comp[col+'_total_saved']==''
            continue
        per_case=[median(bv[col]-tv[col] for bv,tv in rows)for rows in pairgroup.values()]
        x=sum(bv[col] for rows in pairgroup.values()for bv,tv in rows)
        y=sum(tv[col] for rows in pairgroup.values()for bv,tv in rows)
        close(mean(per_case),comp[col],col)
        close(x-y,comp[col+'_total_saved'],col)
        if x:close((x-y)/x,comp[col+'_fraction'],col)
        else:assert not comp[col+'_fraction']
    checks.append((phase,b,t,subset))
assert len(set(checks))==len(checks)==4*3+4*7+2*7
dest.mkdir(exist_ok=False)
write('branch_hits.csv',migrations)
write('reuse_groups.csv',[dict(phase=p,arm=a,kind=k,count=v)for (p,a,k),v in sorted(reuses.items())])
summary=dict(archive_sha256=hashlib.sha256(zipfile.read_bytes()).hexdigest(),files=len(entries),
    executions=len(all_rows),deliveries=len(bydelivery),unique_requests=len(seen),by_tool=requests,distinct_positions=len(order),
    comparison_rows=len(checks),cost_columns=len(terms),hits=sum(reuses.values()),historical_cross=sum(r['historical'] and r['cross']for r in migrations))
with (dest/'checks.json').open('x',encoding='utf8')as f:json.dump(summary,f,indent=2)
print(summary)
