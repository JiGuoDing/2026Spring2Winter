"""Extract the comparable prior receipts and challenge the new gate offline."""
import hashlib
import json
from pathlib import Path
import sys
from zipfile import ZipFile
from . import candidate
from .policy_guard import PolicyGate
from .runtime import ROOT,read,digest,save


def model_calls(t):
    return [[(c['function']['name'],json.loads(c['function']['arguments']))
            for c in step['choice']['message'].get('tool_calls') or []]for step in t['timing']['inference']]


def challenge(visible,t):
    gate=PolicyGate(visible,{})
    found={}
    sql={}
    for batch in model_calls(t):
        gate.before_turn(found,sql)
        for name,args in batch:
            if gate.defer(name,args):
                continue
            key=args['step_id']
            if name=='rag_search':
                found[key]=t['rag_results'][key]
            elif name=='sql_query':
                sql[key]=t['sql_results'][key]
        if not batch:
            gate.final_feedback(found,sql)
        if gate.policy['feedback']:
            break
    return gate.policy


def verify(root,export=False):
    baseline=read(root/'policy_plan.json')['parent']
    folder=ROOT/'docs/operations'/baseline['batch']
    checks=(folder/'SHA256SUMS.txt').read_text('utf-8-sig').splitlines()
    for row in checks:
        h,name=row.split('  ',1)
        assert candidate.sha(folder/name)==h
    assert len(checks)==141 and candidate.sha(folder/'evidence.zip')==baseline['archive']
    source=ROOT/'docs/operations'/root.name
    out=[]
    failed=[]
    with ZipFile(folder/'evidence.zip')as z:
        for event,kind in [('E06','autonomous'),('E16','targeted'),('E18','autonomous')]:
            base=f'smoke-{kind}-scale/{event}_r1/'
            ref=z.read(base+'accepted.json')
            accepted=json.loads(ref)
            data=json.loads(z.read(base+accepted['file']))
            assert digest(data)==accepted['digest']
            v=json.loads(z.read(f'candidate/events/{event}.json'))['online_visible']
            assert v==read(root/f'normal/candidate/events/{event}.json')['online_visible']
            for r in data['rows']:
                assert r['steps']==(event=='E18')
                t=r['target']
                old=dict(event=event,arm=r['arm'],kind=kind,steps=r['steps'],calls=r['calls'],
                    receipt=hashlib.sha256(ref).hexdigest(),model_ms=t['timing']['model_client_ms'],
                    wall=r['wall'],turns=len(t['timing']['inference']),score=t['score'],
                    sql=[x['args']['sql']for x in t['trace']if x['kind']=='sql'],
                    docs={k:[[d['doc_id'],d['version']]for d in obj['items']if d['source']=='current']
                          for k,obj in t['rag_results'].items()},
                    sequence=[[name for name,_ in b]for b in model_calls(t)])
                out.append(old)
                if not r['steps']:
                    failed.append(dict(arm=r['arm'],code=event,checks=challenge(v,t)))
    assert len(failed)==8 and len(out)==12
    if export:
        before=read(source/'before.json')
        assert before==[{k:r[k]for k in before[0]}for r in out[:8]]
        assert read(source/'replayed_failures.json')==failed
        dest=root/'history'
        dest.mkdir(exist_ok=False)
        save(dest/'prior.json',out)
        save(dest/'replay.json',failed)
    else:
        assert read(root/'history/prior.json')==out and read(root/'history/replay.json')==failed
    print(len(checks),'verified files,',len(failed),'reproduced failures')


if __name__=='__main__':
    assert __debug__
    verify(Path(sys.argv[1]),'--export' in sys.argv)
