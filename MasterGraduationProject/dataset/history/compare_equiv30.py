"""Input-only SQL equivalence on a single time ordered release. Outcomes never choose the key.
Candidate sources follow the prior study: strictly earlier successful ordinary requests only.
Separately verify collisions over ALL prior steps, including empty outputs and follow-up requests.
"""
from collections import Counter,defaultdict
from contextlib import ExitStack
from itertools import groupby
import gzip,sys,hashlib,json
from datetime import datetime
from base import P,D,R,sha
from jan_ranges import save,encoded,read,digest
import wiki_equiv30
import wiki_equiv30_linked
from filing_equiv30 import FilingKeys,PARENTS
from stability29_steps import DIAGNOSTICS

PREVIOUS='b401b2c00887bbf8743fa441327e69f411135f42d3ddf1659bc746138b67a623'
PIN='1f41f75abb34c307d66eb8af5c93c635a0d259a94b66b3d4d4c88a060559c4f8'
MODES=('literal','dependency','event')
IGNORED=set(DIAGNOSTICS)|{'status'}
LINK='linked_review'
EXCLUDE={LINK,'scheduled_review'}
FP=lambda d:hashlib.sha256(json.dumps(d,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).digest()
STREAMS=['requests.jsonl.gz','bindings.jsonl.gz','trace.jsonl.gz']
def load(name):
    assert __debug__ and name in ('grow29','linked30')
    root=R/name;marker=P/name/'verified.json'
    proof=read(marker);meta=read(root/'summary.json')
    assert proof['summary_sha256']==sha(root/'summary.json') and proof['ordered_prior_bytes'] and proof['full_trigger_replay']
    assert sha(R/'grow29/summary.json')==PREVIOUS
    if name=='linked30':assert proof['parent_sha256']==meta['previous_sha256']==PREVIOUS
    assert sha(R/'stability29_steps_grow29.json')==PIN
    for s in STREAMS:assert sha(root/s)==meta['files'][s]
    return root,proof
def arrival(root,total):
    old=root.name=='linked30';prior=None;seen=set();parent={};n=0
    with ExitStack() as stack:
        def openfiles(folder):return [stack.enter_context(gzip.open(folder/name,'rb')) for name in STREAMS]
        files=openfiles(root)
        if old:ref=openfiles(R/'grow29')
        for raw in zip(*files,strict=True):
            p,b,t=map(json.loads,raw);r=p|b
            assert p['id']==b['id']==t['id']==r['id'] and r['id'] not in seen and p['at']==t['at']==r['at']
            seen.add(r['id']);n+=1
            now=r['at'],r['id']
            assert not prior or prior<now
            prior=now
            if r['action']==LINK:
                assert old
                a,user,tenant,subject,tool=parent[r['source_request']]
                assert a<r['at'] and (user,tenant,subject,tool)==(r['user'],r['tenant'],r['object'],r['steps'][0])
            elif old:
                assert tuple(f.readline() for f in ref)==raw
                if t['status']=='ok' and r['action'] in ('periodic','independent'):
                    parent[r['id']]=r['at'],r['user'],r['tenant'],r['object'],r['steps'][0]
            yield r,t
        assert n==total
        if old:assert all(not f.readline() for f in ref)

def reference(r,s,grants):
    assert grants
    return FP([r['tenant'],r['scope'],grants,{k:v for k,v in s.items() if k not in IGNORED}])
def keys(r,s,grants,fin):
    literal=reference(r,s,grants)
    if r['scope']=='wiki':
        dep=wiki_equiv30_linked.key(r,s)
        assert dep is not None
        event=dep
    else:
        assert r['scope']=='filings'
        tool=s['tool'];state=fin.prepare(r,tool,s['bindings'])
        assert state and s['portfolio']==r['object']
        assert s['sql_sha256']==fin.hashes[tool][0] and s['scoped_sql_sha256']==fin.hashes[tool][int(r['object']!='all')]
        dep=state.keys['verified'];event=state.keys['event']
    # Preserve authorization, exact SQL and ordered bound arguments through the audited functions.
    ns=FP([r['tenant'],r['scope'],grants,s['tool'],s.get('source_tool')])
    return (literal,ns+dep,ns+event)
def find(history,r):
    # One most recent source per user/intent. No same-timestamp entries are visible here.
    user=None;different=None
    for (u,i),v in history.items():
        if u==r['user']:continue
        if user is None or v[0]>user[0]:user=v
        if i!=r['intent'] and (different is None or v[0]>different[0]):different=v
    return user,different
def lineage(r,prior,step):
    assert prior['rows'] and prior['tool']==r['steps'][0]
    expected=PARENTS.get(step['tool']) or wiki_equiv30.FOLLOW.get(step['tool'])
    if 'source_tool' in step:
        assert expected==step['source_tool']==prior['tool'] and step['source_rows_sha256']==prior['reference_sha256']
    elif expected:
        # Four existing filing drill-downs store the ordered selected reports directly.
        assert expected==prior['tool']=='filings/working_capital'
        assert step['bindings']['reports']==[row[:2] for row in prior['rows']]
    else:
        # Joint summaries have two independently bound queries.
        assert r['intent'] in ('filings/asset_brief','screen_comparison','topics_brief','outreach_brief',
            'editing_brief','traffic_brief','coverage_brief') and r['action'] not in EXCLUDE
def run(name,write):
    root,proof=load(name);fin=FilingKeys()
    grants=read(R/'filing_business_v1.json')['report']['rules']
    rules=[(owner,d,lo.replace(' ','T')+'Z',hi.replace(' ','T')+'Z') for owner,d,lo,hi in grants]
    groups={m:defaultdict(Counter) for m in MODES};tools={m:defaultdict(Counter) for m in MODES}
    history={m:defaultdict(dict) for m in MODES};values={m:{} for m in MODES};diffs=Counter()
    examples={};exceptions=[];tools_observed=set();ids=set()
    for at,requests in groupby(arrival(root,proof['requests']),lambda row:row[0]['at']):
        new=[];validated=[]
        for r,t in requests:
            group='linked' if r['action']==LINK else 'inherited';domain=r['scope'];user=r['user'];ids.add(user)
            active=tuple((lo,hi) for owner,d,lo,hi in rules if (owner,d)==(r['tenant'],domain) and lo<=at<hi)
            assert bool(active)==(t['status']!='denied') and 1<=len(t['steps'])<=2
            if not active:assert len(t['steps'])==1 and t['steps'][0]['sql_calls']==0
            counts={m:Counter(requests=1,executed_steps=0,**{t['status']:1}) for m in MODES}
            for pos,s in enumerate(t['steps'] if active else []):
                tool=s['tool'];tools_observed.add(tool)
                assert tool==r['steps'][pos] and s['verified'] and s['sql_calls']==1
                if pos:lineage(r,t['steps'][0],s)
                # Exclude current result and status at the boundary.
                context={k:r[k] for k in ('at','tenant','object','scope','params','mode','action')}
                visible={k:v for k,v in s.items() if k not in IGNORED}
                names=keys(context,visible,active,fin)
                assert s['status'] in ('ok','empty') and bool(s['rows'])==(s['status']=='ok')
                result=FP([s['columns'],s['rows']]);valid=bool(s['rows'])
                for m,key in zip(MODES,names,strict=True):
                    c=counts[m];b=tools[m][tool];b['executed']+=1;c['executed_steps']+=1
                    # A previously seen key implies an independently testable prediction, empty included.
                    old=values[m].get(key)
                    if old is not None:
                        b['earlier_key']+=1;c['earlier_key_steps']+=1
                        if old!=result:
                            c['contradiction']=1;b['contradiction']+=1
                            if len(exceptions)<10:exceptions.append([r['id'],tool,m])
                    validated.append((m,key,result))
                    same,other=find(history[m].get(key,{}),r)
                    for tag,source in [('cross_user',same),('cross_intent',other)]:
                        if source is None:continue
                        assert source[0]<at
                        c['predicted_'+tag]=1
                        if not valid or source[1]!=result:
                            c['mismatch']=1
                            continue
                        c[tag]=1;c[tag+'_steps']+=1;b[tag]+=1
                        if tag=='cross_intent':
                            if tool!='growth_top':c['non_growth']=1
                            if pos==0:c['first']=1
                            else:c['second']=1
                            if r['action']=='independent' and source[3]=='independent':c['nearest_both_independent']=1
                            if group=='linked' and (m,tool) not in examples:
                                examples[m,tool]=dict(source=source[2],target=r['id'],prior_at=source[0],at=at,position=pos+1)
                    if r['action'] not in EXCLUDE and t['status']=='ok' and valid:
                        new.append((m,key,(user,r['intent']),(at,result,r['id'],r['action'])))
            for m,c in counts.items():
                if group=='linked' and c['cross_intent']:assert c['non_growth']
                for k in ('all',group,'week'+str(1+(int(at[8:10])-1)//7),('intent_'+r['intent']) if group=='linked' else 'base'):
                    for dom in ('all',domain):groups[m][k+'/'+dom].update(c)
            for mode,base in [('dependency','literal'),('event','dependency')]:
                for upper,lower in [('added',1),('lost',-1)]:
                    if counts[mode]['cross_intent']-counts[base]['cross_intent']==lower:
                        diffs[f'{group}/{domain}/{mode}/{upper}']+=1
        for mode,k,v in validated:
            if values[mode].setdefault(k,v)!=v:diffs[mode+'/all_key_contradictions']+=1
        for mode,k,user_intent,v in new:history[mode][k][user_intent]=v
    earlier=read(R/'stability29_steps_grow29.json')['results']['literal']['groups']['all/all']
    baseline=groups['literal']['inherited/all']
    for k in ('cross_user','cross_intent','cross_intent_steps','executed_steps','requests','ok','empty','denied'):
        assert earlier[k]==baseline[k],(k,earlier[k],baseline[k])
    assert baseline['non_growth']==earlier['cross_intent_non_growth']
    assert len(ids)==proof['users']
    for m,g in groups.items():
        assert g['all/all']['executed_steps']==proof['sql_calls'] and g['all/all']['requests']==proof['requests']
        assert g['all/wiki']+g['all/filings']==g['all/all']
        assert not g['all/all']['mismatch'] and not g['all/all']['contradiction'] and not diffs[m+'/all_key_contradictions'],exceptions
    assert not exceptions
    out=R/('compare_equiv30_'+name+'.json')
    sources={k:sha(D/k) for k in ['compare_equiv30.py','filing_equiv30.py','wiki_equiv30.py','wiki_equiv30_linked.py','wiki_equiv30_boundaries.py']}
    old=read(R/'compare_equiv30_grow29.json')
    for k,v in old['source'].items():
        assert v==(sha(P/'grow29'/k) if k=='compare_equiv30.py' else sources[k])
    # All-key validation includes earlier linked steps. They are not admitted
    # as sources for the cross-user/cross-intent comparison.
    for mode in MODES:
        for domain in ('wiki','filings','all'):
            a=dict(groups[mode]['inherited/'+domain]); b=old['groups'][mode]['all/'+domain].copy()
            assert a.pop('earlier_key_steps',0)>=b.pop('earlier_key_steps',0)
            assert a==b,(mode,domain,a,b)
    d=dict(workload=name,summary=proof['summary_sha256'],verified=sha(P/name/'verified.json'),inherited=PREVIOUS,
        source=sources if name=='linked30' else old['source'],
        old_analysis=PIN,tools=len(tools_observed),groups=groups,by_tool=tools,differences=diffs,
        examples={m+'/'+tool:example for (m,tool),example in examples.items()},errors=exceptions,cache_measured=False,
        limits='Earlier ordinary successful nonempty steps only as potential sources. Strictly earlier arrival, same active grant. All steps including empty returns checked for conflicting keys, denied never matched. Equality is tool-local. No occupancy, completion, answer or production inference.')
    if name=='linked30':d['baseline_report']=sha(R/'compare_equiv30_grow29.json')
    if write:save(out,encoded(d))
    assert out.read_bytes()==encoded(d)
    for mode in MODES:print(mode,{k:groups[mode]['all/all'][k] for k in ('requests','executed_steps','cross_user','cross_intent','non_growth','contradiction')})
    print(diffs,sha(out))
if __name__=='__main__':run(sys.argv[1],sys.argv[2:]==['--save'])
