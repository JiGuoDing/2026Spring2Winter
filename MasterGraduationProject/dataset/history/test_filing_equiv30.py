"""Boundaries and data leakage tests for the signed filing bundle. Read-only."""
from copy import copy
from datetime import datetime
from unittest import TestCase,main

from filing_equiv30 import FilingKeys,MODES,ROLLING,fp,utc
from filing_equiv30_boundaries import LATEST,synthetic
from filing_equiv30_audit import Prior

EARLY = "2025-02-01T00:00:00Z"
LATE = "2025-02-01T23:59:59Z"
NEXT = "2025-02-02T00:00:00Z"
UNP = "2025-02-08T00:00:00Z"


class Filing(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = FilingKeys()

    def keys(self,at=EARLY,owner="alpha",group="all",tool=LATEST,index=None,**params):
        obj = dict(at=at,tenant=owner,mode="filings",object=group,scope="filings")
        return (index or self.index).keys(obj,tool,dict(clock=at,tenant=owner,**params))

    def test_manifest(self):
        self.assertEqual(len(self.index.sql),18)
        self.assertIsNone(self.keys(tool="filings/unknown"))
        self.assertRaises(ValueError,self.keys,result=[1])

    def test_clock_and_dates(self):
        a,b,c = self.keys(),self.keys(LATE),self.keys(NEXT)
        self.assertNotEqual(a["literal"],b["literal"])
        self.assertEqual(a["verified"],b["verified"])
        self.assertNotEqual(a["verified"],c["verified"])
        self.assertEqual(a["event"],c["event"])
        self.assertNotEqual(c["event"],self.keys(UNP)["event"])

    def test_time_zone_and_precision(self):
        for at in ("2025-02-01T00:00:00+00:00","2025-02-01T00:00:00.000Z","2025-02-01 00:00:00",
                   "2025-02-30T00:00:00Z"):
            self.assertRaises(ValueError,self.keys,at)
        self.assertNotEqual(fp([[2**54+1]]),fp([[2**54]]))
        self.assertNotEqual(fp([[False]]),fp([[0]]))
        self.assertNotEqual(fp([[None]]),fp([[0]]))

    def test_tenant_and_expiry(self):
        self.assertNotEqual(self.keys(),self.keys(owner="beta"))
        self.assertIsNotNone(self.keys("2025-02-21T23:59:59Z","beta"))
        self.assertIsNone(self.keys("2025-02-22T00:00:00Z","beta"))
        self.assertIsNone(self.keys(owner="other"))
        self.assertIsNone(self.keys("2025-03-01T00:00:00Z"))
        self.assertIsNone(self.keys("2025-01-31T23:59:59Z"))

    def test_renewed_grant(self):
        other = copy(self.index)
        other.rules = [("alpha",utc(EARLY),utc(NEXT)),("alpha",utc(NEXT),utc(UNP))]
        self.assertNotEqual(self.keys(index=other)["event"],self.keys(NEXT,index=other)["event"])

    def test_no_status_or_future_input(self):
        r = dict(at=EARLY,tenant="alpha",mode="filings",object="all",scope="filings")
        bindings = dict(tenant="alpha",clock=EARLY)
        other = synthetic(self.index,(utc(NEXT),"annual","new","0001283699","2024-12-01"))
        self.assertEqual(self.index.keys(r,LATEST,bindings),other.keys(r,LATEST,bindings))
        self.assertEqual(self.keys(),self.index.keys(dict(r,rows=["future"],status="denied",steps=["other"],
                                                          reference_sha256="ignored"),LATEST,bindings))
        self.assertNotEqual(self.keys(NEXT),self.keys(NEXT,index=other))

    def test_authorized_scopes_and_order(self):
        p = self.index.prepare(dict(at=EARLY,tenant="alpha",mode="filings",object="all",scope="filings"),
                               LATEST,dict(tenant="alpha",clock=EARLY))
        pairs = sorted(p.state.owners)[:2]
        tool = "filings/balance_for_reports"
        self.assertNotEqual(self.keys(tool=tool,reports=pairs),self.keys(tool=tool,reports=pairs[::-1]))
        self.assertIsNone(self.keys(tool=tool,reports=[]))
        self.assertRaises(ValueError,self.keys,tool=tool,reports=pairs+pairs)
        self.assertRaises(ValueError,self.keys,tool=tool,reports=pairs,group="company_tmus")
        self.assertRaises(ValueError,self.keys,tool=tool,reports=[["0000100885","0000100885-25-000042"]])
        self.assertNotEqual(self.keys(group="company_unp"),self.keys(group="company_tmus"))

    def test_inputs_retained(self):
        self.assertNotEqual(self.keys(tool=ROLLING,days=1),self.keys(tool=ROLLING,days=2))
        self.assertRaises(ValueError,self.keys,tool=ROLLING,days=True)
        self.assertRaises(ValueError,self.keys,tool=ROLLING,days=0)
        self.assertRaises(ValueError,self.keys,tool=ROLLING,days=1.0)

    def test_strict_rolling_exit(self):
        a = self.keys(LATE,group="company_tmus",tool=ROLLING,days=1)
        b = self.keys(NEXT,group="company_tmus",tool=ROLLING,days=1)
        self.assertNotEqual(a["event"],b["event"])
        c = self.keys(LATE,group="company_tmus",tool=ROLLING,days=2)
        d = self.keys(NEXT,group="company_tmus",tool=ROLLING,days=2)
        self.assertEqual(c["event"],d["event"])

    def test_intraday_expiry_same_snapshot_is_insufficient(self):
        other = synthetic(self.index,(utc("2025-02-02T12:00:00Z"),"annual","new","0001283699","2024-12-01"))
        a,b = (self.keys(t,index=other,tool=ROLLING,days=1) for t in
               ("2025-02-03T11:59:59Z","2025-02-03T12:00:00Z"))
        self.assertEqual(a["same_snapshot"],b["same_snapshot"])
        for mode in ("event","verified"):
            self.assertNotEqual(a[mode],b[mode])

    def test_amendment(self):
        other = synthetic(self.index,(utc("2025-02-01T12:00:00Z"),"amendment","0001283699-25-000012","new",""))
        self.assertNotEqual(self.keys(index=other)["verified"],self.keys(LATE,index=other)["verified"])

    def test_period_specific_response_to_a_real_new_release(self):
        from filing_equiv30_boundaries import Backend,TOP,closing,compare
        # UNP's new annual report is for 2024. The full portfolio version also
        # changes on the 2023 question, so one identical result is missed safely.
        with closing(Backend()) as backend:
            for end,rows,equal in (("2023-12-31",[10,10],True),("2024-12-31",[3,4],False)):
                check = compare(self.index,backend.db,TOP,"2025-02-07T23:59:59Z",UNP,
                                dict(k=10,report_day=end))
                self.assertEqual(check["rows"],rows)
                self.assertEqual(check["equal_output"],equal)
                self.assertFalse(check["equal_keys"]["event"])

    def test_one_prior_must_supply_both_conditions(self):
        p = Prior()
        r = dict(id="r",intent="a",user="u")
        p.add(dict(r,intent="b"),b"a")
        p.add(dict(r,user="v"),b"a")
        self.assertEqual(p.flags(r),{"prior","cross_user"})
        p.add(dict(r,intent="b",user="v"),b"b")
        self.assertIn("cross_intent",p.flags(r))
        self.assertTrue(p.conflict)


if __name__=="__main__":
    main()
