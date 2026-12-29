"""Regression fixtures for as-of tie handling. Never included in business data."""
from latest import db,collapse,months
def check():
    assert len(list(months()))==289 and list(months())[:3]==['2025-01','2024-12','2024-11']
    c=db(threads=1,limit='200MB')
    c.execute("""create temp table pending(page_id int,ts timestamp,title varchar,ns int,entity varchar,
           action varchar,rev bigint,last_transition timestamp,suspect_creation bigint)""")
    def add(k,evt='revision',act='create',name='Name',ns=0,rev=1,past=None,future=0):
        c.execute("insert into pending values(?,'2025-01-31 23:59:59',?,?,?,?,?,?,?)",
             [k,name,ns,evt,act,rev if evt=='revision' else None,past,future])
    add(1);add(1,'page','create');add(1,'page','create-page')
    add(2);add(2,'page','delete')
    add(3);add(3,rev=2)
    add(4,'page','delete')
    add(5,name='A');add(5,'page','create',name='B')
    add(6,ns=1);add(7,past='2025-01-01');add(8,future=1)
    add(9,'page','move');add(10,'page','create');add(11,ns=None)
    collapse(c)
    result=c.execute('select page_id,observation from classified order by page_id').fetchall()
    assert dict(result)=={1:'observed_main',2:'conflict',3:'conflict',4:'delete',5:'unknown_name',
                        6:'other_namespace',7:'prior_transition',8:'creation_anomaly',9:'transition',
                        10:'no_revision',11:'unknown_name'}
    assert c.execute('select title from classified where page_id=5').fetchone()==(None,)
    assert c.execute('select rev from classified where page_id=3').fetchone()==(None,)
    print('PASS: 11 observation cases, 289 consecutive months')
    c.close()
if __name__=='__main__':check()
