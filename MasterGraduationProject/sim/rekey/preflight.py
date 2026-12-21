from .run import *
from .check import provenance,inputs
from .holdout import norm
def tests():
    base=signature('SELECT a FROM f WHERE b=?',[('int',1)])
    assert base and len(set([base,signature('SELECT a FROM f WHERE b=?',[('str','1')]),
        signature('SELECT a FROM f WHERE b=?',[('int',2)]),
        signature('SELECT a FROM g WHERE b=?',[('int',1)]),
        signature('SELECT a FROM f WHERE b=?',[('int',1)],source='other'),
        signature('SELECT a FROM f WHERE b=?',[('int',1)],tool='sql.read/2')]))==6
    assert not any([signature(''),signature('UPDATE f',readonly=False),signature('x',source=''),signature('x',[('int','1')])])
    pairs=lines(V12_DIR/'paraphrases_2400.jsonl')
    cat=Catalog(pairs)
    t=[x['query_text'] for x in pairs if x['task_id']=='q061']
    r=dict(query_text=t[0],permission='public',obj_types=['act'])
    k=cat(r,'s0')
    assert k and k==cat(dict(r,query_text=t[1]),'s0') and k!=cat(dict(r,permission='staff'),'s0') and k!=cat(r,'s1')
    assert all(cat(dict(r,**bad),'s0') is None for bad in [dict(permission=''),dict(query_text='missing')])
    assert len(set(map(signature,SQL.values())))==len(SQL)==140
    calls={x:('a','staff','s0') for x in 'abc'}
    truth={x:(x,'equal') for x in 'abc'}
    miss=('miss',1,'a')
    write=('write',2,'a',1,'k','staff','s0')
    hit=('hit',2,'b','a',2,1,'k','staff','s0')
    drop=('drop',2,'a',2,1,'capacity')
    stale=[miss,('miss',1,'c'),write,('refresh',2,'c',2,'k','staff','s0'),hit]
    provenance([miss,write,hit],calls,truth)
    negatives=[[miss,hit,write],[miss,write,drop,hit],[miss,('reject',2,'a'),hit],
               [miss,('invalidated',2,'a'),hit],stale,[miss,write,('hit',2,'b','a',3,1,'k','staff','s0')]]
    def reject(events,mapping):
        try:provenance(events,mapping,truth)
        except (AssertionError,KeyError):return
        raise AssertionError(events)
    for z in negatives:reject(z,calls)
    for alt in [('z','staff','s0'),('a','restricted','s0'),('a','staff','s1')]:
        reject([miss,write,hit],dict(calls,b=alt))
    assert len(list((V/'smoke').glob('*.pass')))==8
    a=[]
    for p in V.glob('exp1*.json'):
        e=read(p)['row']['environment']
        a.append(verify(p.with_suffix(''),val.VAL,e))
    assert len(a)==30 and all(x['hit']>0 for x in a)
    _,calls0,truth0=inputs(val.VAL)
    with gzip.open(V/'peak.events.gz','rt') as f:
        _,c=provenance(map(json.loads,f),calls0,truth0)
    assert c['capacity']==0
    return dict(negative_events=9,validation=a,unbounded=c)
def coverage():
    rows=[]
    for s in (*TEST_STREAMS,*NEW):
        req=requests(s)
        upd=lines(source(s)/'updates'/f'{s}_updates.jsonl')
        assert len(req)==15000 and len(upd)==200 and fc.parse_iso_ts(req[0]['timestamp'])==0
        assert 171000<fc.parse_iso_ts(req[-1]['timestamp'])<=172800
        inputs(s)
        for e in ENV:
            svc=service(s,e)
            for r in req:
                for k in ('rag','sql') if 'act' in r['obj_types'] else ('rag',):
                    assert svc.sample(r,k)[0]>0
        q=Counter(x['eval_only']['task_id'] for x in req)
        rows.append(dict(stream=s,tasks=len(q),requests=len(req),top10=sum(v for _,v in q.most_common(10)),
                         sibling=sum(x['eval_only']['is_hard_negative_sibling'] for x in req),
                         texts=len({r['query_text'] for r in req}),styles=len({(r['eval_only']['task_id'],r['query_text']) for r in req})-len(q),
                         notifications=len(upd),delayed=sum(u['eval_only']['notification_delay_s']>0 for u in upd),
                         **Counter(x['permission'] for x in req)))
    meta=read(DATA/'embedding.json')
    assert meta['files']['dataset/embeddings/cache/Xenova--bge-small-zh-v1.5/onnx/model.onnx']==read(V12_DIR/'query_embeddings_v1.meta.json')['model']['onnx_sha256']
    return rows
if __name__=='__main__':
    checks=tests()
    rows=coverage()
    print(rows,flush=True)
    dump(OUT/'calls.json',{signature(v):['result/v2','sql.read/1','business/v12',v,[]] for v in SQL.values()})
    with (OUT/'patch.diff').open('x',encoding='utf8') as f:f.write(DR+DB+DC)
    table(OUT/'streams.csv',rows)
    dump(OUT/'preflight.json',dict(passed=True,checks=checks,coverage=rows))
