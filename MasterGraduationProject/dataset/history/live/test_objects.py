"""No workload or SSH needed for the object visibility and identity tests."""
import unittest

if __package__:
    from .objects_build import TYPES,duckdb,validate
else:
    from objects_build import TYPES,duckdb,validate


class TestObjectProjection(unittest.TestCase):
    def setUp(self):
        self.db=duckdb.connect(config={'threads':1,'temp_directory':''})
        self.addCleanup(self.db.close)
        for table,schema in TYPES.items():
            self.db.execute(f'create table {table} ({schema})')
        self.db.execute("""insert into pages values (1,'A',123,30,'not_covered','partial'),
            (2,'B',124,40,'text_checked','robust');
            insert into traffic select 1,d,d+interval 2 day,0 from
            generate_series(date '2025-01-17',date '2025-02-26',interval 1 day) x(d);
            insert into edits values (2,999,'2025-02-28 23:59:59',NULL)""")
        self.metadata={'spec':{'excluded':[3,8],'requested':2},
                       'daily':[[k,1,0] for k, in self.db.execute(
                           "select strftime(day_utc,'%Y%m%d') from traffic order by 1").fetchall()]}

    def test_missing_and_explicit_zero(self):
        data=validate(self.db,self.metadata)
        self.assertEqual(data['pages_without_visits'],1)
        self.assertEqual(data['complete_first_window'],1)
        self.assertEqual(data['pages_without_edits'],1)

    def test_reject_early_release(self):
        self.db.execute("update traffic set ready=ready-interval 1 hour")
        with self.assertRaises(AssertionError):validate(self.db,self.metadata)

    def test_reject_duplicate_facts_and_old_bounds(self):
        self.db.execute("insert into traffic from traffic limit 1")
        with self.assertRaises(AssertionError):validate(self.db,self.metadata)

    def test_reject_prior_range(self):
        self.db.execute("update pages set page_id=3 where page_id=2")
        with self.assertRaises(AssertionError):validate(self.db,self.metadata)

    def test_reject_future_edits(self):
        self.db.execute("update edits set ts='2025-03-01'")
        with self.assertRaises(AssertionError):validate(self.db,self.metadata)


if __name__=='__main__':unittest.main()
