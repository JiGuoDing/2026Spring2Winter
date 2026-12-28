"""Independent totals, source integrity, deduplication and trace checks."""
from .replay import *
from .summarize import load
import csv
from collections import Counter

def verify(root,records,tables):
    lock=f.read(root/'inputs.json')
    assert lock['chapter']==f.digest(f.CHAPTER)
    assert lock['script']==f.digest(HERE/'replay.py')
    def rows(p):
        with p.open(encoding='utf-8-sig') as h:return list(csv.DictReader(h))
    jobs=rows(root/'verified.csv')
    assert Counter((x['stream'],int(x['seed'])) for x in jobs)==Counter([(f.VAL,0),*TASKS])
    v=root/'0/exp1_normal_grid_2'
    val=list(r.readcsv(v.with_suffix('.csv.gz')))
    assert len(val)==7199 and sum(int(x['unsafe']) for x in val)==66
    assert sum(x['kind']!='miss' for x in val)==4089
    for ext in EXTS:
        f.verify((r.V/v.name).with_suffix(ext))
        assert sha(v.with_suffix(ext))==sha((r.V/v.name).with_suffix(ext))
    counts=rows(records/'counts.csv')
    assert len(counts)==66
    visits={(x['stream'],int(x['seed']),x['scope']):x for x in rows(tables/'visits_stream.csv')
        if x['band']==x['target']=='all'}
    funnels={(x['stream'],int(x['seed']),x['band']):x for x in rows(tables/'funnel_stream.csv')}
    for job in counts:
        s=job['stream'];seed=int(job['seed'])
        _,_,p=sched.locate(root,s,seed,'primary')
        obs=f.read(p.with_suffix('.verified'))
        assert obs['hits']==int(job['safe'])+int(job['unsafe'])
        assert int(job['unsafe'])==int(job['stale'])
        pairs=load(records,s,seed,'pairs')
        chain=load(records,s,seed,'chains')
        assert len(chain)==int(job['chains']) and len(pairs)==int(job['pairs'])
        for k in ['main','extension','all']:
            x=funnels[s,seed,k]
            assert int(x['recomputed'])==sum(z['band']==k or k=='all' for z in pairs)
            assert int(x['recomputed'])==sum(int(x[a]) for a in ['valid','stale','conflict','both'])
            assert int(x['comparable'])==sum(int(x[a]) for a in ['both_call','only_B_call','only_A_call','both_cache'])
        by={x['B']:x for x in pairs}
        assert len(by)==len(pairs)
        later={}
        for x in chain:
            ab=by[x['B']]
            assert x['A']==ab['A'] and float(x['later_s'])>=float(ab['finish_s'])
            if x['scope'] in ('capacity','resident'):
                assert ab['share']=='1' and x['B']==x['source'] and ab['label']=='valid'
                if x['scope']=='capacity':assert ab['lossA']=='capacity'
            else:assert x['source']==ab['A']
            key=(x['source'],x['decision'],x['label'],x['target'])
            assert later.setdefault(x['C'],key)==key
        for tier in ['strict','broad']:
            seen=set()
            for scope,step in [('local','A'),('resident','AB'),('capacity','all')]:
                for x in chain:
                    if x['scope']!=scope:continue
                    a=by[x['B']]
                    if tier=='strict' and (a['sqlA']!='call' or a['sqlB']!='call' or a['label']!='valid'
                        or '0' in (x['third'],x['scope_match'],x['later_sql'])):continue
                    seen.add(x['C'])
                line=visits[s,seed,tier+'_'+step]
                assert len(seen)==int(line['seen'])
                assert sum(later[c][1:3]==('miss','valid') for c in seen)==int(line['relax'])
                assert sum(later[c][1:3]==('miss','stale') for c in seen)==int(line['rejected_stale'])
    out=dict(validation_safe=4023,validation_unsafe=66,replays=len(jobs),checked_request_rows=sum(int(x['requests']) for x in jobs),
          compared_logs=len(jobs)*len(EXTS),chapter=lock['chapter'],finished=r.fc.now(),
          source_check='PASS',deduplication_check='PASS',task_count=len(TASKS))
    print(out)
    f.save(tables/'audit.json',out)
    with (tables/'SHA256SUMS').open('x',encoding='utf8') as h:
        for folder in (HERE,root,records,tables):
            for p in sorted(folder.glob('*.py') if folder==HERE else folder.rglob('*')):
                if p.is_file() and p.name!='SHA256SUMS':
                    h.write(f'{f.digest(p)}  {p.relative_to(HERE).as_posix()}\n')

if __name__=='__main__':verify(*(HERE/k for k in sys.argv[1:]))
