"""CPU-only checks for latest-second projection and all signed local rows."""
from collections import Counter
import unittest

import tail_projection as t


class ProjectLatest(unittest.TestCase):
    def test_tied_and_older_parts_and_history(self):
        with t.open_db() as c:
            c.execute("""create table raw as select page_id,rev,ts::timestamp ts,0::bigint parent,
                 99::bigint nbytes,'ok' quality,'hash' digest,'no_directive' kind,source_job,
                 'archive' source_file,'host' host,'revision_piece' raw_scope from
                 (values (123,99,'2024-02-01 00:00:00','p03'),(123,5,'2025-01-31 23:59:59','p10'),
                         (123,7,'2025-01-31 23:59:59','p04'),(456,42,'2024-01-01 00:00:00','p09'),
                         (580,2,'2024-01-01 00:00:00','p11')) a(page_id,rev,ts,source_job);
               create table split as select * from (values
                  (123,'split_history_checked',''),(456,'pending',''),(580,'split_history_flagged','cycle'))
                  b(page_id,history_state,history_flags)""")
            t.project(c)
            self.assertEqual(t.relation(c,'''select page_id,rev,ties,opening_state,is_representative,history_flags
                               from opening order by page_id,rev'''),
                       [(123,5,2,'time_tie',True,''),(123,7,2,'time_tie',False,''),
                        (580,2,1,'readable_no_directive',True,'cycle')])

    def test_conflicting_revision_rejected(self):
        with t.open_db() as c:
            c.execute('create table raw as from (values (101,20),(102,20)) t(page_id,rev)')
            with self.assertRaises(ValueError):
                t.zero(c,'select rev from raw group by 1 having count(*)<>1')


@unittest.skipUnless(t.OUT.exists(),'final projection pending')
class FinalEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report=t.load(t.OUT)
        cls.db=t.open_db()
        for name,item in cls.report['files'].items():
            path=t.D/item['path']
            assert t.sha(path)==item['sha256']
            cls.db.read_parquet(path.as_posix()).create_view(name)

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def query(self,sql):
        return t.relation(self.db,sql)

    def test_immutable_sources(self):
        r=self.report
        self.assertEqual((r['tail_archives'],r['legacy_archives'],r['split_count']),(339,2,61))
        self.assertEqual((r['prior_ledger']['rows'],r['prior_ledger']['conflicts']),(60064336,0))
        self.assertFalse(r['draw_allowed'] or r['integrated'] or r['membership_changed'] or r['sample_drawn'])
        self.assertEqual(len(r['sources']),341)
        self.assertTrue(all(t.sha(t.D/k)==v for k,v in r['pins'].items()))
        for page,details in r['split_pages'].items():
            self.assertEqual(t.sha(t.R/'tail_split3108'/(page+'.json')),details['sha256'])
        counts=dict(self.query('select source_job,count(*) from opening group by 1'))
        self.assertEqual(sum(v['opening_rows'] for v in r['sources'].values()),r['raw_rows'])
        for job,details in r['sources'].items():
            self.assertEqual(details['retained_rows'],counts.get(job,0))

    def test_every_latest_second_tie_retained(self):
        r=self.report
        self.assertEqual(self.query('''select count(*),count(distinct rev),count(distinct page_id),
             countif(is_representative),sum(ties) filter(where is_representative),
             countif(ts is null or ts>='2025-02-01') from opening'''),
             [(r['opening_rows'],r['opening_rows'],r['opening_pages'],r['opening_pages'],r['opening_rows'],0)])
        self.assertEqual(self.query('''select page_id from opening group by page_id having
             min(ts)<>max(ts) or count(*)<>min(ties) or min(ties)<>max(ties) or
             countif(is_representative)<>1 or min(rev)<>min(rev) filter(where is_representative)'''),[])
        self.assertEqual(self.query("select count(*),count(distinct page_id) from opening where scope='legacy'"),
                         [(79675,79655)])

    def test_no_p06_reinsertion(self):
        self.assertEqual(self.query("""select page_id,rev,source_job,scope,opening_state,history_state,history_flags
               from opening where page_id between 4831233 and 4848917"""),
                [(4848272,1273142803,'tail29_001','split_page','readable_no_directive',
                  'split_history_flagged','unreadable_body')])
        self.assertEqual(self.query("""select count(*) from opening where source_job='p06'"""),[(0,)])

    def test_review_keeps_uncovered_rows(self):
        self.assertEqual(self.query("""select need,count(*),count(distinct page_id),countif(in_projection_range)
               from review group by 1 order by 1"""),[('pending',195312,195312,161865),('review',3869,3869,12)])
        outcomes={}
        for need,outcome,n in self.query('select need,comparison,count(*) from review group by all'):
            outcomes.setdefault(need,Counter())[outcome]=n
        self.assertEqual(outcomes,self.report['comparisons'])
        self.assertEqual(self.query("""select count(*) from review where not in_projection_range
                       and (comparison<>'not_targeted' or rev is not null)"""),[(0,)])


if __name__=='__main__':
    unittest.main()
