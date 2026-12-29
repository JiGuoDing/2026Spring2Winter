"""Replay page histories and compare to independent as-of group reductions."""
from rules import *
from collections import defaultdict
from itertools import groupby
from extract import fresh,sha,AUDIT
import sys,time
def choose(rows):
    # One second is atomic. A linear revision chain has one leaf.
    if not rows:return None
    if len(rows)==1:return rows[0]
    heads={r[6]:r for r in rows};parents={r[7] for r in rows}
    leaves=set(heads)-parents
    if len(leaves)!=1 or len(heads)!=len(rows):return None
    r=heads[leaves.pop()];j=r
    while j and heads:j=heads.pop(j[6],None) and heads.get(j[7])
    return None if heads else r
def evidence(e,docs):
    if not e:return ('no_revision',None)
    _,t,_,p,_,_,r,a,l,h,_=e
    if r not in docs:return ('unmatched',None)
    q,_,ts,par,s,n,alt,sz,d=docs[r]
    if (p,t,a)!=(q,ts,par):return ('identity_mismatch',None)
    if s not in ('ok','empty'):return s,None
    if not h or l<0:return 'no_checksum',None
    if l!=sz or int(h,36)!=int(d):return 'content_mismatch',None
    if n!=alt:return 'parser_mismatch',None
    return s,n
def replay(rows,docs,out):
    states={};bad={};cur=0;edited=Counter()
    for m in POINTS:
        if m in STARTS:edited.clear()
        j=cur
        while j<len(rows) and rows[j][1]<at(m):j+=1
        for (ts,p),g in groupby(rows[cur:j],lambda x:(x[1],x[3])):
            g=list(g);kinds={x[2] for x in g};revs=[x for x in g if x[2]=='rev']
            if m not in STARTS:edited[p]+=len(revs)
            latest=choose(revs)
            if kinds-{'create','create-page','rev','delete','move'}:bad[p]='other_lifecycle'
            if 'delete' in kinds and len(kinds)>1:bad[p]='delete_tie'
            if 'delete' in kinds:states[p]=('deleted' if len(kinds)==1 else 'uncertain','',None,None);continue
            if p in states and states[p][0]=='deleted':bad[p]='after_delete'
            if len({(x[4],x[5]) for x in g})>1 or (revs and not latest):bad[p]='tie'
            if not g[0][4] or g[0][5] is None:bad[p]='identity'
            prior=states.get(p,(None,None,None,None))[3]
            states[p]=('visible',g[0][4],g[0][5],latest or prior)
        cur=j
        snap={}
        for p,(state,title,ns,e) in states.items():
            if state=='deleted':snap[p]=('deleted','',None,None,None,None,0);continue
            if p in bad:snap[p]=('uncertain','',None,None,None,None,0);continue
            s,n=evidence(e,docs)
            snap[p]=(state,title,ns,e[6] if e else None,s,n,edited[p])
        names=Counter((x[2],x[1]) for x in snap.values() if x[0]=='visible')
        for p,x in snap.items():
            if x[0]=='visible' and names[x[2],x[1]]>1:
                snap[p]=('collision','',None,None,None,None,0)
        out[m]=snap
    return bad
def baseline(raw,m,docs):
    # Rebuild from scratch, separately per page. No incremental snapshot or cached decisions.
    grouped=defaultdict(list);cut=at(m);start=at(0 if m<180 else 180)
    for x in raw:
        if x[1]<cut:grouped[x[3]].append(x)
    result={}
    for p,L in grouped.items():
        last=max(x[1] for x in L)
        if {x[2] for x in L if x[1]==last}=={'delete'}:
            result[p]=('deleted','',None,None,None,None,0);continue
        unknown=False;bytime=defaultdict(list);edits=[]
        for x in L:
            if x[2] not in ['move','create','create-page','rev'] or not x[4] or x[5]==None:unknown=True
            bytime[x[1]].append(x)
            if x[2]=='rev':edits.append(x)
        top=None
        for t,chunk in bytime.items():
            if len(set((z[4],z[5]) for z in chunk))!=1:unknown=True
            rs=[z for z in chunk if z[2]=='rev']
            if not rs:continue
            # Build a chain from the root, using each edge once.
            while rs:
                candidates=[z for z in rs if z[7] not in {w[6] for w in rs}]
                if len(candidates)!=1:unknown=True;break
                v=candidates[0];rs.remove(v)
                if not top or top[1]<=t:top=v
        if unknown:result[p]=('uncertain','',None,None,None,None,0);continue
        v=bytime[last][0];count=sum(x[1]>=start for x in edits)
        r=None;status='no_revision';n=None
        if top:
            r=top[6];d=docs.get(r)
            if not d:status='unmatched'
            elif d[0]!=p or d[3]!=top[7] or d[2]!=top[1]:status='identity_mismatch'
            elif d[4] not in ('empty','ok'):status=d[4]
            elif top[8]<0 or not top[9]:status='no_checksum'
            elif top[8]!=d[7] or int(d[8])!=int(top[9],36):status='content_mismatch'
            elif d[5]!=d[6]:status='parser_mismatch'
            else:status=d[4];n=d[6]
        result[p]=('visible',v[4],v[5],r,status,n,count)
    ids={}
    for pg,v in list(result.items()):
        if v[0]!='visible':continue
        name=v[1:3]
        if name in ids:
            result[pg]=result[ids[name]]=('collision','',None,None,None,None,0)
        else:ids[name]=pg
    return result
def answers(s):
    main={p:x for p,x in s.items() if x[0]=='visible' and x[2]==0}
    read={p:x for p,x in main.items() if x[5] is not None}
    few={p for p,x in read.items() if x[5]<=9}
    edited={p for p,x in main.items() if x[6]}
    def detail(ids):return [[p,main[p][1],main[p][6]] for p in sorted(ids)]
    return {'scope':[len(read),len(main)-len(read),len(few),len(few&edited)],
            'edits':detail(edited),'screen':[detail(edited&few),detail(edited-read.keys()),len(edited)],
            'markers':[[p,main[p][3],main[p][5]] if p in main else [p,None,None] for p in PROBE]}
def run(target):
    t0=time.perf_counter()
    docs={x[1]:x for x in ro(P/'bodies.db').execute('select * from doc')}
    rows=[];raw=[];meta={};meta['sources']={}
    for keyname in ['xml0','xml1','events01','events02','bodies']:
        meta['sources'][keyname]=json.loads((P/(keyname+'.json')).read_text())
    for m,name in [('01','jan'),('02','feb')]:
        assert sha(P/(name+'.tsv.bz2'))==meta['sources']['events'+m]['sha256']
        a=list(ro(P/f'events{m}.db').execute('select * from events order by seq'))
        b=list(ro(P/f'reference{m}.db').execute('select * from raw order by seq'))
        assert a==b,(m,len(a),len(b))
        rows+=a;raw+=b
    prefix=(AUDIT/'raw/2026-11.enwiki.2024-02.tsv.bz2.part').read_bytes()
    with (P/'feb.tsv.bz2').open('rb') as f:assert f.read(len(prefix))==prefix
    meta['matching_prefix_bytes']=len(prefix)
    rows.sort(key=lambda x:(x[1],x[3],x[0]));snapshots={}
    bad=replay(rows,docs,snapshots)
    d=fresh(target/'lab.db')
    d.execute('create table pages(m int,p int,state text,title text,ns int,r int,body text,n int,edits int,primary key(m,p))')
    d.execute('create table versions(m int, dep text, version text,primary key(m,dep))')
    meta['scope']={};meta['windows']={};meta['source_rows_equal']=len(raw)
    for m in POINTS:
        s=snapshots[m];ref=baseline(raw,m,docs)
        diff=[p for p in s.keys()|ref.keys() if s.get(p)!=ref.get(p)]
        if diff:raise ValueError((m,len(diff),diff[:5]))
        write(target/f'ref{m}.json',answers(ref))
        d.executemany('insert into pages values(?,?,?,?,?,?,?,?,?)',((m,p,*x) for p,x in s.items()))
        deps={f'page:{p}':key(x[:6]) for p,x in s.items()}
        for lo in (True,False):
            deps['low' if lo else 'high']=key(sorted((p,x) for p,x in s.items() if (p<355)==lo))
        d.executemany('insert into versions values(?,?,?)',((m,p,x) for p,x in deps.items()))
        pre={x[0] for x in docs.values() if x[2]<at(m)}
        write(target/f'gaps{m}.json',dict(xml_without_event=sorted(pre-s.keys()),unresolved=sorted(p for p,x in s.items() if x[0]=='uncertain'),collisions=sorted(p for p,x in s.items() if x[0]=='collision')))
        meta['scope'][m]=dict(diff=len(diff),state=Counter(x[0] for x in s.values()),xml_without_event=len(pre-s.keys()),by_range={})
        for k,lo in [('low',True),('high',False)]:
            u={p:x for p,x in ref.items() if (p<355)==lo}
            a=answers(u)
            meta['scope'][m]['by_range'][k]=dict(state=Counter(x[0] for x in u.values()),main_body=Counter(x[4] for x in u.values() if x[2]==0),scope=a['scope'],edited=len(a['edits']),unknown_edited=len(a['screen'][1]))
        print(m,answers(ref)['scope'],len(diff),flush=True)
    for start in STARTS:
        w=[x for x in rows if at(start)<=x[1]<at(start+90)]
        revisions=[x for x in w if x[2]=='rev']
        ids={x[6] for x in revisions}
        write(target/f'match{start}.json',[(x[0],x[3],x[6],evidence(x,docs)[0]) for x in revisions])
        meta['windows'][start]={}
        for k,lo in [('low',True),('high',False)]:
            subset=[x for x in w if (x[3]<355)==lo]
            pre={p for p,x in snapshots[start].items() if x[0]=='visible' and (p<355)==lo}
            changed={x[3] for x in subset}
            meta['windows'][start][k]=dict(events=Counter(x[2] for x in subset),affected=len(changed),pre_untouched=len(pre-changed),new_with_create=len({x[3] for x in subset if x[2]=='create'}-pre),revisions=Counter(evidence(x,docs)[0] for x in subset if x[2]=='rev'),xml_only_revisions=sum(1 for q in docs.values() if (q[0]<355)==lo and at(start)<=q[2]<at(start+90) and q[1] not in ids))
    d.commit();d.close()
    meta['reasons_at_06']=Counter(bad.values())
    meta['build_seconds']=time.perf_counter()-t0
    meta['db_bytes']=(target/'lab.db').stat().st_size
    write(target/'coverage.json',meta)
if __name__=='__main__':
    target=P/sys.argv[1];target.mkdir()
    run(target)
