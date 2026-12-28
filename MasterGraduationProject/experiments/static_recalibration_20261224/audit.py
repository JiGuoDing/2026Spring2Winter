"""Recompute eligibility, task and version labels for every validation candidate."""
from .evaluate import *
from sim import audit_safe_reuse as audit

def run(root,margin,out):
    cut=audit.timestamp('2024-05-15T00:00:00Z')+r.val.CUT
    data,version=audit.inputs(VAL,cut)
    weights=dict(r.val.DAILY)
    b=r.bundle(VAL)
    summaries=[]
    for path in sorted((root/'validation').glob('*.json'))+sorted((margin/'validation').glob('*.json')):
        rec=r.read(path)['row']
        trace=r.readcsv(path.with_suffix('.csv.gz'))
        assert list(data)==[x['req_id'] for x in trace]
        if rec['strategy']!='control':
            _,time,m,u=rec['strategy'].split('_')
            params=[int(k)/10000 for k in (time,m,u)]
            assert params[0]==rec['budget']
            verify_static(b,VAL,trace,params)
        bad=stale=mismatch=hits=0
        missed=set()
        for x in trace:
            if x['kind']=='miss':
                missed.add(x['req_id'])
                continue
            assert x['source'] in missed
            a=data[x['source']];z=data[x['req_id']]
            matches=a['eval_only']['task_id']==z['eval_only']['task_id']
            fresh=all(version(doc,z['ts'])==v for doc,v in a['versions'].items())
            assert z['domain']==a['domain'] and z['snapshot']==a['snapshot'] and z['ts']<a['invalid_at']
            assert audit.PERMISSIONS[z['permission']]>=audit.PERMISSIONS[a['permission']]
            score=(z['ts']-a['ts'])*weights[a['domain']]/86400+(z['notices']-a['notices'])
            assert score<=2*rec['budget']+1e-10
            assert bool(int(x['unsafe']))==(not matches or not fresh) and int(x['stale'])==int(not fresh)
            bad+=not(matches and fresh);hits+=1
            stale+=not fresh;mismatch+=not matches
        assert hits-bad==rec['safe'] and bad==rec['unsafe_reuses'] and stale==rec['stale']
        summaries.append(dict(file=path.relative_to(HERE).as_posix(),safe=hits-bad,unsafe=bad,stale=stale,mismatch=mismatch))
    for folder in (root,margin):
        lock=check_sources(folder)
        assert r.fc.manifest(folder)==(folder/'SHA256SUMS').read_text(encoding='utf8')
        cap=r.read(folder/'protocol.json')['validation_cap']
        assert all(lock[e]['unsafe_reuses']<=cap for e in r.ENV)
        for e in r.ENV:
            assert len([x for x in r.readcsv(folder/'paired.csv') if x['env']==e and x['reference']=='on' and x['sample'].startswith('v1')])==6
        print(folder.name,lock['params'],cap)
    assert r.digest(CHAPTER)==r.read(root/'protocol.json')['chapter']
    r.table(out,summaries)
    print(len(summaries),'validation traces verified')
if __name__=='__main__':run(*(HERE/x for x in sys.argv[1:]))
