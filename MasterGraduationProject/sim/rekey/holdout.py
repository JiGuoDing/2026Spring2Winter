"""New arrivals are generated before rewording. All generators write outside dataset/."""
from .runtime import *
import re,unicodedata
from dataset.v1_long_v12 import build_v1_long_v12 as g
from dataset.v1_long import build_v1_long as gen
SK=OUT/'skeleton'
def skeleton():
    SK.mkdir()
    tasks,docs,meta,tables=g.load_core_inputs()
    aliases=lines(V12_DIR/'paraphrases_2400.jsonl')
    texts={(a['task_id'],a['style_id']):a['query_text'] for a in aliases}
    bundles=read(V12_DIR/'shared_rag_bundles.json')
    ix=read(V12_DIR/'observed_retrieval_index.json')
    with patch.object(g,'V12_DIR',SK):
        _,tr,dt,obs,_,_=g.build_docs_version_chain_v12(docs,tasks,aliases,bundles,ix)
        assert digest(SK/'docs_v1_long.jsonl')==digest(V12_DIR/'docs_v1_long.jsonl')
        for i,s in enumerate(NEW):
            spec=dict(name=s,split='test',seed_tag=f'test_v12_{407+i}')
            req,upd,stat,audit=g.build_one_stream_and_updates(spec,tasks,meta,texts,ix,
                    read(V12_DIR/'truth_by_snapshot.json'),docs,bundles,tr,dt,obs)
            assert len(req)==15000 and len(upd)==200
            dump(SK/(s+'.json'),dict(spec=spec,stat=stat,audit=audit))

def norm(s):
    return re.sub(r'[\W_]','',unicodedata.normalize('NFKC',s).lower())
def phrase(t,i):
    window,body=t['question'].split('，',1)
    dt=window.split(' 期间')[0]
    start,end=dt.split(' 至 ')
    assert start==t['time_window']['start'][:10] and end==t['time_window']['end'][:10]
    assert all(d.replace('-','') in t['gold_sql'] for d in (start,end))
    main,_,filters=body.partition('统计口径：')
    main=main.removesuffix('，')+'。' if main.endswith('，') else main
    variants=[{'合计':'总计','记录数':'记录条数','按月统计':'逐月统计','关联':'联接','找出':'列出','涉及的':'涵盖的','共有多少天':'一共多少天','有多少笔':'共几笔','比例是多少':'占比为多少','比率是多少':'比率为多少','按月份排序':'按月份排列','从高到低排列':'降序排列','给出':'列出'},
              {'合计':'总和','记录数':'记录总数','关联':'连接','找出':'筛出','涉及的':'对应的','共有多少天':'共计几天','有多少笔':'共有几笔','比率是多少':'比率为多少','比例是多少':'比例为多少','给出':'展示','保留':'保留'}]
    for k,v in variants[i%2].items():main=main.replace(k,v)
    main=main.replace('的占比为多少','的比例是多少')
    if i%2:main=main.replace('是多少','为多少').replace('取值为多少','结果为多少')
    times=[f'查询区间为 {dt}，含首尾两日。',f'限定在 {dt} 内，',f'从 {start} 起到 {end} 止，',f'起止日期为 {dt}。',f'请使用 {dt} 的数据。',f'业务日期限定为 {dt}。']
    rule=('筛选要求为'+filters) if filters else ''
    if i%2:rule=rule.replace('筛选要求为','统计时采用以下条件，')
    j=i//2
    return [main+times[0]+rule,rule+times[1]+main,times[2]+main+rule,rule+main+times[3],
            times[4]+rule+main,times[5]+main+rule][j]
def prepare():
    DATA.mkdir(exist_ok=True)
    assert not any(DATA.iterdir())
    tasks,docs,meta,tables=g.load_core_inputs()
    aliases=lines(V12_DIR/'paraphrases_2400.jsonl')
    oldtexts={norm(x['query_text']) for x in aliases}|{norm(x['query_text']) for x in requests(val.VAL)}
    orig={x['task_id']:x for x in aliases if x['style_id']==0}
    new=[]
    seen=set()
    for t in tasks:
        q=t['task_id']
        assert q not in SQL or SQL[q].strip()==t['gold_sql'].strip()
        for i in range(12):
            text=phrase(t,i)
            assert norm(text) not in seen|oldtexts,(q,i,text)
            seen.add(norm(text))
            assert all(text.count(tok)==t['question'].count(tok) for tok in ['人民币','剔除作废行','状态码','去重','平均','最高','名次','分组','窗口函数','占全部','小数','高于'])
            assert sorted(re.findall('[a-zA-Z]+[0-9]*|[0-9]+',text))==sorted(re.findall('[a-zA-Z]+[0-9]*|[0-9]+',re.sub('（2024 年[^）]+）','',t['question'])))
            req=dict(meta[q],query_text=text,req_id=q,permission=t['permission'],snapshot={'index':'s0'})
            parsed=gen._slots_dict(req)
            new.append(dict(task_id=q,domain=meta[q]['domain'],style_id=i,style_split='holdout',
               paraphrase_id=f'{q}_h{i:02}',query_text=text,permission=t['permission'],slots=parsed,
               parser_diff=[k for k,v in orig[q]['slots'].items() if v!=parsed[k]]))
    assert len(seen)==2400
    g.io.write_jsonl(DATA/'paraphrases_2400.jsonl',new)
    table(DATA/'semantics.csv',[dict(task=t['task_id'],question=t['question'],sql=t['gold_sql'],permission=t['permission'],
          **{f'style{i}':phrase(t,i) for i in range(12)}) for t in tasks])
    with patch.object(gen,'V1_DIR',DATA):
        _,ix=gen.build_shared_bundles_and_observed_retrieval(docs,tables,new,tasks)
    for s in NEW:
        rows=lines(SK/'streams'/f'{s}.jsonl')
        lookup={(x['task_id'],x['style_id']):x['query_text'] for x in new}
        for r in rows:
            ev=r['eval_only']
            ev['style_split']='holdout'
            r['query_text']=lookup[ev['task_id'],ev['style_id']]
            obs=ix[r['query_text']+'||'+r['permission']]
            for k in ('observed_doc_ids','observed_rag_chunks','rag_bundle_ids'):
                r[k]=obs[k]
            assert all(gen.PERM_RANK[docs[d]['permission']]<=gen.PERM_RANK[r['permission']] for d in obs['observed_doc_ids'])
        g.io.write_jsonl(DATA/'streams'/f'{s}.jsonl',rows)
        g.io.write_jsonl(DATA/'updates'/f'{s}_updates.jsonl',lines(SK/'updates'/f'{s}_updates.jsonl'))
    print('aliases',len(new),len(ix),Counter(k for r in new for k in r['parser_diff']),flush=True)
def embed():
    be=gen.be
    texts=[x['query_text'] for x in lines(DATA/'paraphrases_2400.jsonl')]
    be.ensure_model_cache(be.CACHE_DIR,allow_download=False)
    enc,desc=be.build_encoder('auto',be.CACHE_DIR)
    mat,stats=be.embed_texts(texts,enc,be.CACHE_DIR,dim=512,batch_size=32,verbose=False)
    a=be.l2_normalize(mat).astype(np.float32)
    assert a.shape==(2400,512) and np.allclose(np.linalg.norm(a,axis=1),1) and stats['truncated']==0
    z=DATA/'query_embeddings_v1.npz'
    assert not z.exists()
    be.save_npz_deterministic(z,dict(query_texts=np.asarray(texts),embeddings=a,model=np.array(be.MODEL_ID),
        dim=np.array(512),normalized=np.array(be.NORMALIZE),pooling=np.array(be.POOLING)))
    dump(DATA/'embedding.json',dict(model=desc,stats=stats,sha=digest(z),files=stamps(be.CACHE_DIR.rglob('*'))))
if __name__=='__main__':
    for name in sys.argv[1:]:
        dict(skeleton=skeleton,prepare=prepare,embed=embed)[name]()
