"""Independent pre-freeze audit. Never calls the real sampler. By default uses saved local proofs.
--check compares immutable outputs. --recheck-host also re-runs the bounded read-only gpu04 joins.
"""
from base import D,R,P,T,sha
import json,sys,csv,gzip,hashlib
from tail_frame_store29 import execute
def load(name):
    return json.loads((R/(name+'.json')).read_bytes())
def bound():
    daily=load('scopeWindow60')['report']
    dates=daily['days']
    paths={k:v for k,v in load('queue_map29')['sources'].items() if k in
           ('population/xml3108_months18.parquet','childguard3108/combined.parquet','exclusion3108/todo_safe.parquet')}
    paths.update({'scope72/candidates.parquet':daily['inputs']['scope'],
                  'deltaDaily60/slice.parquet':load('deltaDaily60')['report']['sha256']})
    paths.update({'scopeDays72/'+k+'.parquet':daily['day_hashes'][k] for k in dates})
    return dict(days=dates,inputs=paths)
def extra_bound():
    paths=bound()['inputs']
    return {k:v for k,v in paths.items() if k in ('population/xml3108_months18.parquet','childguard3108/combined.parquet')}
PINS={
    'opening_feb29_storage':'6102530f468dca8368fb78c050bdb2f078f36d2b35eaaf0b95671e94d635ea2a',
    'opening_feb29':'06fd7d999124e60bd2e467a3b4ffe5be1b9a6930f1740d3e8280001be54941bd',
    'queue_map29':'8ad244351aa3252ff3bd3615bf84bffa554bba347bf19049a104c511c51ef8e8',
    'review_status3108':'2bf2f4b03e383736bfd15ec5e3a31ecf2c64d02571435da727afb9db81fd5973',
    'queue_review29':'f663670fe27a0b1d7db87b42d0ec6fb255366df0cce55f4c6a84d4419d79f649',
    'queue_review29_storage':'5097c56235c48a5dcbf9375460ae70c386f9e1318fae3020fcbf706ac87b2740',
    'tail_projection3108':'5aee2ced7675f4e82060d6996c1340d40dcf39bf85838de9e9bd9bbc45cfc486',
    'tail_january3108':'2340594740997581097c99fd35c80893fdc80f8a0ff61dd0b6b4b587fc24f472',
    'candidate_inputs29':'c422de259d9abd7e507f93c29f9b68a37a357f95b9373d88ff387aa924c08435',
    'childguard3108':'c88b1672cfbeb6adcdebca0a0894cf249ebe66b2716ed83b7d1bf9eb3453d9c8',
    'scopeDays72':'0942db2b98d8f4d47291f4b3d91ec34a9a786a01823bc89162335ad48891b33e',
    'scopeWindow60':'5ad48d1cdb2433c56dcdc0bbde322489ecc52513ac633f077a809294b30fc691',
    'deltaDaily60':'8b56ceeae27c164d1fcfd6cb22e06f2a1e498b59131fedbb020e4eae13fb3daf',
    'sampling_design':'cff351fce5dd8418b50b6475f3443fddf5dc3cb7779035178844b9bd05b847b6',
    'opening_roles29_storage':'74dcb7e7f2f8dbbcb2c097f517c4d7c2e57251b3a0b9b3bab38472cd3b9c3548',
    'opening_roles29':'e02abc958928dfd67778e5dbf31163a03d173c07f46955ea55354a14028a63a0',
}
CALENDAR='8445fefa1e24f67f295b823f4337b3e023b75ebff66257328d40867736dabff9'
PROGRAMS={'sample_design.py':'568f68ad4bd7291072579471fc3642eda173a3fb6f9d547ae113b89e6a3aa960',
          'frame_strata29.py':'00a8de1d6483bfb9da494e4b55ff0788a04a5d41c350896b8c89afe128d08dc3'}
SOURCE=P/'tail3108/sampling_ready29_source.json'
OUT=R/'sampling_ready29.json'
CSV=OUT.with_suffix('.csv')
GOAL=1000000
from datetime import date,datetime,timedelta
from collections import Counter,defaultdict
from fractions import Fraction
from base import db
from sample_design import bucket,CUTOFF
from frame_strata29 import design_preview,AGES
import io

EXTRA_FILE=P/'tail3108/sampling_ready29_extra.json'
REMOTE=r"""
sys.path.insert(0,'runtime/python313')
import duckdb
for name,h in args['inputs'].items():
    assert digest(root/name)==h,name
c=duckdb.connect(config={'threads':2,'memory_limit':'24GB','temp_directory':'','preserve_insertion_order':'false'})
q=c.execute
def records(sql):
    cur=q(sql)
    cols=[v[0] for v in cur.description]
    return [dict(zip(cols,r)) for r in cur.fetchall()]
q('''
create temp table b as from 'childguard3108/combined.parquet';
create macro raw_band(x) as ((x>=1)::int+(x>=60)::int+(x>=600)::int+(x>=6000)::int);
create macro age_group(t) as ((t<timestamp '2025-01-31')::int+(t<timestamp '2025-01-25')::int+
                               (t<timestamp '2025-01-02')::int+(t<timestamp '2024-11-03')::int);
create macro size_group(n) as (1+(n>=4096)::int+(n>=65536)::int);
create temp table xml as select x.page_id,x.rev,x.ts,x.nbytes,x.quality,x.kind,x.ties,x.digest is not null as has_digest
 from 'population/xml3108_months18.parquet' x semi join b using(page_id,rev);
''')
clock=records('''select b.body,count(*) as rows,count(x.ts) as matched,
 countif(x.ts>=timestamp '2025-02-01') as future,
 countif(x.ts is not null and age_group(x.ts)<>cast(left(b.recency,2) as int)-1) as age_mismatch,
 countif(x.ts is not null and b.nbytes is distinct from x.nbytes) as size_mismatch,
 countif(x.ts is not null and b.size_bin is distinct from size_group(x.nbytes)) as bin_mismatch,
 countif(x.ts is not null and (not x.has_digest or x.quality<>'ok' or x.kind<>'no_directive')) as source_review,
 countif(x.ties>1) as ties from b left join xml x using(page_id,rev) group by all order by all''')
counts=records('''select count(*) as rows,count(distinct page_id) as pages,count(distinct title) as titles,
 count(distinct rev) as revisions,countif(page_id<=0 or nbytes<=0 or visits<0 or same_title<0 or same_title>visits) as invalid,
 countif(size_group(nbytes) is distinct from size_bin) as size_failure,
 countif(coalesce(heat_band,-1) is distinct from if(last_day is null and finding='consistent' and other_id=0,raw_band(visits),-1)) as heat_failure,
 countif(observed_days is distinct from greatest(0,date '2025-01-30'-coalesce(last_day,date '2024-12-01'))) as days_failure,
 countif(active_days>observed_days) as too_many_days,
 countif(evidence is distinct from case when last_day is not null then 'partial' when finding<>'consistent' then 'anchor_uncertain'
     when other_id>0 then 'title_conflict' when raw_band(visits)<>raw_band(same_title) or raw_band(visits)<>raw_band(visits+absent_id)
     then 'sensitive' else 'robust' end) as quality_failure from b''')[0]
external=records("select count(*) as overlap_count from b semi join 'exclusion3108/todo_safe.parquet' using(page_id)")[0]
heat=records('''select raw_band(visits) as misplaced_band,count(*) as pages from b where heat_band is null group by all order by all''')
cells=records('''select recency,size_bin,coalesce(heat_band,-1) as heat,count(*) as population,countif(body='text_checked') as prior_checked,
 countif(evidence='sensitive') as sensitive,countif(heat_band is not null and raw_band(visits)<>raw_band(same_title)) as stricter_change,
 countif(heat_band is not null and raw_band(visits)<>raw_band(visits+absent_id)) as looser_change
 from b group by all order by all''')
q("drop table xml")
q("create temp table compatible as select b.page_id from b join 'scope72/candidates.parquet' s using(page_id,title) where b.last_day is not distinct from s.last_day")
q("create temp table changed as from b anti join compatible using(page_id)")
q('''create temp table traffic as select page_id,sum(id_visits)::bigint v,sum(same_title)::bigint x,
 sum(absent_id)::bigint missing,sum(other_id)::bigint rival,countif(id_visits>0) as active from read_parquet(?) group by page_id''',
 [[f'scopeDays72/{key}.parquet' for key in args['days']]])
q('''create temp table by_name as select a.page_id,sum(if(s.page_id is null,s.visits,0))::bigint missing,
      sum(if(s.page_id is not null,s.visits,0))::bigint rival
 from changed a join 'deltaDaily60/slice.parquet' s using(title) where s.page_id is distinct from a.page_id
 and (a.last_day is null or s.day_utc>a.last_day) group by a.page_id;
 create temp table by_id as select a.page_id,sum(s.visits)::bigint v,sum(if(s.title=a.title,s.visits,0))::bigint x,
 count(distinct s.day_utc) filter(s.visits>0) as active
 from changed a join 'deltaDaily60/slice.parquet' s using(page_id) where a.last_day is null or s.day_utc>a.last_day group by a.page_id;
 create temp view measures as
 select 'same_basis' as origin,k.page_id,v,x,missing,rival,active from compatible k left join traffic using(page_id)
 union all select 'new_basis' as origin,k.page_id,v,x,missing,rival,active from changed k left join by_id using(page_id) left join by_name using(page_id)''')
traffic=records('''select m.origin,b.body,count(*) as pages,
 countif(b.visits is distinct from coalesce(m.v,0)) as visit_difference,
 countif(b.same_title is distinct from coalesce(m.x,0)) as exact_difference,
 countif(b.absent_id is distinct from coalesce(m.missing,0)) as missing_difference,
 countif(b.other_id is distinct from coalesce(m.rival,0)) as rival_difference,
 countif(b.active_days is distinct from coalesce(m.active,0)) as active_difference,
 countif(b.heat_band is distinct from case when b.last_day is null and b.finding='consistent' and coalesce(m.rival,0)=0
          then raw_band(coalesce(m.v,0)) end) as band_difference
 from b join measures m using(page_id) group by all order by all''')
print(json.dumps(dict(clock=clock,counts=counts,external=external,heat=heat,cells=cells,traffic=traffic)))"""
EXTRA=r"""
sys.path.insert(0,'runtime/python313')
import duckdb
for path,h in args.items():assert digest(root/path)==h
q=duckdb.connect(config={'threads':2,'memory_limit':'6GB','temp_directory':''}).execute
result=q('''
   select b.page_id,b.rev,b.recency,b.nbytes,b.size_bin,b.route,b.cohort from 'childguard3108/combined.parquet' b
     anti join 'population/xml3108_months18.parquet' x using(page_id,rev)
   where b.body='text_checked' order by b.page_id
''').fetchall()
assert len(result)==334
print(json.dumps(result))"""

def key_from_columns(recency,size_bin,heat):
    if recency not in AGES or type(size_bin)!=int or not 1<=size_bin<=3:
        raise ValueError('unknown recency or size bin')
    if heat is not None and (type(heat)!=int or not 0<=heat<=4):
        raise ValueError('unknown heat band')
    return (AGES.index(recency),size_bin-1,-1 if heat is None else heat)

def features(row,ts,spec):
    """Project certified fields to sample_design.bucket. Caller must supply independent timestamps."""
    key=key_from_columns(row['recency'],row['size_bin'],row['heat_band'])
    unknown=row['heat_band'] is None
    if row['evidence'] not in ('robust','sensitive','partial','anchor_uncertain','title_conflict'):
        raise ValueError('unrecognized traffic evidence')
    if unknown!=(row['evidence'] not in ('robust','sensitive')):raise ValueError('heat evidence')
    if any(type(row[k])!=int or row[k]<=0 for k in ('page_id','rev','nbytes')):raise ValueError('identity or size')
    if type(row['visits'])!=int or row['visits']<0:raise ValueError('invalid visits')
    if not isinstance(ts,datetime) or ts.tzinfo is not None or ts>=CUTOFF:raise ValueError('need naive UTC before opening')
    # Do not pass the observed partial tally as the 60-day feature.
    args=ts,row['nbytes'],None if unknown else row['visits']
    if key!=bucket(*args,spec):raise ValueError('recorded and derived strata disagree')
    return key,args

def source(remote=False):
    m=json.loads(SOURCE.read_bytes())
    assert m['inputs']==bound() and m['code']==hashlib.sha256(REMOTE.encode()).hexdigest()
    if remote:
        actual=execute('gpu04',REMOTE,bound())
        assert actual==m['data']
    return m['data']

def calendar(spec):
    path=T/'results/calendar.csv'
    assert sha(path)==CALENDAR
    days=load('scopeDays72');window=load('scopeWindow60')['report'];delta=load('deltaDaily60')['report']
    with path.open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
    assert len(rows)==len({r['day_utc'] for r in rows})
    dates={r['day_utc']:r for r in rows}
    days_in_range=[(date.fromisoformat(spec['traffic_start'])+timedelta(days=i)).isoformat() for i in range(60)]
    assert days_in_range[-1]==spec['traffic_end_inclusive']
    assert window['days']==[k.replace('-','') for k in days_in_range]==list(delta['inputs']['days'])
    assert window['complete_calendar'] and days['ready_for_aggregation'] and not days['pending']
    processed=0;receipts={}
    for s,k in zip(days_in_range,window['days'],strict=True):
        entry=days['days'][k]
        assert entry['sha256']==window['day_hashes'][k] and entry['source']==delta['inputs']['days'][k]
        assert entry['scope']==window['inputs']['scope']
        logs=[f for host in ('gpu04','gpu05') if (f:=P/'logs'/f'{host}_daily_{k}.json').exists()]
        log,=logs
        ack=json.loads(log.read_bytes())
        assert ack['hashes']['phase2_20261225/partitions/views/'+k+'.parquet']==entry['source']
        meta={}
        for prefix in ('views','view_keys'):
            f=P/prefix/(k+'.json')
            assert sha(f)==ack['hashes']['phase2_20261225/partitions/'+prefix+'/'+k+'.json']
            meta[prefix]=json.loads(f.read_bytes())
        traffic=meta['views'];keys=meta['view_keys']
        assert traffic['input']==dates[s]['view_file'] and keys['day']==k
        assert traffic['sha256']==keys['input_sha256'] and not keys['repeated_keys'] and keys['rows']==traffic['rows']
        assert traffic['ready']==dates[s]['view_assumed_release_utc']<=spec['snapshot']
        assert (P/'views'/(k+'.parquet')).stat().st_size==traffic['bytes']
        processed+=traffic['rows']
        receipts[k]=sha(log)
    assert processed==delta['source_rows']
    return dict(input_sha256=CALENDAR,receipt_sha256=receipts,days=len(days_in_range),start=days_in_range[0],
                end=days_in_range[-1],observations=processed,release_is_assumed=True,
                measurement='Checked local metadata, file sizes and partition receipts. Reaggregated signed daily page totals on gpu04, not all raw view events.')

def gaps(spec):
    prior=load('candidate_inputs29')
    root=P/'tail3108'
    f=root/'candidate_inputs29.json.gz';assert sha(f)==prior['data_sha256']
    projection=load('tail_projection3108')['files']['review']
    path=D/projection['path'];assert sha(path)==projection['sha256']
    bound_files=load('tail_january3108')['inputs']
    parts=[f'private/jan_all/part{i:02}.parquet' for i in range(1,28)]
    for p in parts:assert sha(D/p)==bound_files[p]
    with db(threads=1,limit='350MB') as c:
        rows=c.execute("""select r.page_id,r.candidate_rev,if(r.rev=r.candidate_rev,r.ts,null),j.ts
        from read_parquet(?) r left join read_parquet(?) j on r.page_id=j.page_id and r.candidate_rev=j.rev
        where need='pending'""",[str(path),[str(D/p) for p in parts]]).fetchall()
    stamps={r[0]:r[1:] for r in rows}
    assert len(stamps)==len(rows)==195312
    raw=json.loads(gzip.decompress(f.read_bytes()))
    assert raw['columns']==prior['columns'] and raw['pins']==prior['pins']
    cells=Counter();sources=Counter();heat=Counter();prev=0
    for line in raw['rows']:
        p=dict(zip(raw['columns'],line,strict=True))
        assert p['page_id']>prev;prev=p['page_id']
        rev,t,j=stamps.pop(p['page_id']);assert rev==p['rev']
        original=[datetime.fromisoformat(v) for v in (p['event_ts'],p['review_ts']) if v]
        seen=original+[v for v in (t,j) if v]
        assert len(set(seen))==1
        k,x=features(p,seen[0],spec)
        if x[-1] is None:heat[sum(p['visits']>=v for v in spec['views'])]+=1
        cells[k]+=1
        sources['original_clock']+=int(bool(original))
        sources['xml']+=int(t is not None)
        sources['january_stub']+=int(j is not None)
        sources['multiple_clocks']+=int(len(seen)>1)
    assert not stamps
    return cells,dict(reconciled=sum(cells.values()),overlapping_source_counts=sources,
                      raw_visits_would_misclassify=heat,excluded_for_timestamp=0)


def old_review(remote,spec):
    assert sha(SOURCE)=='6b60dcaaf423ed5ca0b18c586b7ac39ac9a0984da41b8129f99d1342266cafa0'
    assert sha(EXTRA_FILE)=='413370a909fdc7df0fc6931607cc741c879783c4500b10d3598472951041086c'
    raw=json.loads(EXTRA_FILE.read_bytes())
    assert raw['inputs']==extra_bound() and raw['code']==hashlib.sha256(EXTRA.encode()).hexdigest()
    rows=raw['data']
    if remote:assert execute('gpu04',EXTRA,extra_bound())==rows
    assert len(rows)==len({x[0] for x in rows})==334
    refs=load('candidate_inputs29')['pins'];jan='population/jan22_31.parquet'
    f=P/'sample/jan22_31.parquet'
    assert sha(f)==refs[jan]
    fields={}
    parts=[str(P/f'jan_all/part{i:02}.parquet') for i in range(1,28)]
    with db(threads=1,limit='350MB') as c:
        c.execute("create temp table lookup as select unnest(?)::bigint as page_id,unnest(?)::bigint as rev",[[r[0] for r in rows],[r[1] for r in rows]])
        for k,path in [('stub',parts),('late',str(f))]:
            s=c.execute("select page_id,rev,ts,nbytes from lookup join read_parquet(?) using(page_id,rev)",[path]).fetchall()
            assert len(s)==len({r[0] for r in s})
            fields[k]={r[0]:r[1:] for r in s}
    checked=Counter()
    for pid,rev,age,n,b,route,cohort in rows:
        source=[m[pid] for m in fields.values() if pid in m]
        if not source:checked['no_direct_clock']+=1;continue
        dates={v[1] for v in source}
        if len(dates)!=1 or any(v[0]!=rev or (v[2] is not None and v[2]!=n) for v in source):
            checked['conflict']+=1;continue
        if (bucket(next(iter(dates)),n,None,spec))!=key_from_columns(age,b,None):
            checked['key_difference']+=1;continue
        checked['verified']+=1
        checked['metadata_size_observed']+=int(any(v[2] is not None for v in source))
    return dict(checked=checked,by_source={k:len(v) for k,v in fields.items()})


def scenario(cells,prior,target):
    if any(type(n)!=int or n<=0 for n in cells.values()):raise ValueError('nonpositive population')
    keyset=set(cells)|set(prior)
    q=design_preview(cells,target)
    diff={k:q.get(k,0)-prior.get(k,0) for k in keyset}
    assert sum(q.values())==sum(prior.values())==target
    total=sum(cells.values());unknown=[k for k in cells if k[2]==-1]
    return q,dict(population=total,unknown_population=sum(cells[k] for k in unknown),
                  unknown_seats=sum(q[k] for k in unknown),unknown_delta=sum(d for k,d in diff.items() if k[2]==-1),
                  occupied=len(cells),min_population=min(cells.values()),min_quota=min(q.values()),
                  target=target,initial_tiny=sum(target*v<total for v in cells.values()),
                  seats_moved=sum(max(v,0) for v in diff.values()),cells_changed=sum(v!=0 for v in diff.values()))

def apportion(doc,verified,gap_cells):
    cells={}
    for row in doc['cells']:
        k=key_from_columns(row['recency'],row['size_bin'],None if row['heat']==-1 else row['heat'])
        assert k not in cells
        cells[k]=row
    for data in verified['cells']:
        k=key_from_columns(data['recency'],data['size_bin'],None if data['heat']==-1 else data['heat'])
        assert data['population']==cells[k]['population']==data['prior_checked']+gap_cells[k]
        cells[k].update(data)
    assert len(cells)==len(verified['cells'])==75 and gap_cells.keys()<=cells.keys()
    original={k:r['population'] for k,r in cells.items()}
    op={k:r['design_preview'] for k,r in cells.items()}
    pool=original.copy()
    outputs={};q=op
    for name,remove in [('original',None),('source_redirects_separated','redirect'),
                        ('all_open_cases_hypothetically_outside','unresolved'),
                        ('all_open_and_flagged_hypothetically_outside','ordinary_with_event_difference')]:
        if remove:
            pool={k:v-cells[k][remove] for k,v in pool.items()}
            assert min(pool.values())>0
        q,outputs[name]=scenario(pool,q,GOAL)
        if remove is None:assert q==op
        for k,r in cells.items():
            r[name+'_count']=pool[k]
            r[name+'_seats']=q[k]
    # Every count is conditional on the fixed candidate frame. No real ID is selected.
    def group(keys):
        u=sum(cells[k]['unresolved'] for k in keys)
        d=sum(cells[k]['redirect'] for k in keys)
        tot=sum(cells[k]['population']-cells[k]['redirect'] for k in keys)
        return dict(remaining=tot,redirect=d,pending=u,pending_rate_pct=round(100*u/tot,7))
    a=group([k for k in cells if k[2]==-1]);b=group([k for k in cells if k[2]!=-1])
    sensitivity={key:sum(r[key] for r in cells.values()) for key in ('stricter_change','looser_change','sensitive')}
    sensitivity['both_change']=sensitivity['stricter_change']+sensitivity['looser_change']-sensitivity['sensitive']
    assert sensitivity['both_change']>=0
    group_summary=dict(unknown_heat=a,assigned_heat=b,
        unknown_to_assigned_relative_pending_rate=round(a['pending']*b['remaining']/(b['pending']*a['remaining']),6))
    details=[]
    for k,r in sorted(cells.items()):
        seats=r['source_redirects_separated_seats'];pop=r['source_redirects_separated_count']
        details.append(dict(recency=r['recency'],size_bin=r['size_bin'],heat=r['heat'],age_index=k[0],size_index=k[1],
            original=r['population'],source_redirects=r['redirect'],pending=r['unresolved'],
            ordinary_with_event_difference=r['ordinary_with_event_difference'],
            sensitivity=r['sensitive'],strict_title_change=r['stricter_change'],include_missing_id_change=r['looser_change'],
            original_seats=r['design_preview'],redirect_separated_population=pop,redirect_separated_seats=seats,
            conditional_probability=str(Fraction(seats,pop)),conditional_weight=str(Fraction(pop,seats)),
            pending_expected_if_retained=round(r['unresolved']*seats/pop,6),
            if_all_pending_outside_seats=r['all_open_cases_hypothetically_outside_seats'],
            if_all_pending_and_flagged_outside_seats=r['all_open_and_flagged_hypothetically_outside_seats']))
    return outputs,group_summary,sensitivity,details


def audit(remote):
    if not __debug__:raise RuntimeError('assertions required')
    for k,h in PINS.items():assert sha(R/(k+'.json'))==h,k
    for k,h in PROGRAMS.items():assert sha(D/k)==h,k
    spec=load('sampling_design')
    assert spec['age_days']==[1,7,30,90] and spec['bytes']==[4096,65536] and spec['views']==[1,60,600,6000]
    assert spec['target']==GOAL and spec['snapshot']=='2025-02-01T00:00:00Z'
    assert spec['site']=='enwiki' and spec['namespace']==0 and spec['unknown_visits']=='unknown'
    roles=load('opening_roles29')
    for n,kind in [('opening_roles29','hosts'),('queue_review29','hosts'),('opening_feb29','receipts')]:
        copies=load(n+'_storage')[kind]
        assert set(copies)=={'gpu04','gpu05'}
        for host,ack in copies.items():
            assert ack['receipt']['host']==host
            assert ack['receipt']['hashes'][f'phase2_20261225/{n}/{n}.json']==PINS[n]
    assert not roles['draw_allowed'] and not roles['membership_changed']
    assert sum(load('queue_review29')['groups'].values())==load('opening_feb29')['separate_review_population']==3869
    assert load('candidate_inputs29')['pins']['childguard3108/combined.parquet']==load('childguard3108')['report']['combined_sha256']==bound()['inputs']['childguard3108/combined.parquet']
    result=source(remote)
    baseline=result['counts']
    assert all(baseline[k]==6945523 for k in ('rows','pages','titles','revisions'))
    assert not any(v for k,v in baseline.items() if k not in ('rows','pages','titles','revisions'))
    assert result['external']['overlap_count']==0
    assert sum(r['pages'] for r in result['traffic'])==6945523
    assert all(not r[k] for r in result['traffic'] for k in r if k.endswith('difference'))
    prior,=[r for r in result['clock'] if r['body']=='text_checked']
    assert prior['rows']==6750211 and prior['matched']==6749877
    assert not any(prior[k] for k in ['future','age_mismatch','size_mismatch','bin_mismatch','source_review','ties'])
    cal=calendar(spec)
    gap_cells,recheck=gaps(spec)
    old=old_review(remote,spec)
    reconciled=prior['matched']+old['checked']['verified']+recheck['reconciled']
    scenarios,risks,changes,rows=apportion(roles,result,gap_cells)
    digest_input=io.StringIO(newline='')
    w=csv.DictWriter(digest_input,fieldnames=list(rows[0]),lineterminator='\n')
    w.writeheader();w.writerows(rows)
    contents=digest_input.getvalue().encode('utf-8-sig')
    details={k:v for k,v in result.items() if k!='cells'}
    assert sum(r['pages'] for r in details['heat'])==scenarios['original']['unknown_population']
    doc=dict(inputs=PINS,programs=PROGRAMS,script=sha(D/'sampling_ready29.py'),
             private_inputs={p.relative_to(D).as_posix():sha(p) for p in [SOURCE,EXTRA_FILE]},
             csv_sha256=hashlib.sha256(contents).hexdigest(),daily_receipts=cal,host_check=details,
             prior_clock_supplement=old,prior_uncovered=recheck,verified_recency=reconciled,
             missing_or_conflicting_recency=6945523-reconciled,
             sampling_key=dict(recency_order=AGES,byte_bin_adjustment=-1,heat_unknown_index=-1,
                 heat_unknown_sampler_argument=None,known_zero_visits_index=0),
             allocation_scenarios=scenarios,after_redirects=risks,heat_sensitivity=changes,
             separate_review_population=3869,draw_allowed=False,sample_drawn=False,integrated=False,
             published_quota=False,eligibility_changed=False,
             limitations=[
             'Fixed candidate list. No allocation for 3,869 outside cases. The two pending scenarios are arithmetic endpoints, not exclusion rules or bounds on individual rounded quotas.',
             'Known roles are a projection of source text and do not establish page survival. Current-day titles and cache behavior were not used to reassign strata.',
             'Recorded title, traffic observation interval and eligibility flags remain assumptions. Reaggregated day-level page totals for unchanged keys and the signed raw slice for changed keys.',
             'Only verified UTC revision timestamps can be supplied to the sampler. No placeholder for missing clocks. Heat-unassigned rows must pass None rather than their partial visit total.',
             'No sample can be released until final eligibility, role, all stratum margins, remaining evidence and uniqueness have been rechecked on the same frozen input.'])
    return contents,(json.dumps(doc,sort_keys=True,ensure_ascii=False,indent=2)+'\n').encode(),doc

def main():
    if sys.argv[1:] not in ([],['--check'],['--recheck-host']):raise ValueError('unknown arguments')
    contents,payload,doc=audit(sys.argv[1:]==['--recheck-host'])
    if not sys.argv[1:]:
        if CSV.exists() or OUT.exists():raise FileExistsError('use --check')
        with CSV.open('xb') as f:f.write(contents)
        with OUT.open('xb') as f:f.write(payload)
    assert OUT.read_bytes()==payload and CSV.read_bytes()==contents
    print(sha(OUT),doc['verified_recency'],doc['after_redirects'],doc['heat_sensitivity'])
if __name__=='__main__':main()
