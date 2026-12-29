"""In-memory graph and opening-snapshot tests plus receipt accounting."""
import hashlib,json,re,unittest
from test_rules import HERE,duckdb
from relations.reference import relation_answers

folder=HERE/'relations'
queries={f.stem:f.read_text(encoding='utf8') for f in sorted(folder.glob('*.sql'))}

def report(name):
    return json.loads((HERE.parent/'results'/(name+'.json')).read_bytes())['report']

class Relations(unittest.TestCase):
    def test_graph_and_missing_observations(self):
        c=duckdb.connect(':memory:')
        self.addCleanup(c.close)
        c.execute("""set threads=1;
        create table pages(page_id int,title varchar,body varchar);
        insert into pages values (1,'A','text_checked'),(2,'B','text_checked'),
            (3,'C','text_checked'),(4,'D','not_covered'),(5,'E','text_checked');
        create table sources(page_id int,parsed varchar);
        insert into sources values (1,'ok'),(2,'ok'),(3,'ok'),(5,'ok');
        create table tokens(page_id int,kind varchar,target varchar);
        insert into tokens values (1,'link','A'),(1,'link','B'),(1,'link','B'),(2,'link','A'),
          (2,'link','C'),(3,'link','D'),(3,'link','missing'),(1,'link','missing'),
          (1,'category','X'),(1,'category','X'),(2,'category','X'),(2,'category','Y'),
          (3,'category','Y'),(5,'category','X');
        create table edits(page_id int,ts timestamp);
        insert into edits values (1,'2025-01-01'),(2,'2025-01-02'),(2,'2025-01-02 01:00'),(3,'2025-01-03');
        create table traffic(page_id int,day_utc date,visits int);
        insert into traffic values (1,'2025-01-01',0),(1,'2025-01-02',10),
          (2,'2025-01-01',2),(2,'2025-01-02',2),(3,'2025-01-02',10000),
          (4,'2025-01-01',1),(4,'2025-01-02',6),(5,'2025-01-01',3),(5,'2025-01-02',3)""")
        p=dict(start='2025-01-01',split='2025-01-02',stop='2025-01-03',k=5,min_members=2)
        data={t:c.execute('from '+t).fetchall() for t in ['sources','tokens','traffic','edits']}
        data.update(checked={1,2,3,5},pages=c.execute('select page_id,title from pages').fetchall())
        expected=relation_answers(data,p)
        self.assertEqual(expected['reciprocal_links'],[(1,2)])
        self.assertEqual(expected['two_hop_gap'],[(1,3,1),(2,4,1)])
        self.assertEqual(expected['topic_visits'],[('X',3,3,20)])
        self.assertEqual(expected['topic_edit_concentration'],[('X',3,2,3,2)])
        # Target-name counts include self references. Internal two-hop paths exclude them.
        self.assertEqual(expected['shared_targets'],[('A',2,2),('missing',2,2)])
        self.assertEqual(expected['leader_link_evidence'],[(1,10,3,1),(4,5,None,None),(2,0,2,2),(5,0,0,0)])
        self.assertEqual(set(queries),set(expected))
        for key,sql in queries.items():
            with self.subTest(name=key):
                params={x:p[x] for x in set(re.findall(r'\$([a-z_]+)',sql))}
                self.assertEqual(c.execute(sql,params).fetchall(),expected[key])
    def test_receipts(self):
        a,b=report('relations588'),report('relationaudit588')
        self.assertEqual(a['cases'],b['inputs']['relation_rows'])
        self.assertEqual(a['inputs']['sql'],{k:hashlib.sha256(v.encode()).hexdigest() for k,v in queries.items()})
        helper='queries='+repr(queries)+'\n'+(folder/'reference.py').read_text(encoding='utf8')
        self.assertEqual(a['inputs']['helper_sha256'],hashlib.sha256(helper.encode()).hexdigest())
        self.assertEqual(sum(x[1] for x in a['edge_reach']),sum(x[1] for x in b['counts']))
        self.assertEqual(sum(x[3] for x in b['counts']),report('bizsource420')['tokens']['link'])
        self.assertEqual(a['matched'],16)
        self.assertEqual(b['staged'],6)
        self.assertFalse(a['draw_allowed'] or b['draw_allowed'])
    def test_lifecycle_counts(self):
        a,b=report('lifecross588'),report('logowners588')
        self.assertEqual(sum(x[1] for x in a['xml']),a['fixed'])
        self.assertEqual(a['fixed'],report('exclusion588')['fixed']['unresolved'])
        self.assertEqual(a['tables'],b['inputs']['tables'])
        self.assertEqual({x[0]:x[2] for x in a['operations']},{x[0]:x[1] for x in b['operations']})
        self.assertTrue(all(total==unique+conflict for _,total,unique,conflict in b['operations']))
        self.assertEqual(sum(x[1] for x in b['moves']),next(x[2] for x in a['operations'] if x[0]=='move'))
        self.assertEqual(a['pairs'][2],b['paired'][0])
        self.assertFalse(a['eligibility_changed'] or b['eligibility_changed'])

if __name__=='__main__':
    unittest.main()
