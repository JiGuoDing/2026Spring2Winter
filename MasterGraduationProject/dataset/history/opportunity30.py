"""Check whether opportunities survive prior same-intent filtering and tighter Wiki scopes."""
from compare_equiv30 import (D,R,read,sha,encoded,save,load,arrival,groupby,
    FilingKeys,keys,lineage,IGNORED,EXCLUDE,FP,find,LINK,Counter,defaultdict)
from wiki_equiv30_linked import Clock,group_key
from datetime import datetime
import sys
BASE='aca169c4a68b7efd2f890468679b8e29d50f4a4492d2ca3585a4169377a70cfb'
MODES=('dependency','scope')
def run(write):
    root,proof=load('linked30')
    ref=R/'compare_equiv30_linked30.json'
    assert __debug__ and sha(ref)==BASE
    b=read(ref)
    assert all(sha(D/k)==v for k,v in b['source'].items())
    fin=FilingKeys();clock=Clock()
    rules=[(owner,d,lo.replace(' ','T')+'Z',hi.replace(' ','T')+'Z')
           for owner,d,lo,hi in read(R/'filing_business_v1.json')['report']['rules']]
    history={m:defaultdict(dict) for m in MODES}
    seen={m:set() for m in MODES}
    results={m:{} for m in MODES}
    stats={m:defaultdict(Counter) for m in MODES}
    for at,requests in groupby(arrival(root,proof['requests']),lambda pair:pair[0]['at']):
        pending=[]
        for r,t in requests:
            scope=r['scope']
            acl=tuple((lo,hi) for owner,d,lo,hi in rules if (owner,d)==(r['tenant'],scope) and lo<=at<hi)
            assert bool(acl)==(t['status']!='denied')
            cnt={m:Counter(requests=1) for m in MODES}
            for i,s in enumerate(t['steps'] if acl else []):
                if i:lineage(r,t['steps'][0],s)
                context={k:r[k] for k in ('at','tenant','object','scope','params','mode','action')}
                x={k:v for k,v in s.items() if k not in IGNORED}
                k=keys(context,x,acl,fin)[1];small=k
                if scope=='wiki':
                    n=clock.bind(context,x)
                    if n is not None:
                        small=FP([r['tenant'],scope,acl,x['tool'],x.get('source_tool')])+group_key(context,x,n)
                result=FP([s['columns'],s['rows']])
                for mode,key in zip(MODES,(k,small),strict=True):
                    assert results[mode].setdefault(key,result)==result
                    source=find(history[mode].get(key,{}),r)[1]
                    c=cnt[mode];c['steps']+=1
                    if source:
                        assert source[0]<at and result==source[1] and s['rows']
                        c['cross_intent']=1
                        c['cross_steps']+=1
                        gap=(datetime.fromisoformat(at)-datetime.fromisoformat(source[0])).total_seconds()
                        c['gap_steps_'+('under_minute' if gap<60 else 'minute_to_hour' if gap<3600 else 'hour_plus')]+=1
                        other=s['tool']!='growth_top'
                        if other:c['non_growth']=1
                        # Same intent on the same step under any user is a conservative exclusion.
                        if (key,r['intent']) not in seen[mode]:
                            c['first_for_intent']=1
                            if other:c['first_non_growth']=1
                            if i==0:c['first_for_intent_parent']=1
                    pending.append((mode,key,r['user'],r['intent'],result,
                        bool(s['rows']) and t['status']=='ok' and r['action'] not in EXCLUDE))
            assert cnt['scope']['cross_intent']>=cnt['dependency']['cross_intent']
            for mode,c in cnt.items():
                for group in ('all','week'+str(1+(int(at[8:10])-1)//7),'linked' if r['action']==LINK else 'inherited'):
                    for domain in ('all',scope):stats[mode][group+'/'+domain].update(c)
        for m,k,user,intent,v,ok in pending:
            seen[m].add((k,intent))
            if ok:history[m][k][user,intent]=(at,v)
    for label,c in stats['dependency'].items():
        prior=b['groups']['dependency'][label]
        for k,old in [('requests','requests'),('cross_intent','cross_intent'),('steps','executed_steps'),
                      ('cross_steps','cross_intent_steps'),('non_growth','non_growth')]:
            assert c[k]==prior.get(old,0)
        if label.endswith('/filings'):assert stats['scope'][label]==c
    out=R/'opportunity30.json'
    doc=dict(source=BASE,script=sha(D/'opportunity30.py'),groups=stats,
        limits=['Same history, same authorization and ordinary source rule as compare_equiv30_linked30.',
                'First for intent excludes any strictly earlier execution of that step and intent including follow-ups by the same or any user. It is a request-level existence measure, not a final-answer cache simulation.',
                'Gaps are arrival differences to the nearest qualifying source per matched step, not processing durations.',
                'Scope changes live Wikimedia tools only. It requires an immutable source namespace, fixed scope and a complete ordered version stream.'])
    if write:save(out,encoded(doc))
    assert out.read_bytes()==encoded(doc)
    for m in MODES:print(m,stats[m]['all/all'])
    print(sha(out))
if __name__=='__main__':run(sys.argv[1:]==['--save'])
