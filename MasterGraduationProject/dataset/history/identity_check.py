"""Validate time boundaries offline, using the fixed cohort. Never route requests by future membership."""
from life import *
from redirect_source import classify
def tests():
    def e(x='revision',action='create',title='Foo',rev=101,kind='no_directive',parent=100):
        return (x,action,0,title,rev,kind,None,None,parent)
    live=advance(None,[e()])
    moved=advance(live,[e('page','move','Bar')])
    assert moved.status=='live' and moved.title=='Bar' and moved.rev==101
    assert advance(live,[e('page','move','Bar'),e(title='Bar',rev=102,parent=101)]).rev==102
    assert advance(live,[e(title='Bar',rev=102,parent=101)]).status=='unknown'
    assert advance(live,[e(rev=104)]).reason=='parent_gap'
    assert advance(live,[e(),e()]).status=='unknown'
    dead=advance(live,[e('page','delete')])
    assert dead.status=='deleted' and dead.rev is None
    assert advance(dead,[e()]).status=='unknown'
    pending=advance(dead,[e('page','restore')])
    assert pending.status=='pending' and pending.rev is None
    back=advance(pending,[e(rev=102,parent=101)])
    assert back.status=='live' and back.generation>live.generation
    assert advance(live,[e('page','delete'),e('page','restore')]).status=='unknown'
    assert advance(live,[e('page','merge')]).status=='unknown'
    assert classify('#Redirect [[Some Page#Here]]')==('direct','Some_Page','Here')
    assert classify('#redirect[[Help:A]]')[0]=='qualified'
    assert classify('Body [[Foo]]')[0]=='no_directive'
    assert classify('#REDIRECT [[{{X}}]]')[0]=='uncertain'
    assert classify('<!--example--> #redirect [[Target]]')[0]=='uncertain'
    assert classify('')[0]=='empty'
def run():
    tests()
    c=db(threads=1,limit='310MB')
    f=H/'states.parquet'
    x=json.loads((R/'identity_build.json').read_bytes())
    assert sha(f)==x['sha256'] and sha(D/'life.py')==x['algorithm']
    c.execute(f"create view v as select * from read_parquet('{f.as_posix()}')")
    assert c.execute("""select count(*) from v where (status='live' and (rev is null or title is null or ns is null))
           or (status<>'live' and rev is not null) or (kind='direct' and target is null)""").fetchone()[0]==0
    c.execute("""create temp table change as
        select * from (select page_id,ts,reason,status,rev,generation,kind,ns,title,
        lag(ts) over w earlier,lag(rev) over w prev_rev,lag(title) over w prev_name,
        lag(status) over w prev_status,lag(kind) over w prev_kind,lag(ns) over w prev_ns
        from v window w as (partition by page_id order by ts))
        where ts>='2025-02-01' and ts<'2025-03-08'""")
    assert not c.execute("select count(*) from change where earlier>=ts").fetchone()[0]
    reasons={'rename':"reason in ('move','move_edit') and title<>prev_name and status='live' and prev_status='live'",
      'deletion':"reason='delete' and prev_status='live'",
      'restore_pending':"reason='restore' and prev_status='deleted'",
      'after_restore_or_creation':"prev_status='pending' and status='live'",
      'same_second':"reason='same_second'",
      'redirect_on':"kind='direct' and prev_kind='no_directive'",
      'redirect_off':"kind='no_directive' and prev_kind='direct'",
      'namespace_change':"prev_status='live' and status='live' and ns<>prev_ns",
      'same_title_new_id':None}
    stats={};examples=[]
    for label,pred in reasons.items():
        if not pred:continue
        n=c.execute('select count(*) from change where '+pred).fetchone()[0]
        stats[label]=n
        if not n:continue
        pid,t=c.execute('select page_id,ts from change where '+pred+' order by ts,page_id limit 1').fetchone()
        def lookup(cut):
            return c.execute("""select ts,status,rev,generation,kind,ns,title from v
              where page_id=? and ts<? order by ts desc limit 1""",[pid,cut]).fetchone()
        before=lookup(t)
        after=lookup(t+timedelta(seconds=1))
        assert after[0]==t and (not before or before[0]<t)
        if label=='rename':assert before[-1]!=after[-1]
        if label=='deletion':assert after[1]=='deleted' and after[2] is None
        if label=='restore_pending':assert after[1]=='pending' and after[3]>before[3]
        examples.append(dict(type=label,page_id=pid,event_utc=t,prior=before[:6] if before else None,
                            following=after[:6]))
    # Title reuse evidence, not proof of a redirect.
    title_swaps=c.execute("""select count(*) from (select distinct a.page_id,a.ts,b.page_id as other_id
        from change a join change b on b.ns=a.prev_ns and b.title=a.prev_name and b.ts=a.ts
        where a.reason in ('move','move_edit') and a.prev_name<>a.title and b.page_id<>a.page_id
        and b.status='live' and a.prev_ns=0)""").fetchone()[0]
    stats['same_second_old_name_other_id_in_cohort']=title_swaps
    c.close()
    result=dict(counts=stats,fields=['ts','status','rev','generation','kind','namespace'],examples=examples)
    js(R/'identity_checks.json',result)
    print('PASS',stats)
if __name__=='__main__':run()
