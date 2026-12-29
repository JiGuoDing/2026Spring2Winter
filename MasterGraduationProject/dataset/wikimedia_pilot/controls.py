"""Controlled checks, not historical cases or latency samples."""
from service import *
from build import replay,baseline,answers,choose
import sys
def check(dst):
    fixtures()
    db=ro(dst/'lab.db')
    for m in POINTS:
        ref=json.loads((dst/f'ref{m}.json').read_text(encoding='utf8'))
        for t in ('scope','edits','screen','markers'):
            assert read(db,m,t,'A')==ref[t],(m,t)
        assert read(db,m,'one','B')==read(db,m,'one','A')
        assert read(db,m,'private','B')=='DENIED'
        assert not authorized('B',['page:75994484'])
        assert not authorized('B',['page:75901582'])
        assert read(db,m,'screen','B')=='DENIED'
    db.set_progress_handler(lambda:1,1)
    try:read(db,30,'scope','A')
    except sqlite3.OperationalError as e:assert 'interrupted' in str(e)
    else:raise ValueError('deadline did not interrupt')
    finally:db.set_progress_handler(None,0)
    assert read(db,0,'edits','A')==[]
    rows=[];docs={}
    def event(p,m,kind,r,a,n,ns=0):
        t=at(m)
        rows.append((len(rows),t,kind,p,'Title'+str(p),ns,r,a,n,'1',t))
        if n>=0 and kind=='rev':
            docs[r]=(p,r,t,a,'empty' if n==0 else 'ok',n,n,n,'1')
    event(10,10,'rev',101,0,9)
    event(11,10,'rev',201,0,8,118)
    event(12,10,'rev',301,0,0)
    event(13,10,'rev',401,0,8)
    event(14,10,'rev',501,0,8)
    event(15,10,'rev',601,0,8)
    event(10,30,'rev',102,101,-1)
    event(11,45,'move',0,0,-1)
    event(13,45,'rev',402,401,9)
    event(14,45,'rev',502,501,1)
    event(14,45,'rev',503,501,2)
    event(15,45,'rev',603,602,2)
    event(15,45,'rev',602,601,1)
    event(10,60,'rev',103,102,10)
    s={};replay(rows,docs,s)
    for m in [30,60,90]:
        assert baseline(rows,m,docs)==s[m]
        assert baseline([x for x in rows if x[1]<at(m)],m,docs)==s[m]
    assert [s[m][10][5] for m in (30,60,90)]==[9,None,10]
    assert s[30][12][5]==0 and s[60][10][4]=='unmatched'
    assert s[30][11][2]==118 and s[60][11][2]==0 and s[60][11][6]==1
    assert s[30][13][5]==8 and s[60][13][5]==9
    assert s[60][14][0]=='uncertain' and s[60][15][3]==603
    collision=[rows[0],(90,at(10),'rev',99,'Title10',0,999,0,0,'1',at(10))]
    tied=[rows[0],(91,at(10),'delete',10,'Title10',0,0,0,0,'',at(10))]
    for data,label in [(collision,'collision'),(tied,'uncertain')]:
        replay(data,docs,s)
        assert s[30]==baseline(data,30,docs) and s[30][10][0]==label
    write(dst/'controls.json',dict(snapshot_tool_checks=32,fixture_results=['8/9/10','empty','missing','cutoff','new_member','changed_still_eligible','tie_unresolved','ordered_chain','future_prefix','denial','tenant_shared_page','empty_list','sqlite_interrupt','title_collision','delete_tie']))
if __name__=='__main__':check(P/sys.argv[1])
