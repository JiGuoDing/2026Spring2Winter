"""Challenge the new gate with unedited, archived model calls and delivered tool outputs."""
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile
import json
import sys
from . import candidate
from .answer_guard import AnswerGate
from .policy_history import model_calls
from .runtime import ROOT,read,digest,save


def historical(root):
    folder=ROOT/'docs/operations'/root.name
    assert candidate.sha(folder/'evidence.zip')==read(root/'scope.json')['source']
    checks=(folder/'SHA256SUMS.txt').read_text('utf8').splitlines()
    assert all(candidate.sha(folder/n)==h for h,n in (s.split('  ',1)for s in checks))
    with ZipFile(folder/'evidence.zip')as z:
        for profile in ('normal','heavy'):
            for e in read(root/'scope.json')[profile]:
                prefix=f'{profile}/smoke-autonomous-scale/{e}_r1/'
                ref=json.loads(z.read(prefix+'accepted.json'))
                data=json.loads(z.read(prefix+ref['file']))
                assert digest(data)==ref['digest']
                for r in data['rows']:
                    yield profile,r


def replay(online,t):
    client=SimpleNamespace(turns=[])
    gate=AnswerGate(online,{},client)
    rag={}
    sql={}
    for turn,batch in zip(t['timing']['inference'],model_calls(t),strict=True):
        gate.before_turn(rag,sql)
        client.turns.append(turn)
        for name,args in batch:
            assert not gate.defer(name,args)
            key=args['step_id']
            if name=='rag_search':
                rag[key]=t['rag_results'][key]
            else:
                sql[key]=t['sql_results'][key]
        if not batch:
            gate.final_feedback(rag,sql)
    assert gate.checks and gate.checks[-1]['draft']==digest(t['answer_text'])
    return gate.checks[-1]


def check(root):
    rows=[]
    for profile,r in historical(root):
        e=r['event']
        ev=read(root/profile/f'candidate/events/{e}.json')
        proof=replay(ev['online_visible'],r['target'])
        errors=''.join(proof['issues'])
        if e=='E16':
            assert '单币种' in errors and '明细核对' in errors and '另查' in errors
        else:
            assert not errors,(profile,e,errors)
        rows.append(dict(profile=profile,event=e,method=r['arm'],**proof))
    return rows


if __name__=='__main__':
    root=Path(sys.argv[1])
    assert __debug__ and not (root/'replay.json').exists()
    data=check(root)
    print(len(data),'old drafts',sum(bool(x['issues']) for x in data),'detected')
    save(root/'replay.json',data)
