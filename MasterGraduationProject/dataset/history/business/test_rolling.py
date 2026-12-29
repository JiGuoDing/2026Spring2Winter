"""Rolling business checks. All artificial rows remain in an in-memory database."""
from datetime import date, datetime, timedelta
from pathlib import Path
import hashlib, json, re, unittest
from test_rules import HERE, duckdb
from rolling.reference import rolling_reference

folder = HERE/'rolling'
queries = {f.stem:f.read_text(encoding='utf8') for f in folder.glob('*.sql')}
def load(name):
    return json.loads((HERE.parent/'results'/(name+'.json')).read_bytes())

class Boundaries(unittest.TestCase):
    def test_order_missing_and_cutoffs(self):
        db=duckdb.connect(':memory:')
        self.addCleanup(db.close)
        db.execute("""create table pages(page_id int);insert into pages values (1),(2),(3),(4);
        create table sources(page_id int,ref_count int);insert into sources values (1,0),(2,null),(3,5);
        create table traffic(page_id int,day_utc date,visits int);
        create table edits(page_id int,ts timestamp,rev int)""")
        start=date(2025,1,1)
        seq={1:[0,1,3,4],2:[4,4,3,2],3:[1,None,2,3]}
        series=[(i,start+timedelta(days=j),v) for i,vs in seq.items() for j,v in enumerate(vs) if v is not None]
        events=[(1,datetime(2025,1,2,0)),(1,datetime(2025,1,2,1)),(1,datetime(2025,1,2,2,0,1)),
                (2,datetime(2025,1,1)),(2,datetime(2025,1,1)),(3,datetime(2025,1,3)),(4,datetime(2025,1,5))]
        db.executemany('insert into traffic values (?,?,?)',series)
        db.executemany('insert into edits values (?,?,?)',[(i,t,r) for r,(i,t) in enumerate(events)])
        p=dict(start='2025-01-01',split='2025-01-03',stop='2025-01-05',k=1,threshold=5)
        reference=rolling_reference(p,range(1,5),series,events,{1:0,2:None,3:5})
        self.assertEqual(reference['rank_turnover'],[(1,2,1),(2,1,2)])
        self.assertEqual(reference['paired_rises'],[(1,3,6)])
        self.assertEqual(reference['growth_streak'],[(1,'2025-01-01',4)])
        self.assertEqual(reference['edit_neighbors'][0],(1,'2025-01-02',0,3,3))
        self.assertEqual(len(reference['edit_neighbors']),3)
        self.assertIsNone(reference['edit_neighbors'][2][-1])
        self.assertEqual(reference['edit_clusters'][0][-1],2)
        self.assertEqual(reference['peak_overlap'],[(1,1,0),(2,2,1)])
        self.assertIn((0,0,1),reference['coverage_flow'])
        self.assertIn(('unknown',1,13),reference['attention_by_refs'])
        self.assertEqual(set(queries),set(reference))
        for name,sql in queries.items():
            with self.subTest(task=name):
                keys=set(re.findall(r'\$([a-z_]+)',sql))
                self.assertEqual(db.execute(sql,{k:p[k] for k in keys}).fetchall(),reference[name])

class Published(unittest.TestCase):
    def test_receipts(self):
        for name in ('queuehistory','queueaudit','tipaudit','windowcalc','windowaudit'):
            d=load(name+'564')['report']
            self.assertEqual(hashlib.sha256((HERE.parent/('node_'+name+'.py')).read_bytes()).hexdigest(),d['inputs']['script'])
            self.assertFalse(d['draw_allowed'] or d['sample_drawn'])
        a,b=[load(name+'564')['report'] for name in ('windowcalc','windowaudit')]
        self.assertEqual(a['inputs']['sql'],{k:hashlib.sha256(v.encode()).hexdigest() for k,v in queries.items()})
        helper='queries='+repr(dict(sorted(queries.items())))+'\n'+(folder/'reference.py').read_text(encoding='utf8')
        self.assertEqual(hashlib.sha256(helper.encode()).hexdigest(),a['inputs']['helper_sha256'])
        self.assertEqual(a['ledger'],b['inputs']['ledger'])
        self.assertEqual((len(queries),a['checks'],b['staged']),(8,448,112))
        for idx,n,gaps,boundary,internal in b['gaps']:
            self.assertEqual(gaps,boundary+internal)
            self.assertLessEqual(gaps,n)
        self.assertEqual(len(b['transitions']),16)
        self.assertTrue(all(x[2]==27 and 0<=x[3]<=27 for x in b['transitions']))

    def test_frame_accounting(self):
        q=load('queueaudit564')['report']
        tip=load('tipaudit564')['report']
        now=load('review_status564')
        prev=load('review_status540')
        self.assertEqual(q['inputs']['facts564'],load('queuehistory564')['report']['tables'])
        self.assertEqual(q['sha256'],tip['inputs']['classified'])
        self.assertEqual(now['all_queues'],prev['all_queues']+sum(q['incoming'].values())-sum(q['outgoing'].values()))
        self.assertEqual(sum(x[1] for x in q['groups']),now['all_queues'])
        self.assertEqual(sum(x[2] for x in q['groups']),now['fixed_2348']['unresolved'])
        self.assertEqual(sum(tip['reasons'].values()),dict((v,n) for v,n,*_ in q['groups'])['consistent_tip'])
        self.assertEqual([(x[0],x[1],x[2]) for x in q['heat']],[(x[0],x[1],x[4]) for x in tip['controls']])
        self.assertEqual(sum(x[1] for x in q['heat']),now['rows'])
        self.assertEqual(sum(x[2] for x in q['heat']),now['bodies']['text_checked'])

if __name__=='__main__':
    unittest.main()
