"""Boundary fixtures exercise only memory tables, with no writes to either historical store."""
import unittest,json
from datetime import date,datetime
from test_rules import HERE,duckdb
from filings.reference import answers,execute,load,run_sql,install_policy
from filings.check import inputs,verify,OUTPUT

SCRIPTS={p.stem:p.read_text(encoding='utf8') for p in sorted((HERE/'filings').glob('*.sql'))}

class FilingChecks(unittest.TestCase):
    def setUp(self):
        self.db=duckdb.connect(':memory:',config={'threads':1})
        self.addCleanup(self.db.close)
        install_policy(self.db,[['alpha','filings','2025-02-01','2025-03-08'],
                                ['beta','filings','2025-02-01','2025-02-22'],
                                ['beta','wiki','2025-02-01','2025-03-08']])
        self.db.execute("""create table filing(accession varchar,cik varchar,symbol varchar,period date,ready timestamp);
            insert into filing values ('old','1','A','2023-12-31','2024-02-01'),
                ('new','1','A','2024-12-31','2025-02-22'),('later','1','A','2025-12-31','2026-02-22'),
                ('other','2','B','2024-12-31','2025-02-15');
            create table question_ref(qid varchar,accession varchar,ref_count int,matched int);
            insert into question_ref values ('q1','old',2,2),('q2','old',1,0),('q3','later',1,1);
            create table amendment(original varchar,ready timestamp);
            insert into amendment values ('new','2025-02-23'),('other','2025-05-10');
            create table fact(accession varchar,tag varchar,start_day date,end_day date,span varchar,
                has_dimensions boolean,unit varchar,scaled varchar,status varchar);
            insert into fact
            select d.accession,'us-gaap:'||v.tag,d.period,d.period,'instant',false,'iso4217:USD',v.amount,'parsed'
            from filing d join (values ('old','Assets','100'),('old','AssetsCurrent','40'),
                ('new','Assets','120'),('new','Assets','120'),('new','AssetsCurrent','50'),
                ('new','LiabilitiesCurrent','15'),('new','Liabilities','30'),('new','Liabilities','31'),
                ('other','Assets','150'),('other','AssetsCurrent','35'),('other','LiabilitiesCurrent','0'),
                ('later','Assets','99999')) v(acc,tag,amount) on d.accession=v.acc;
            insert into fact values
                ('new','us-gaap:Assets','2023-12-31','2023-12-31','instant',false,'iso4217:USD','0','parsed'),
                ('new','us-gaap:Assets','2024-12-31','2024-12-31','instant',true,'iso4217:USD','20','parsed'),
                ('new','us-gaap:Assets','2024-12-31','2024-12-31','instant',false,'iso4217:EUR','30','parsed'),
                ('new','us-gaap:Assets','2024-12-31','2024-12-31','duration',false,'iso4217:USD','40','parsed')""")
        self.p=dict(clock=datetime(2025,2,22),tenant='alpha',report_day=date(2024,12,31),days=7,k=5)

    def compare(self,**p):
        bound=dict(self.p,**p)
        expected=answers(load(self.db),bound)
        actual=execute(self.db,SCRIPTS,bound)
        self.assertEqual(expected,actual)
        return actual

    def test_visibility_period_and_evidence(self):
        early=self.compare(clock=datetime(2025,2,21,23,59,59))
        self.assertEqual(early['latest_report'][0][3],'old')
        self.assertEqual(early['question_versions'],[('1','old',False,True,2,3,2)])
        result=self.compare()
        self.assertEqual(result['publication_batches'],[(datetime(2025,2,22),'annual',1,1)])
        self.assertEqual(result['latest_report'][0][3],'new')
        self.assertEqual(result['question_versions'],[('1','old',False,False,2,3,2)])
        self.assertEqual(result['working_capital'],[('1','new',50,15,35),('2','other',35,0,35)])
        self.assertEqual(result['asset_changes'][0][-3:],(120,100,20))
        self.assertEqual(result['current_share'][0][-2:],(200,12000))
        self.assertEqual(result['ranked_evidence'][0],('1','new',35,120,None,0))
        self.assertEqual(self.compare(k=1)['working_capital'],[('1','new',50,15,35)])

    def test_amendment_after_publication_no_stale_fallback(self):
        amended=self.compare(clock=datetime(2025,2,23))
        self.assertEqual(amended['latest_report'][0][3::2],('new',True))
        self.assertEqual(amended['period_coverage'][-1],(date(2024,12,31),2,1,1,0,1))
        self.assertEqual(amended['asset_changes'][0][-3:],(None,100,None))
        self.assertEqual(amended['current_share'],[])
        self.assertEqual(amended['working_capital'],[('2','other',35,0,35)])
        self.assertEqual(amended['publication_batches'][-1],(datetime(2025,2,23),'amendment',1,1))

    def test_zero_denominator_and_unparseable_usd(self):
        self.db.execute("""insert into fact values
            ('new','us-gaap:AssetsCurrent','2024-12-31','2024-12-31','instant',false,'iso4217:USD','2.5','parsed'),
            ('other','us-gaap:LiabilitiesCurrent','2024-12-31','2024-12-31','instant',false,'iso4217:USD',null,'nil')""")
        self.assertEqual(self.compare()['working_capital'],[])
        self.db.execute("""insert into filing values ('past','2','B','2023-12-31','2024-01-01');
            insert into fact values
            ('past','us-gaap:Assets','2023-12-31','2023-12-31','instant',false,'iso4217:USD','0','parsed'),
            ('past','us-gaap:AssetsCurrent','2023-12-31','2023-12-31','instant',false,'iso4217:USD','2','parsed')""")
        self.assertEqual(self.compare()['current_share'],[])

    def test_tenant_cutoff(self):
        self.assertTrue(self.compare(tenant='beta',clock=datetime(2025,2,21,23,59,59))['latest_report'])
        for params in [dict(tenant='beta'),dict(tenant='unknown'),dict(clock=datetime(2025,3,8))]:
            with self.assertRaises(PermissionError):
                self.compare(**params)
            for sql in SCRIPTS.values():
                self.assertEqual(run_sql(self.db,sql,dict(self.p,**params)),[])
        for params in [dict(k=0),dict(k=True),dict(days=-1),dict(report_day='2024-12-31')]:
            with self.assertRaises(ValueError):
                execute(self.db,SCRIPTS,dict(self.p,**params))

    def test_report_integrity(self):
        args,queries,source,_=inputs()
        report=json.loads(OUTPUT.read_bytes())['report']
        verify(report,args,source)
        self.assertEqual(queries,SCRIPTS)
        self.assertEqual(report['comparisons'],296)

if __name__=='__main__':
    unittest.main()
