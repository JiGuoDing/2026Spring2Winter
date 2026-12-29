"""Only after the worker exits, join reference answers to the private run log."""
from rules import *
from extract import sha,ROOT
import sys,csv,statistics
from collections import defaultdict
def load(p):return json.loads(p.read_text(encoding='utf8'))
def stats(v):
    if not v:return None
    return dict(count=len(v),min=min(v),median=statistics.median(v),max=max(v),sum=sum(v))
def score(dst,folder,out):
    ref={m:load(dst/f'ref{m}.json') for m in POINTS}
    for a in ref.values():a['one']=a['markers'][:1]
    channels=load(folder/'channels.json');batch=load(folder/'batches.json')
    req=[x for t in STARTS for x in load(folder/f'trace{t}.json')]
    assert len(req)==len(set(x['id'] for x in req))
    pub={x['m']:x['published'] for c in channels for x in c['events']}
    notices=[n for c in channels for n in c['notes']]
    results=defaultdict(Counter);grades=[];pairs=defaultdict(set)
    for r in req:
        p=r['policy'];m=r['m'];task=r['task'];tag=r['tag']
        assert max(k for k,v in pub.items() if v<=r['arrival'])==m
        assert r['arrival']<=r['decision']<=r['delivered']
        assert r.get('read_snapshot',m)==m
        if tag=='crossing':
            assert r['arrival']<pub[m+30]<r['delivered']
            if 'read_start' in r:assert pub[m+30]<r['read_start']
        if tag=='post_publish':
            prior=next(u for u in req if u['start']==r['start'] and u['lang']==r['lang'] and u['policy']==p and u['tag']=='crossing')
            assert prior['arrival']<r['arrival']<prior['delivered']<=r['decision']
        pairs[(m,tag,r['lang'],r['user'],r['question'])].add(p)
        denied=task=='private' and r['tenant']=='B'
        gold='DENIED' if denied else ref[m][task]
        answer=r.get('answer')
        correct=answer==gold
        # Secondary diagnostic only. Do not infer field semantics from key names.
        four=task=='scope' and r.get('tool')=='scope'
        values=list(answer.values()) if isinstance(answer,dict) else answer
        numbers=four and values==gold
        cause='ok'
        if not correct:
            if 'failed' in r:cause='execution_error'
            elif r.get('tool')!=task:cause='wrong_tool'
            elif numbers:cause='shape_only'
            else:cause='value_or_table'
        origin='none'
        if r['hit']:
            oldgold=ref[r['source']][task]
            origin=('invalid_at_fill' if answer!=oldgold else ('stale' if not correct else 'correct'))
        cross='old' in r and r['old']!=m
        same=False
        if 'candidate' in r:
            prior=req[r['candidate']]
            assert prior['tenant']==r['tenant'] and prior['question']==r['question'] and prior['delivered']<=r['decision']
            same=prior.get('answer')==gold
        outcome='miss'
        if denied:outcome='access'
        if r['hit']:
            assert p!='none' and (p!='strict' or not cross)
            outcome='wrong' if not correct else ('insufficient' if p=='notify' and cross else 'supported')
            if p=='active':assert r['versions']==r['checked']
        elif 'candidate' in r:outcome='equal_recomputed' if same else 'different_recomputed'
        for group in [p,p+'_'+r['lang'],p+'_'+str(r['start']),p+'_'+tag]:
            c=results[group];c['requests']+=1;c['denials']+=int(denied);c['correct']+=int(correct);c['hits']+=int(r['hit'])
            c['model_requests']+=int('choose' in r);c['model_calls']+=int('choose' in r)+int('output' in r)
            c['tools']+=int('read_end' in r);c['failed']+=int('failed' in r)
            c['tool_mismatch']+=int('tool' in r and r['tool']!=task)
            c['number_match']+=int(numbers);c['scope_count']+=int(task=='scope')
            if not correct:c['error_'+cause]+=1
            if r['hit']:c['hit_'+origin]+=1
            c['cross_hit']+=int(r['hit'] and cross);c[outcome]+=1
        grades.append(dict(id=r['id'],window=r['start'],cut=m,language=r['lang'],policy=p,task=task,tag=tag,
            tenant=r['tenant'],hit=int(r['hit']),candidate=r.get('candidate',''),source=r.get('source',''),basis=r['reason'],grade=outcome,
            delivered_correct=int(correct),diagnosis=cause,origin=origin,four_values_match=int(numbers) if task=='scope' else '',answer_sha256=key(r.get('answer')),target_sha256=key(gold),
            queue_ns=r['decision']-r['arrival'],elapsed_ns=r['delivered']-r['arrival'],
            tool_ns=r['read_end']-r['read_start'] if 'read_end' in r else '',check_ns=r['check_end']-r['check_start'] if 'check_end' in r else ''))
    assert all(len(s)==4 for s in pairs.values())
    out.mkdir()
    with (out/'requests.csv').open('x',newline='',encoding='utf8') as f:
        w=csv.DictWriter(f,fieldnames=list(grades[0]));w.writeheader();w.writerows(grades)
    for name in ['coverage','search','controls']:write(out/(name+'.json'),load(dst/(name+'.json')))
    model=load(folder/'model.json');model.pop('remote')
    summary=dict(model=model,groups=results,paired_inputs=len(pairs),requests=len(req),
        transport=[dict(m=n['m'],controlled=n['controlled'],published_to_send_ns=n['sent']-n['published'],socket_ns=n['received']-n['sent'],processing_ns=n['processed']-n['received']) for n in notices],
        read_ns=stats([x['tool_ns'] for x in grades if x['tool_ns']!='']),check_ns=stats([x['check_ns'] for x in grades if x['check_ns']!='']),
        batch_inference_ns=stats([b['model_ns'] for b in batch]),peak_sampled_rss=max(b['rss'] for b in batch),
        token_counts={k:sum(r[s][k] for r in req for s in ['choose','output'] if s in r) for k in ('input','output')},
        files={str(f.relative_to(P)):sha(f) for f in [*dst.glob('*.json'),*folder.glob('*.json'),dst/'lab.db',dst/'fts.db']},
        code={f.name:sha(f) for f in ROOT.glob('*.py')})
    write(out/'summary.json',summary)
    for p in ('none','strict','notify','active'):print(p,dict(results[p]))
    print('errors',Counter((r.get('tool'),r.get('task'),r.get('failed')) for r in req if r.get('failed') or ('tool' in r and r['tool']!=r['task'])))
if __name__=='__main__':score(P/sys.argv[1],P/sys.argv[1]/sys.argv[2],ROOT/sys.argv[3])
