"""Read-only checks of the sixth draft, its sources, archive and numerical comparisons."""
import csv, collections, hashlib, json, re, subprocess, zipfile
from pathlib import Path
from xml.etree import ElementTree
assert __debug__
H=Path(__file__).resolve().parent
root=H.parents[2]
chapter=root/'thesis/ch1'
new=chapter/'第一章_改后初稿_第六版.md'
old=chapter/'第一章_改后初稿_第五版.md'
s=new.read_text('utf8')
data=json.loads((H/'chart-data.json').read_bytes())
def sha(b):return hashlib.sha256(b).hexdigest()
def read(p):
    with p.open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def f(r,k):return float(r[k])
def drop(a,b,k='mean_ms'):return round(100*(1-f(a,k)/f(b,k)),2)
def checknum(value):
    assert value in s,value
before=json.loads((H/'history/before-v6.json').read_bytes())
entries={'README.md','design/current/README.md'}
with zipfile.ZipFile(H/'history/before-v6.zip') as z:
    assert set(z.namelist())==before.keys() and len(before)==30
    for k,h in before.items():
        assert sha(z.read(k))==h,k
        if k not in entries:assert sha((root/k).read_bytes())==h,k
for k,h in data['sha256'].items():assert sha((root/k).read_bytes())==h,k
for path in [new,*sorted(H.glob('*.md')),*(root/k for k in entries)]:
    for target in re.findall(r'\]\(([^)]+)\)',path.read_text('utf8')):
        if not target.startswith(('https://','http://','#')):
            assert (path.parent/target.split('#')[0]).exists(),(path,target)
for i in range(1,9):
    stem='fig1-1-risk' if i==1 else f'fig1-{i}'
    p=chapter/f'figures/v6/{stem}'
    assert ElementTree.parse(p.with_suffix('.svg')).getroot().tag.endswith('svg')
    assert p.with_suffix('.png').read_bytes().startswith(b'\x89PNG')
    assert p.with_suffix('.pdf').read_bytes().startswith(b'%PDF')
    assert s.count(f'figures/v6/{stem}.svg')==1
    assert re.search(fr'图 1-{i}(?!\d)',s)
for k,t in data['tables'].items():
    assert s.count(t)==1 and s.count('**表 1-'+k+'　')==1,k
assert re.findall(r'\\tag\{1-(\d+)\}',s)==list('123456789')
assert re.findall(r'算法 1-(\d)　',s)==list('123')
assert re.findall(r'^## 1\.(\d) ',s,re.M)==list('012345')
assert set(re.findall(r'\[\^([^]]+)\]',s))==set(re.findall(r'^\[\^([^]]+)\]:',s,re.M))
assert all(s.count('[^'+x+']')==2 for x in re.findall(r'^\[\^([^]]+)\]:',s,re.M))
assert not any(t in s for t in ['@@','%%','TODO','已核实可沿用','待补'])
doc=json.loads(subprocess.check_output(['pandoc',str(new),'-t','json','--fail-if-warnings']))
counts=collections.Counter(x['t'] for x in doc['blocks'])
assert [counts[k] for k in ('Figure','Table','CodeBlock')]==[8,7,3]
assert re.findall(r'^\*\*表 1-(\d+)　',s,re.M)==list('1234567')
# The motivation review froze the *previous* manuscript as one of its inputs.
evidence=root/'exp_motivation/review_20261222/evidence'
with zipfile.ZipFile(H/'history/before-section-1.1.zip') as z:
    k=new.relative_to(root).as_posix()
    snapshot=z.read(k)
    assert sha(snapshot)==json.loads((evidence/'inputs.json').read_bytes())['files'][k]
    for line in z.read((H/'SHA256SUMS.txt').relative_to(root).as_posix()).decode().splitlines():
        digest,path=line.split('  ',1)
        assert sha(z.read(path) if path in z.namelist() else (root/path).read_bytes())==digest,path
    previous=snapshot.decode('utf8')
    assert previous.split('## 1.1 ')[0]==s.split('## 1.1 ')[0]
    assert re.sub(r'表 1-(\d+)',lambda m:'表 1-'+str(int(m[1])+1),previous.split('## 1.2 ')[1])==s.split('## 1.2 ')[1]
for k,digest in json.loads((evidence/'manifest.json').read_bytes())['hashes'].items():
    assert sha((root/k).read_bytes())==digest,k
section=s.split('## 1.1 ')[1].split('## 1.2 ')[0]
def ratio(n,d):
    assert f'{100*int(n)/int(d):.2f}%' in section
for r in read(evidence/'totals.csv'):
    if r['method']=='v4_exact_only' and r['env']=='normal':
        ratio(r['any'],r['miss'])
        ratio(r['act'],r['act_eligible'])
        assert f"{int(r['miss']):,}" in section
for r in data['figures']['1']:
    assert f"{100*int(r['unsafe'])/int(r['total']):.2f}" in section
assert [r['rule'] for r in data['figures']['1']]==['similarity','subject_ok','visible']
cap=read(evidence/'capacity.csv')[0]
ratio(cap['cover_evict'],cap['evict'])
update=next(r for r in read(evidence/'updates.csv') if r['period']=='all')
ratio(update['unchanged'],update['total'])
assert sum('DisplayMath' in str(x) for x in doc['blocks'])==9
A=root/'sim/results/v5_tool_formal_20261221'
B=root/'sim/results/v5_exp2_combined_20261221_r2'
C=root/'docs/operations/exp3_formal_20261220_1553/tables'
def review(p):return p.with_name(p.name+'_review')
protocol=json.loads((B/'protocol.json').read_bytes())
design=(H/'实验设计.md').read_text('utf8')
for t in protocol['capacity'].values():
    q=t['fixed_pool_quotas_bytes']
    assert sum(q.values())==t['budget_bytes']
    assert ' | '.join(f'{n:,}' for n in [t['budget_bytes'],*[q[k] for k in ('resp','plan','act','rag')]]) in design
assert len(protocol['jobs'])==216 and len(protocol['repeats'])==4
assert len([k for k in protocol['lock']['files'] if k.startswith('thesis/')])==17
for p,want in [(A,63),(B,216)]:
    agg=collections.defaultdict(list)
    for row in read(p/'summary.csv'):
        if p==A and row['case']!='gate':continue
        agg[row['env'],row['case'],row['method']].append(row)
    assert len(agg)*3==want
    metrics={(r['env'],r['case'],r['method']):r for r in read(review(p)/'stats/metrics.csv') if r['stream']=='all'}
    for key,rows in agg.items():
        assert len(rows)==len(set(r['stream'] for r in rows))==3
        t=metrics[key]
        assert sum(int(r['n']) for r in rows)==int(t['n'])==45000
        assert abs(sum(f(r,'mean_ms') for r in rows)/3-f(t,'mean_ms'))<1e-6
        for m in ('safe','unsafe','sql','rag','plan','resp'):
            assert sum(int(r['unsafe_reuses' if m=='unsafe' else m]) for r in rows)==int(t[m]),(key,m)
    if p==A:a=metrics
    else:b=metrics
fb=collections.Counter()
for p in (A/'runs').rglob('*__normal__gate__adaptive.json'):
    fb.update(json.loads(p.read_bytes())['simulator']['lightweight_feedback'])
assert [fb[k] for k in ('resp_sem_hits','judgable_count','inconsistent_count','flips_reject_to_allow','flips_allow_to_reject')]==[21690,17983,0,1020,0]
for x in ['21,690','17,983','1,020','3,633','339','1,534','679','224']:checknum(x)
main='unified_gdsf_combined'
lru='unified_lru_v5'
prev='unified_gdsf_avoided'
for i,env in enumerate(['normal','heavy']):
    t=a[env,'gate','adaptive'];r=a[env,'gate','v5_lightweight_feedback']
    assert (int(t['safe'])-int(r['safe']),int(t['unsafe'])-int(r['unsafe']))==(3633,-339)
    assert drop(t,r)==[20.27,20.24][i]
    checknum(f'{drop(t,r):.2f}%')
    v=b[env,'main',main]
    for ref,delta,unsafe in [(lru,[8.84,7.57],[28,18]),(prev,[8.44,7.90],[6,3]),('fixed_gdsf_combined',[18.64,17.68],[18,11])]:
        h=b[env,'main',ref]
        assert drop(v,h)==delta[i] and int(v['unsafe'])-int(h['unsafe'])==unsafe[i]
        checknum(f'{delta[i]:.2f}%')
    assert int(b[env,'main',prev]['rag'])-int(v['rag'])==[3087,3117][i]
    assert int(b[env,'main','priority']['unsafe'])-int(v['unsafe'])==[31,38][i]
    assert drop(b[env,'main','unified_gdsf_shared'],b[env,'main','fixed_gdsf_combined'])==[13.72,13.08][i]
    for r in read(review(B)/'sensitivity/paired.csv'):
        if (r['env'],r['case'],r['stream'],r['reference'])==(env,'main','all',lru):
            assert int(r['retained'])==44057 and round(f(r,'paired_pct'),2)==[8.63,7.38][i]
for method,ds,du in [('fixed60',1534,-7),('fixed120',-679,-224)]:
    h=a['normal','gate',method];u=a['normal','gate','adaptive']
    assert (int(u['safe'])-int(h['safe']),int(u['unsafe'])-int(h['unsafe']))==(ds,du)
streams={(r['env'],r['case'],r['stream'],r['method']):r for r in read(B/'summary.csv')}
keys=[k[:3] for k in streams if k[3]==main]
assert len(keys)==18 and all(f(streams[*k,main],'mean_ms')<f(streams[*k,m],'mean_ms') for k in keys for m in [lru,prev])
assert sum(f(streams[*k,main],'p95_ms')<f(streams[*k,lru],'p95_ms') for k in keys)==16
delivery=read(C/'deliveries.csv')
assert len(delivery)==704 and sum(r['role']=='target' for r in delivery)==640
events=collections.defaultdict(list)
for r in delivery:
    if r['phase']=='autonomous':events[r['event']].append(r)
assert len(events)==18 and all(len(z)==16 for z in events.values())
common=sorted(k for k,z in events.items() if all(r['dual']=='True' for r in z))
assert common==data['common'] and len(common)==13
for row in read(C/'groups.csv'):
    if row['phase']=='short':assert (row['n'],row['calls'],row['dual'])==('16','68','12')
    if row['phase']=='autonomous':assert (row['steps'],row['dual'],row['model_turns'])==('72','52','216')
comp={(r['phase'],r['baseline'],r['subset']):r for r in read(C/'comparisons.csv')}
for phase,scope,expected in [('controlled','all_runs',22.22),('autonomous','all_runs',19.35),('autonomous','four_all_rounds',18.60)]:
    row=comp[phase,'DepGraph-Strong',scope]
    assert round(100*f(row,'calls_fraction'),2)==expected
    checknum(f'{expected:.2f}%')
assert [round(f(row,k)*100,2) for k in ['backend_ms_fraction','wall_ms_fraction']]==[21.02,2.88]
assert round(100*f(comp['autonomous','Full-Reexec','four_all_rounds'],'inclusive_ms_fraction'),2)==-8.87
assert abs(data['figures']['8'][-1]['model_ms']/data['figures']['8'][-1]['wall_ms']-.8684)<.00005
for k in ['21.02%','2.88%','86.84%','8.87%']:checknum(k)
seal=H/'SHA256SUMS.txt'
if seal.exists():
    for line in seal.read_text('utf8').splitlines():
        h,k=line.split('  ',1)
        assert sha((root/k).read_bytes())==h,k
print('PASS archived drafts, motivation review, local links; 8 figures / 7 tables / 3 algorithms / 9 equations')
print('PASS 63 + 216 runs; 18 capacity pairs; 640 trials / 704 deliveries / 13 shared events')
print('Draft characters:',len(old.read_text('utf8')),len(s),'Manifest verified:',seal.exists())
