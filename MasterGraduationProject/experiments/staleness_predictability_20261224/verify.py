"""Check archive integrity and independently reconstruct key counts. Compare the earlier binary flag."""
from .features import *
from .evaluate import summarize,interval,weights
import sys

def run(root):
    cfg=read(root/'locked.json');audit=read(root/'audit.json')
    assert digest(CHAPTER)==cfg['chapter'] and digest(root/'locked.json')==audit['lock']
    assert all(digest(HERE/k)==v for k,v in cfg['sources'].items())
    assert digest(HERE/'evaluate.py')==audit['evaluation']
    assert all(digest(ROOT/k)==v for k,v in audit['inputs'].items())
    prev='audit.json'
    for file,code,key in [('control_audit.json','controls.py','audit'),('within_audit.json','within.py','controls'),
                          ('rolling_audit.json','rolling.py','within')]:
        data=read(root/file)
        assert digest(HERE/code)==data['script'] and digest(root/prev)==data[key]
        assert all(digest(root/k)==v for k,v in data['outputs'].items())
        prev=file
    with (root/'streams.csv').open(encoding='utf-8-sig') as f:
        metrics={(r['sample'],r['feature']):r for r in csv.DictReader(f) if r['condition']=='primary'}
    report=[]
    for group,streams in STYLES.items():
        stats=[]
        for j,s in enumerate(streams):
            p,u,z=paths(s,'primary')
            q={v['req_id']:(ts(v['timestamp']),v['domain'],set(v['observed_doc_ids'])) for v in lines(p)}
            updates=[(ts(v['timestamp']),v['doc_id'],v['domain']) for v in lines(u)]
            assert len(updates)==200
            out=[]
            with gzip.open(z,'rt',encoding='utf-8-sig') as f:
                for i,v in enumerate(csv.DictReader(f)):
                    if v['kind']=='miss':continue
                    t,d,_=q[v['req_id']];old,_,docs=q[v['source']]
                    out.append([15000*j+i,int(v['stale']),sum(t-3600<a<=t for a,b,c in updates),
                                sum(old<a<=t and c==d for a,b,c in updates),
                                sum(old-21600<a<=old and b in docs for a,b,c in updates)])
            mat=np.array(out)
            for num,k in enumerate(['global_1h','since_domain','doc_6h'],start=2):
                x=mat[:,num];y=mat[:,1];r=metrics[s,k]
                v=summarize({},x,y,x>=cfg['cuts'][k])
                assert all(np.isclose(float(r[a]),v[a]) for a in ['high_n','high_bad','low_n','low_bad','auc','ap'])
            stats.append(mat)
        for s,mat in zip([*streams,'pooled'],[*stats,np.vstack(stats)]):
            pos,y,_,_,n=mat.T
            x=(n>0).astype(int)
            row=summarize(dict(group=group,sample=s),x,y,x==1)
            for size in cfg['blocks']:
                a=b=None
                if s=='pooled':a,b=interval(y,x==1,pos,size,weights(size,cfg))
                row[f'lo{size}']=a;row[f'hi{size}']=b
            report.append(row)
    table(root/'previous_flag.csv',report)
    save(root/'verified.json',dict(script=digest(Path(__file__)),rolling=digest(root/prev),
          previous_flag=digest(root/'previous_flag.csv'),chapter=digest(CHAPTER),inputs=len(audit['inputs']),
          hits=sum(r['N'] for r in report if r['sample']=='pooled'),verified=datetime.now().astimezone().isoformat()))
    print(read(root/'verified.json'))
if __name__=='__main__':
    if not __debug__ or not sys.argv[1].isidentifier():raise ValueError()
    run(HERE/sys.argv[1])
