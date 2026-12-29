"""Read only the frozen compact filing, question, correction and fact projections."""
from collections import Counter,defaultdict
from datetime import date,datetime,timedelta
import hashlib,json,re

TAGS=('us-gaap:Assets','us-gaap:Liabilities','us-gaap:AssetsCurrent','us-gaap:LiabilitiesCurrent')

def signature(rows):
    return hashlib.sha256(json.dumps(rows,default=str,separators=(',',':')).encode()).hexdigest()

def load(db):
    def collect(sql):
        return db.execute(sql).fetchall()
    docs=collect('select accession,cik,symbol,period,ready from filing')
    assert len({(cik,d) for _,cik,_,d,_ in docs})==len(docs)==len({a for a,*_ in docs})
    periods={a:d for a,_,_,d,_ in docs}
    amendments=defaultdict(list)
    for a,t in collect('select original,ready from amendment'):
        assert a in periods
        amendments[a].append(t)
    questions=defaultdict(list)
    for a,count,matched in collect('select accession,ref_count,matched from question_ref'):
        assert a in periods
        questions[a].append((count,matched))
    raw=defaultdict(list)
    for a,tag,start,end,span,dim,unit,n,status in collect(
            'select accession,tag,start_day,end_day,span,has_dimensions,unit,scaled,status from fact'):
        if (tag in TAGS and span=='instant' and dim is False and unit=='iso4217:USD'
                and start==end==periods[a]):
            clean=n and n.removeprefix('-')
            ok=clean and clean.isascii() and clean.isdecimal() and len(clean)<=17
            raw[a,tag].append(int(n) if status=='parsed' and ok else None)
    known={key:v[0] for key,v in raw.items() if None not in v and len(set(v))==1}
    return docs,amendments,questions,known

def answers(data,p):
    docs,corrections,questions,known=data
    clock=p['clock']
    by_company=defaultdict(list)
    notices=defaultdict(list)
    held=set()
    for a,cik,symbol,d,ready in docs:
        if ready>clock:
            continue
        by_company[cik].append((d,ready,a,symbol))
        notices[ready,'annual'].append(cik)
        for t in corrections[a]:
            if t<=clock:
                notices[t,'amendment'].append(cik)
                held.add(a)
    def number(a,i):
        return None if a in held else known.get((a,TAGS[i]))
    latest=[]
    source=[]
    coverage=defaultdict(lambda:[0]*5)
    assets=[]
    share=[]
    ranking=[]
    for cik,rows in sorted(by_company.items()):
        ordered=sorted(rows,reverse=True)
        d1,t1,a1,s1=ordered[0]
        latest.append((cik,s1,d1,a1,t1,a1 in held))
        d0,_,a0,_=ordered[1] if len(ordered)>1 else (None,)*4
        x,y=number(a1,0),number(a0,0)
        assets.append((cik,d1,d0,a1 in held,None if a0 is None else a0 in held,x,y,
                       None if x is None or y is None else x-y))
        u,v=number(a1,2),number(a0,2)
        if None not in (x,y,u,v) and x>0 and y>0:
            share.append((cik,d1,d0,u*y-v*x,x*y))
        for d,t,a,s in ordered:
            qs=questions[a]
            if qs:
                source.append((cik,a,a in held,a==a1,len(qs),sum(v[0] for v in qs),sum(v[1] for v in qs)))
            total,debt,ca,cl=(number(a,i) for i in range(4))
            both=ca is not None and cl is not None
            for i,value in enumerate([1,a in held,total is not None,debt is not None,both]):
                coverage[d][i]+=int(value)
            if both and d==p['report_day']:
                ranking.append((cik,a,ca,cl,ca-cl))
    top=sorted(ranking,key=lambda x:(-x[4],x[0]))[:p['k']]
    evidence=[(cik,a,w,number(a,0),number(a,1),len(questions[a])) for cik,a,ca,cl,w in top]
    batches=[(t,kind,len(ids),len(set(ids))) for (t,kind),ids in sorted(notices.items())
             if t>clock-timedelta(days=p['days'])]
    return dict(latest_report=latest,question_versions=sorted(source),publication_batches=batches,
                period_coverage=[(d,*counts) for d,counts in sorted(coverage.items())],
                asset_changes=assets,current_share=share,working_capital=top,ranked_evidence=evidence)

def run_sql(db,sql,p):
    args={k:p[k] for k in set(re.findall(r'\$([a-z_]+)',sql))}
    return db.execute(sql,args).fetchall()

def execute(db,queries,p):
    if (not isinstance(p['clock'],datetime) or p['clock'].tzinfo is not None
        or type(p['k']) is not int or p['k']<1 or type(p['days']) is not int or p['days']<1
        or type(p['report_day']) is not date):
        raise ValueError('Expected a naive UTC clock, date, positive day count and rank limit')
    allowed=db.execute("""select count(*) from policy
        where tenant=? and scope='filings' and valid_from<=? and ?<valid_until""",
        [p['tenant'],p['clock'],p['clock']]).fetchone()[0]
    if not allowed:
        raise PermissionError('No active filing scope')
    return {k:run_sql(db,sql,p) for k,sql in queries.items()}

def install_policy(db,rules):
    db.execute('create temp table policy(tenant varchar,scope varchar,valid_from timestamp,valid_until timestamp)')
    db.executemany('insert into policy values (?,?,?,?)',rules)

def compare(db,queries,data,p):
    expected=answers(data,p)
    actual=execute(db,queries,p)
    assert set(actual)==set(expected)
    for key,rows in actual.items():
        assert rows==expected[key],(key,p,len(rows),len(expected[key]))
    assert [x[:2] for x in actual['ranked_evidence']]==[x[:2] for x in actual['working_capital']]
    return dict(outputs={k:dict(rows=len(v),sha256=signature(v)) for k,v in actual.items()},
        reports=sum(v[1] for v in actual['period_coverage']),
        held=sum(v[2] for v in actual['period_coverage']),
        pair_count=sum(v[2] is not None for v in actual['asset_changes']),
        asset_known=sum(v[-1] is not None for v in actual['asset_changes']),
        questions=sum(v[4] for v in actual['question_versions']),
        original_no_longer_latest=sum(v[4] for v in actual['question_versions'] if not v[3]),
        original_held=sum(v[4] for v in actual['question_versions'] if v[2]))

def evaluate(db,queries,rules,source):
    install_policy(db,rules)
    data=load(db)
    values=sorted((a,tag,v) for (a,tag),v in data[-1].items())
    assert signature(values)==source['sha256'] and len(values)==source['known']
    for tag in TAGS:
        assert signature([row for row in values if row[1]==tag])==source['by_tag'][tag]
    daily=[]
    for i in range(35):
        p=dict(clock=datetime(2025,2,1)+timedelta(days=i),tenant='alpha',report_day=date(2024,12,31),days=7,k=5)
        daily.append(dict(day=str(p['clock'].date()),**compare(db,queries,data,p)))
    extra=[]
    for stamp,tenant in [('2025-02-21T23:59:59','beta'),('2025-02-22','gamma')]:
        p=dict(clock=datetime.fromisoformat(stamp),tenant=tenant,report_day=date(2023,12,31),days=1,k=10)
        extra.append(dict(stamp=stamp,tenant=tenant,**compare(db,queries,data,p)))
    blocked=[]
    for tenant,clock in [('beta',datetime(2025,2,22)),('unknown',datetime(2025,2,1)),('alpha',datetime(2025,3,8))]:
        p=dict(p,tenant=tenant,clock=clock)
        try:
            execute(db,queries,p)
        except PermissionError:
            pass
        else:
            raise AssertionError('Missing scope was accepted')
        assert all(not run_sql(db,q,p) for q in queries.values())
        blocked.append([tenant,str(clock)])
    assert all(x['questions']==132 for x in daily)
    return dict(daily=daily,additional=extra,denied=blocked,known=len(values),sha256=signature(values),
        comparisons=len(queries)*(len(daily)+len(extra)),denied_sql_checks=len(blocked)*len(queries))
