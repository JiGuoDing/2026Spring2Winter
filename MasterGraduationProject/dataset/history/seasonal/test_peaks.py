"""Small exact counterexamples and release integration; no network activity."""
from datetime import date,datetime,timedelta
from unittest import TestCase
from unittest.mock import patch
from unified.sec import duckdb
from longscan.web import read
from seasonal import workflows as w,peaks,weekdays,peak_worker as worker,weekday_worker
from seasonal.peak_run import payload,week
from seasonal.catalog import build,OUT

START = date(2025,1,20)
AT = "2025-02-03T23:59:59Z"
DAY = timedelta(days=1)
CLOCK = datetime(2025,2,1)


class Traffic(TestCase):
    def setUp(self):
        self.c = duckdb.connect(config={"threads":1})
        self.addCleanup(self.c.close)
        self.c.execute("""create table web (page_id BIGINT,day_utc DATE,visits BIGINT,
                          hour_code VARCHAR,client VARCHAR,ready TIMESTAMP)""")

    def test_channels_ties_and_incomplete_day(self):
        rows = []
        raw = []
        for page in (11,9,2):
            for i,n in enumerate([2,4,7,8,11,80,80]):
                if page==2 and i==0:
                    continue
                d = START+i*DAY
                for m,code,client in [(n,f"X{n}","mobile-web"),(1,"W1","desktop")]:
                    rows.append([page,d,m,code,client,CLOCK])
                    raw.append((page,d,m,code))
                rows.append([page,d,2000,"A2000","mobile-app",CLOCK])
                rows.append([page,d,3000,"A3000","desktop",CLOCK+DAY])
                for invalid in (0,-1,None):
                    rows.append([invalid,d,i*3000,"B"+str(i*3000),"desktop",CLOCK])
        self.c.executemany("INSERT INTO web VALUES (?,?,?,?,?,?)",rows)
        args = dict(start=START,stop=START+7*DAY,asof=CLOCK)
        result,proof = worker.evaluate(self.c,payload()["sql"],args,True)
        rank = result[peaks.RANK]["rows"]
        self.assertEqual([r[0] for r in rank],[9,11])
        self.assertEqual(rank[0],[9,START+5*DAY,81,17,145,199])
        self.assertEqual(rank,worker.day_rank([r[:3] for r in raw]))
        expected = [[1,9,21,81,81],[2,11,21,81,81]]
        self.assertEqual(result[peaks.HOURS]["rows"],expected)
        self.assertEqual(worker.busiest(rank,raw),expected)
        self.assertIsNone(proof["upper"])

    def test_upper_bound_tie_is_not_certified(self):
        rows = [[i,None,10,2,18,20] for i in range(20)]
        self.assertFalse(worker.proves(rows,9))
        self.assertTrue(worker.proves(rows,8))
        self.assertFalse(worker.proves(rows[:19],8))

    def test_decoder_rejects_bad_hours_and_resolves_ties(self):
        rank = [[2,START,6]]
        for code in ("J4J2","Y6","A5"):
            with self.subTest(code=code),self.assertRaises(ValueError):
                worker.busiest(rank,[(2,START,6,code)])
        self.assertEqual(worker.busiest(rank,[(2,START,6,"A3X3")]),[[1,2,0,3,6]])

    def test_weekday_missing_is_not_zero(self):
        rank = [[3,str(START),6],[1,str(START),8],[2,str(START),12]]
        rows = [(p,START-7*i*DAY,i+4,f"A{i+4}","desktop",CLOCK)
                for p in (3,1) for i in range(1,5) if p!=3 or i!=2]
        rows.extend([(3,START-14*DAY,99,"X99","desktop",CLOCK+DAY),
                     (3,START-14*DAY,5,"X5","mobile-app",CLOCK),
                     (1,START-7*DAY,3,"A3","mobile-web",CLOCK)])
        self.c.executemany("insert into web values (?,?,?,?,?,?)",rows)
        out = weekday_worker.calculate(self.c,weekdays.SQL.read_text(encoding="utf8"),rank,CLOCK,True)
        self.assertEqual(out["rows"],[[1,3,5,None,7,8,3,None,None],[2,1,8,6,7,8,4,15,1],
                                      [3,2,None,None,None,None,0,None,None]])

    def test_release_and_permissions(self):
        self.assertEqual(week(date(2025,2,3))["start"],"2025-01-20")
        self.assertEqual(week(date(2025,2,4))["start"],"2025-01-27")
        with patch.object(peaks,"remote") as a,patch.object(weekdays,"remote") as b:
            for goal in (peaks.RANK,peaks.HOURS,weekdays.TOOL):
                with self.assertRaises(PermissionError):
                    w.execute(goal,peaks.SCOPE,{},AT,"gamma")
                for scope,params in [("other",{}),(peaks.SCOPE,{"ids":[1]}),(peaks.SCOPE,{"dates":[]})]:
                    with self.assertRaises(ValueError):
                        w.execute(goal,scope,params,AT,"alpha")
            a.assert_not_called()
            b.assert_not_called()

    def test_changed_parent_rejected(self):
        result = dict(verified=True,sql_calls=2,first=[[i] for i in range(1,21)],
                      second=[[i,21-i] for i in range(1,21)])
        with patch.object(weekdays,"execute",return_value=result),self.assertRaises(ValueError):
            w.execute(weekdays.TOOL,peaks.SCOPE,{},AT,"alpha")

    def test_catalog(self):
        data = build()
        self.assertEqual(data,read(OUT))
        self.assertEqual(set(data["followups"][peaks.RANK]),{peaks.HOURS,weekdays.TOOL})
        self.assertEqual((data["business_sql"],data["followup_goals"],data["new_requests"]),(98,20,0))
        self.assertEqual(sum(len(s)==1 for s in w.PATHS.values()),4)
