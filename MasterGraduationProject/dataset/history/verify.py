"""Cross-check a frozen database against the timeline, source payloads and snapshot API."""
from service import *
import payload
from xml_linux import exclude,ref
def blocked(exc,fn,*args):
    try:fn(*args)
    except exc:return
    raise AssertionError('unexpectedly served '+fn.__name__)
def audit(store):
    c=store.c
    def one(sql,*args):return c.execute(sql,args).fetchone()[0]
    manifest=rows(T/'results/calendar.csv')
    daily=c.execute("""select ts::date,count(*) filter(entity='revision'),count(*) filter(entity='page')
                       from wiki_event group by 1 order by 1""").fetchall()
    assert len(daily)==97 and daily==[(date.fromisoformat(x['day_utc']),int(x['revision_rows']),int(x['page_rows'])) for x in manifest]
    stat=dict(identifier=store.release,days=len(daily),event_rows=sum(r+p for _,r,p in daily),
              revisions=sum(r for _,r,p in daily),window_revisions=sum(r for d,r,_ in daily if d>=START.date()))
    assert stat['window_revisions']==6195726
    print('events',stat,flush=True)
    for day in manifest:
        assert one("select count(*) from filing where ready<=?::timestamp",day['day_utc'])==int(day['sec_assumed_total'])
    for raw,h in c.execute('select source_xml,sha256 from filing').fetchall():
        assert hashlib.sha256(raw).hexdigest()==h
    stat.update(filings=one('select count(*) from filing'),facts=one('select count(*) from fact'),
        unique_simple_facts=one('select count(*) from numeric_fact'),questions=one('select count(*) from question_ref'),
        matched=one('select sum(matched) from question_ref'),amendments=one('select count(*) from amendment'),
        at_start=one("select count(*) from filing where ready<=?",START),at_end=one("select count(*) from filing where ready<?",STOP))
    assert (stat['filings'],stat['questions'],stat['matched'],stat['at_start'],stat['at_end'])==(40,132,141,20,34)
    stat['fact_status']=dict(c.execute("select status,count(*) from fact group by 1").fetchall())
    docs=one('select count(*) from document')
    accepted=one('select count(distinct rev) from verified_document')
    assert docs==one('select count(distinct rev) from document')
    assert accepted==one('select count(*) from verified_document')==one("select count(*) from document where status in ('ok','empty')")
    assert not one('select count(*) from relation anti join verified_document using(rev)')
    archives=[json.loads(p.read_bytes()) for p in sorted((P/'text').glob('*.7z.json'))]
    assert len(archives)==2
    stat['archives']=archives
    stat.update(document_rows=docs,verified_revisions=accepted,verified_pages=one('select count(distinct page_id) from verified_document'),
        source_ref_tags=one('select sum(refs) from verified_document'),relations=dict(c.execute('select kind,count(*) from relation group by 1').fetchall()))
    assert sum(stat['relations'].values())==sum(m['counts']['edges'] for m in archives)
    b=sqlite3.connect(payload.index.as_uri()+'?mode=ro',uri=True)
    index={x for x, in b.execute('select digest from entry')}
    b.close()
    assert index=={x for x, in c.execute('select distinct content_hash from verified_document').fetchall()}
    stat['body_pack']=json.loads((P/'text/articles.json').read_bytes())
    assert len(index)==stat['body_pack']['distinct']
    print('source chain verified',accepted,flush=True)
    days={p:meta for p,meta in c.execute("select part,input_sha256 from part where kind='pageview'").fetchall()}
    stat['view_days']=len(days)
    assert '20250221' in days
    observed=c.execute("""select day_utc,ready,count(*),sum(visits),count(*) filter(page_id is null),
        sum(visits) filter(page_id is null) from pageview group by 1,2 order by 1""").fetchall()
    assert len(observed)==len(days)
    for d,t,n,v,m,bad in observed:
        key=d.strftime('%Y%m%d')
        x=json.loads((P/'views'/(key+'.json')).read_bytes())
        assert (x['sha256'],x['rows'],x['visits'],x['no_id_rows'],x['no_id_visits'])==(days[key],n,v,m,bad)
        assert t.isoformat()+'Z'==next(r['view_assumed_release_utc'] for r in manifest if r['day_utc']==d.isoformat())
    stat['view_rows']=sum(r[2] for r in observed)
    stat['visits']=sum(r[3] for r in observed)
    stat['unknown_visits']=sum(r[5] for r in observed)
    print('views verified',len(days),flush=True)
    return stat
def replay(store):
    p=Publisher(store)
    events=[]
    def step(t,early=None):
        seq,mark=p.publish(t)
        if early:early(p.latest('alpha')[1])
        observed,sent,received=p.receive()
        assert seq==observed and received>=sent>=mark
        got,s=p.latest('alpha')
        assert got==seq and s.at==instant(t)
        events.append(dict(seq=seq,utc=s.at.isoformat()+'Z',prior_check=bool(early),
                   committed_to_receive_us=(received-mark)/1000,send_to_receive_us=(received-sent)/1000))
        return s
    try:
        blocked(NotAvailable,p.latest,'alpha')
        first=step('2025-02-01 00:01:02')
        page=75943411
        old=store.token(first,'wiki_doc',page)
        blocked(NotAvailable,store.filing,first,'MO')
        assert old[-1]==1273144165
        at=step('2025-02-01 00:01:36')
        assert store.revalidate(at,old)
        def stale(current):
            assert not store.revalidate(current,old)
        new=step('2025-02-01 00:01:37',stale)
        versions=[]
        for s in (first,new):
            rev,t,refs=store.page(s,page)
            text=store.text(s,page)
            assert refs==len(ref.findall(exclude.sub('',text)))==3
            rel=store.relations(s,page)
            assert all(text[pos:pos+2]=='[[' for _,_,pos in rel)
            versions.append(dict(rev=rev,ts=t,refs=refs,edges=len(rel),sha256=hashlib.sha256(text.encode()).hexdigest()))
        assert versions[1]['rev']==1273144302 and versions[0]['sha256']!=versions[1]['sha256']
        assert store.revalidate(first,old)
        blocked(PermissionError,store.page,store.snapshot('gamma',new.at),page)
        blocked(NotAvailable,store.revisions,first,START,new.at)
        pre=step('2025-02-21 23:59:59')
        a=store.token(pre,'filings','CBOE')
        stable=store.token(pre,'filings','TMUS')
        b=store.token(store.snapshot('beta',pre.at),'filings','TMUS')
        assert not store.revalidate(pre,b)
        t1=step('2025-02-22')
        assert not store.revalidate(t1,a) and store.revalidate(t1,stable)
        assert not store.revalidate(store.snapshot('beta',t1.at),b)
        blocked(PermissionError,store.filing,store.snapshot('beta',t1.at),'TMUS')
        assets=[store.fact(s,'CBOE','us-gaap:Assets','iso4217:USD') for s in (pre,t1)]
        assert [x[-1] for x in assets]==['7487500000','7789100000']
        blocked(NotAvailable,store.traffic,t1,'2025-02-21')
        t2=step('2025-02-23')
        assert store.traffic(t2,'2025-02-21')==(248742080,9277007,14517794)
        assert store.revalidate(t2,store.token(t1,'filings','CBOE'))
        assert store.revalidate(t2,store.token(t1,'day','2025-02-20'))
        blocked(ValueError,p.publish,t1.at)
        blocked(ValueError,store.snapshot,'alpha',STOP)
        return dict(versions=versions,assets=assets,active_check_before_hint=True,revoked_access_denied=True,
                    unrelated_update_preserved=True,unknown_scope_denied=True),events
    finally:p.close()
def run(release):
    if not __debug__:raise ValueError('do not disable assertions')
    store=Store(release)
    try:
        result=audit(store)
        result['checks'],events=replay(store)
        stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f')
        save(P/'logs'/(release+'_'+stamp+'_notifications.csv'),events)
        path=R/(release+'_notifications.csv')
        if not path.exists():save(path,events)
        js(R/(release+'_verified.json'),result)
        print('PASS',release,flush=True)
    finally:store.close()
if __name__=='__main__':run(sys.argv[1])
