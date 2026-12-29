"""Boundary tests on fabricated receipts. No data files, work queues or models are changed."""
from datetime import datetime
from unittest import TestCase, main
from stability29 import Audit, Row, item, row_flags, flags, STANDARD, STRICT, STATE, REVIEW, PINS

T="2025-02-01T00:00:01Z"
BASE=Row(T,"alpha-a","alpha","lookup","growth_top","wiki","independent",12,
         "ok",False,b"input",b"out",b"global","","")
TARGET=BASE._replace(at="2025-02-01T00:00:04Z",user="alpha-b",intent="detail",wave=13,multi=True)
RULES=[("alpha","wiki",datetime(2025,2,1),datetime(2025,3,1))]


def matched(target,history,mode=STANDARD,size=13):
    first,within,_=row_flags(target,history,mode)
    return flags(target,first,within,size)


def pair():
    r=dict(at=T,id="old",user="alpha-a",tenant="alpha",scope="wiki",mode="daily",intent="lookup",
           steps=["growth_top"],object="screen",action="independent")
    s=dict(tool="growth_top",verified=True,status="ok",sql_calls=1,rows=[[1]],columns=["rank"],
           scope="screen",scope_size=3,scope_sha256="hh",origin_tenant="alpha",as_of="2025-02-01T00:00:00Z",
           snapshot="daily/screen/2025-02-01",input_snapshot="source-1",bindings={"k":1},
           sql_sha256=PINS["business/growth_top.sql"],reference_sha256="a"*64)
    return r,dict(status="ok",steps=[s])


class Tests(TestCase):
    def test_both_conditions_must_hold_on_one_record(self):
        mask=matched(TARGET,[BASE._replace(user=TARGET.user),BASE._replace(intent=TARGET.intent)])
        self.assertIn("cross_user",mask)
        self.assertNotIn("cross_intent",mask)

    def test_strict_order_and_source(self):
        for other in (BASE._replace(at=TARGET.at),BASE._replace(at="2025-02-01T00:00:05Z"),
                      BASE._replace(status="empty"),BASE._replace(status="denied"),
                      BASE._replace(action=REVIEW)):
            self.assertNotIn("any_prior",matched(TARGET,[other]))

    def test_target_indicators(self):
        mask=matched(TARGET,[BASE,BASE])
        self.assertIn("cross_intent_new_two_step",mask)
        self.assertIn("independent_both_cross_intent_new_two_step",mask)
        mask=matched(TARGET,[BASE._replace(action="resend")])
        self.assertIn("cross_intent",mask)
        self.assertNotIn("independent_both_cross_intent",mask)

    def test_existing_same_intent_rules_out_new(self):
        mask=matched(TARGET,[BASE._replace(intent="detail",user=TARGET.user),BASE])
        self.assertIn("cross_intent",mask)
        self.assertNotIn("cross_intent_new",mask)

    def test_not_result_only(self):
        changed=BASE._replace(output=b"other")
        mask=matched(TARGET,[changed])
        self.assertIn("input_output_conflict",mask)
        self.assertNotIn("any_prior",mask)

    def test_snapshot_variants(self):
        other=BASE._replace(strict=b"other")
        self.assertIn("cross_intent",matched(TARGET,[other]))
        self.assertNotIn("cross_intent",matched(TARGET,[other],STRICT))
        clock=BASE._replace(clock=T)
        self.assertIn("cross_intent",matched(TARGET,[clock],STATE))
        self.assertNotIn("cross_intent",matched(TARGET,[clock]))

    def test_source_wave_must_be_present(self):
        later=BASE._replace(wave=14)
        self.assertNotIn("cross_user",matched(TARGET,[later],size=13))
        self.assertNotIn("cross_user",matched(TARGET,[later],size=None))
        self.assertIn("cross_user",matched(TARGET,[later],size=14))

    def test_within_uses_only_own_wave(self):
        self.assertNotIn("cross_user",matched(TARGET,[BASE],size=None))
        self.assertIn("cross_user",matched(TARGET,[BASE._replace(wave=13)],size=None))

    def test_cumulative_rebuild_and_concentration(self):
        a=Audit(14)
        for r in [BASE._replace(wave=14),BASE._replace(wave=14,user="alpha-c"),TARGET]:
            a.add(r)
        groups,dist=a.result()
        d=groups[STANDARD]
        self.assertEqual(d["all/all"]["cross_intent"],1)
        self.assertEqual(d["cumulative/13/all"]["cross_intent"],0)
        self.assertEqual(d["cohort/13/all"]["cross_intent"],0)
        self.assertEqual(d["all_sources/13/all"]["cross_intent"],1)
        self.assertEqual(d["base_sources/13/all"]["cross_intent"],0)
        self.assertEqual(d["within/13/all"]["cross_intent"],0)
        self.assertEqual(d["week/4/filings"]["ok"],0)
        self.assertEqual(dist["wiki"]["groups"]["cross_intent"]["user"]["distinct"],1)
        self.assertEqual(dist["wiki"]["earlier_cross_users"],2)

    def test_review_may_use_yesterday(self):
        a=Audit(13)
        a.add(BASE)
        a.add(TARGET._replace(at="2025-02-02T00:00:00Z",action=REVIEW,origin_intent="lookup"))
        a.add(TARGET._replace(at="2025-02-03T00:00:00Z",action=REVIEW,origin_intent="lookup"))
        g=a.result()[0][STANDARD]["target/review/wiki"]
        self.assertEqual((g["requests"],g["cross_user"],g["other_intent_than_origin"]),(2,1,0))

    def test_receipt_boundaries(self):
        r,t=pair()
        s=t["steps"][0]
        k=item(r,t,12,RULES,{})
        def alter(**kwargs):
            return item(r,dict(t,steps=[dict(s,**kwargs)]),12,RULES,{})
        self.assertNotEqual(k.key,alter(bindings={"k":2}).key)
        self.assertNotEqual(k.key,alter(scope_sha256="new").key)
        self.assertNotEqual(k.output,alter(columns=["result"]).output)
        self.assertEqual(k.key,alter(input_snapshot="changed").key)
        self.assertNotEqual(k.strict,alter(input_snapshot="changed").strict)
        self.assertRaises(ValueError,alter,origin_tenant="beta")
        self.assertRaises(ValueError,alter,scope="all")
        self.assertRaises(ValueError,alter,as_of=T)
        self.assertRaises(ValueError,alter,verified=False)
        self.assertRaises(ValueError,item,r,t,12,[],{})

    def test_denied_and_empty_keep_denominators(self):
        r,t=pair()
        t["status"]="denied"
        t["steps"][0].update(status="denied",rows=[],sql_calls=0)
        x=item(r,t,12,[],{})
        a=Audit(12)
        a.add(x)
        a.add(x._replace(status="empty"))
        g=a.result()[0][STANDARD]["all/all"]
        self.assertEqual((g["requests"],g["denied"],g["empty"],g["cross_user"]),(2,1,1,0))


if __name__=="__main__":
    main()
