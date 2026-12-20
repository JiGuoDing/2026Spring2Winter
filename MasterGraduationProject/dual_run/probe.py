"""Test serving configuration and field domains before the paired diagnostic."""
import sys
import time
from pathlib import Path
from urllib import request
from . import candidate,isolated,model,protocol
from .dependencies import Gate
from .runtime import Client,Engine,save,read

def check(root):
    c,docs,changes,events=candidate.load(root/'candidate')
    schema=root/'schema'
    schema.mkdir(exist_ok=True)
    for mode in ('light','scale'):
        api=isolated.connect(root,schema,mode)
        try:
            tables=sorted(events['E18']['online_visible']['target_version_catalog']['tables'])
            s=api.request('schema',tables=tables)
            assert set(s['public_enums']['currency_code'])=={'CNY','USD','EUR','HKD'}
            assert 'pending' in s['status_by_table']['fact_contracts']
            save(schema/(mode+'.json'),s)
        finally:
            api.close()
    assert read(schema/'light.json')==read(schema/'scale.json')
    for _ in range(180):
        if model.profile(root).exists():
            break
        time.sleep(5)
    client=Client(root)
    req=request.Request(client.base[:-3]+'/health',headers={'Authorization':'Bearer '+client.key})
    with request.urlopen(req,timeout=15) as response:
        assert response.status==200
    for flag in [False,True]:
        client.thinking=flag
        client.chat(messages=[dict(role='user',content='17*23，只给数字。')],max_tokens=1536)
        assert client.turns[-1]['thought_present']==flag
    save(root/'health.json',[{k:v for k,v in t.items() if k!='choice'} for t in client.turns])
    folder=root/f'rank{client.output_limit}'
    folder.mkdir(exist_ok=True)
    api=isolated.connect(root,folder,'scale')
    try:
        ex=Engine(contract=c,docs_v0=docs,docs_by_eid=changes,retriever=api,llm_client=client)
        ex.gate_factory=Gate
        for flag in [False,True]:
            client.thinking=flag
            r=protocol.one_event(ex,events['E11'],'Full-Reexec')
            save(folder/f'{flag}.json',r)
            t=r['target']
            print(flag,r['steps'],len(t['sql_results']),len(t['rag_results']),
                  [(i['generated'],i['choice']['finish_reason'],i['thought_present']) for i in t['timing']['inference']],flush=True)
        save(folder/'server.json',isolated.verify(root,'scale',api.calls))
    finally:
        api.close()

if __name__=='__main__':
    check(Path(sys.argv[1]))
