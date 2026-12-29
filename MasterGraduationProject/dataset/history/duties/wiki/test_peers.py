"""Run python -B -m unittest duties.wiki.test_peers from dataset/history."""
from datetime import date,datetime,time
from random import Random
import unittest
from unittest.mock import patch

from duties.wiki import peers as p,worker
from expanded.wiki import duckdb


class PublicInputs(unittest.TestCase):
    def test_dates_and_languages(self):
        for d in range(1,29):
            at = f"2025-02-{d:02}T00:00:00Z"
            if d<11:
                with self.assertRaises(ValueError):
                    p.latest(at)
                continue
            args = p.latest(at)
            self.assertEqual(args["week_start"],p.WEEKS[(d-11)//7])
            early = str(date.fromisoformat(args["week_start"])-7*p.DAY)
            prompt = p.text(p.TOOL,args,at,"beta")
            rank = p.text(p.RANK,args,at,"beta")
            for lang in ("zh","en"):
                self.assertTrue(prompt[lang].startswith(rank[lang]))
                self.assertIn(early,prompt[lang])

    @patch.object(p.prior,"execute",side_effect=AssertionError("Parent executed before access check"))
    def test_reject_untrusted_slots(self,old):
        at = "2025-02-25T07:59:59+08:00"
        for args in ({},dict(week_start="2025-02-03"),dict(week_start="2025-01-21"),
                     dict(week_start="2025-01-20",peer_ids=[3])):
            with self.assertRaises(ValueError):
                p.execute(p.TOOL,args,at,"alpha")
        with self.assertRaises(PermissionError):
            p.execute(p.TOOL,p.latest(at),at,"gamma")
        with self.assertRaises(ValueError):
            p.execute(p.TOOL,p.latest(at),at,"beta","all")
        old.assert_not_called()

    @patch.object(p,"remote",side_effect=AssertionError("No detail required"))
    @patch.object(p.prior,"execute")
    def test_empty_and_standalone(self,old,live):
        at = "2025-02-11T00:00:00Z"
        args = p.latest(at)
        old.return_value = dict(first=[],second=[],sql_calls=1,verified=True)
        self.assertIs(old.return_value,p.execute(p.RANK,args,at,"alpha"))
        self.assertEqual(p.execute(p.TOOL,args,at,"alpha")["status"],"empty_parent_skipped")
        live.assert_not_called()


class LocalBoundaries(unittest.TestCase):
    def setUp(self):
        self.start = date(2025,1,20)
        self.peak = self.start+6*p.DAY
        self.asof = datetime(2025,2,11)
        self.db = duckdb.connect(":memory:",config={"threads":1,"memory_limit":"96MB",
                                                     "max_temp_directory_size":"0B"})
        self.addCleanup(self.db.close)
        self.db.execute("""CREATE TABLE web(page_id BIGINT,day_utc DATE,client VARCHAR,visits BIGINT,ready TIMESTAMP);
                         CREATE VIEW prior_web AS SELECT * FROM web WHERE day_utc<'2025-01-20'""")
        self.sql = p.source.SQL.read_text(encoding="utf8")

    def add(self,page,match=10,prior=10,later=10,omit=()):
        def row(i,n,channel="desktop"):
            d = self.start+i*p.DAY
            return page,d,channel,n,datetime.combine(d+2*p.DAY,time())
        obs = [row(i,match if i<0 else prior if i<6 else later) for i in range(-7,21) if i not in omit]
        obs.extend([row(14,10000,"mobile-app"),row(6,50000),row(13,80000)])
        self.db.execute("INSERT INTO web SELECT unnest(?),unnest(?),unnest(?),unnest(?),unnest(?)",
                        [list(col) for col in zip(*obs,strict=True)])

    def query(self,ids,asof=None):
        return worker.calculate(self.db,self.sql,[[i,str(self.peak)] for i in ids],
                                self.start,asof or self.asof,True)["rows"]

    def test_ties_at_cutoff_no_replacement(self):
        for i in range(1,28):
            self.add(i,omit=(19,) if i==2 else ())
        target, = self.query([5])
        self.assertEqual(target[15],[i for i in range(1,22) if i!=5])
        self.assertEqual(target[6:15],[20,19,0,19,0,19,0,19,0])
        self.assertIsNone(target[18][1])
        self.db.execute("UPDATE web SET visits=0 WHERE day_utc>='2025-02-03' AND page_id=3")
        changed, = self.query([5])
        self.assertEqual(target[15:17],changed[15:17])
        self.assertEqual(changed[8:11],[0,18,1])
        self.assertEqual(changed[12:15],[1,18,0])

    def test_distances_signs_and_zero_denominators(self):
        self.add(10,match=10,prior=10,later=10)
        self.add(11,match=9,prior=9,later=10)
        self.add(9,match=11,prior=11,later=10)
        self.add(6,match=0,prior=0,later=20)
        self.add(7,omit=(-4,))
        self.add(0)
        target,missing = self.query([10,7])
        self.assertEqual(target[15],[9,11,6])
        self.assertEqual(target[6:15],[3,3,2,0,1,2,1,0,1])
        self.assertEqual(missing[3:15],[None,70,70,0,0,None,None,None,0,None,None,None])
        self.assertEqual(missing[15:],[[],[],[],[]])
        early, = self.query([10],datetime(2025,2,10,23,59,59))
        self.assertEqual(early[15],target[15])
        self.assertEqual(early[5:15],[None,3,0,None,None,None,0,None,None,None])

    def test_volume_bound_matches_exhaustive_order(self):
        rand = Random(24)
        for i in range(1,101):
            self.add(i,match=rand.randrange(70),later=rand.randrange(25))
        rank = [1,42,100,73]
        for row in self.query(rank):
            ordered = self.db.execute("""SELECT sum(visits),page_id FROM prior_web
                                       GROUP BY page_id ORDER BY 1,2""").fetchall()
            expected = sorted((abs(vol-row[3]),pid) for vol,pid in ordered if pid!=row[1])[:20]
            self.assertEqual(row[15],[i for _,i in expected])


@unittest.skipUnless((p.OUT/"manifest.json").is_file(),"Capture the batch first")
class SignedBatch(unittest.TestCase):
    def test_all_positions_and_time_bounds(self):
        data = p.verify()
        self.assertEqual(len(data["windows"]),3)
        report = p.read(p.OUT/"report.json")
        self.assertEqual(report["totals"]["positions"],60)
        self.assertEqual(report["prior_sign_disagreement"]["positions"],18)
        self.assertFalse(report["cache_measured"] or report["requests_generated"])
        for batch in data["windows"]:
            record = batch["record"]
            for day in record["days"]:
                self.assertLessEqual(datetime.strptime(day,"%Y%m%d").date()+2*p.DAY,
                                     date.fromisoformat(record["span"]["detail_asof"]))


if __name__=="__main__":
    unittest.main()
