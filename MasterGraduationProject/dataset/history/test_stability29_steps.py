"""All-step counterexamples. No experiment data are written or required."""
from unittest import TestCase, main

from stability29 import MODES, STATE, STRICT, STANDARD, REVIEW
from stability29_steps import Audit, matches, signatures, summarize
from test_stability29 import BASE, TARGET, pair


def step(tool, key, value=b"output", ok=True):
    return tool, {m:key for m in MODES}, value,ok


ONE = step("growth_top",b"one")
TWO = step("daily_coverage",b"two")


def process(old,new):
    a = Audit(14,STRICT)
    for x,steps,contract in [*old,new]:
        a.add(x,steps,contract)
    return a


class Steps(TestCase):
    def test_second_source_matches_first_target(self):
        a = process([(BASE,[ONE,TWO],1)], (TARGET,[TWO],2))
        self.assertEqual(a.groups["all/all"]["additional_cross_intent"],1)
        self.assertEqual(a.groups["all/all"]["first_first_cross_intent"],0)
        self.assertEqual(a.tools["1/daily_coverage"]["cross_intent_from_second"],1)

    def test_first_source_matches_second_target(self):
        a = process([(BASE,[TWO],1)], (TARGET,[ONE,TWO],2))
        self.assertEqual(a.groups["all/all"]["additional_cross_intent"],1)
        self.assertEqual(a.tools["2/daily_coverage"]["cross_intent_from_first"],1)
        self.assertEqual(a.groups["all/all"]["cross_intent_neither_rank"],1)

    def test_count_request_once_when_both_steps_match(self):
        a = process([(BASE,[ONE,TWO],1),(BASE,[ONE,TWO],1)], (TARGET,[ONE,TWO],2))
        g = a.groups["all/all"]
        self.assertEqual((g["cross_intent"],g["cross_intent_steps"],g["additional_cross_intent"]),(1,2,0))
        self.assertEqual(g["independent_both_new_whole_two_steps"],1)
        self.assertEqual(g["cross_intent_non_growth"],1)

    def test_whole_may_have_any_source_user(self):
        same = TARGET._replace(at=BASE.at)
        a = process([(BASE,[ONE],1),(same,[ONE,TWO],2)], (TARGET,[ONE,TWO],2))
        g = a.groups["all/all"]
        self.assertEqual((g["cross_intent"],g["earlier_whole"],g["cross_intent_new_whole_two_steps"]),(1,1,0))
        b = process([(BASE,[ONE],1),(same,[ONE,TWO],2)], (TARGET,[ONE,TWO],3))
        self.assertEqual(b.groups["all/all"]["cross_intent_new_whole_two_steps"],1)

    def test_causal_conditions(self):
        for src in (BASE._replace(at=TARGET.at),BASE._replace(action=REVIEW),
                    BASE._replace(status="denied"),BASE._replace(status="empty")):
            self.assertEqual(matches(TARGET,1,TWO,[(src,1,TWO[2])]),({},set()))
        same_user = BASE._replace(user=TARGET.user)
        same_intent = BASE._replace(intent=TARGET.intent)
        found,_ = matches(TARGET,1,TWO,[(same_user,1,TWO[2]),(same_intent,1,TWO[2])])
        self.assertIn("cross_user",found)
        self.assertNotIn("cross_intent",found)
        found,_ = matches(TARGET,1,TWO,[(BASE,1,b"other")])
        self.assertEqual(found,{"input_output_conflict":12})

    def test_source_cohort_availability(self):
        a = process([(BASE._replace(wave=14),[ONE,TWO],1)],(TARGET,[TWO],2))
        for key in ("cumulative/13","base_sources/13","cohort/13","within/13"):
            self.assertEqual(a.groups[key+"/all"]["cross_intent"],0)
        self.assertEqual(a.groups["all/all"]["cross_intent"],1)

    def test_empty_and_denied(self):
        empty = step("daily_coverage",b"two",ok=False)
        a = process([(BASE,[ONE,TWO],1),(BASE._replace(status="denied"),[],1)],(TARGET,[ONE,empty],2))
        g = a.groups["all/all"]
        self.assertEqual((g["requests"],g["denied"],g["executed_steps"],g["nonempty_steps"]),(3,1,4,3))
        self.assertEqual(g["cross_intent_steps"],1)
        self.assertEqual(a.tools["all/daily_coverage"]["empty_step"],1)

    def test_wiki_version_and_grants(self):
        _,t = pair()
        s = t["steps"][0]
        def keys(x=BASE,grants=("a",),**kwargs):
            return signatures(x,[dict(s,**kwargs)],grants)[0][1]
        self.assertNotEqual(keys()[STRICT],keys(input_snapshot="b")[STRICT])
        self.assertEqual(keys()[STANDARD],keys(input_snapshot="b")[STANDARD])
        self.assertNotEqual(keys(),keys(grants=("b",)))
        self.assertNotEqual(keys(),keys(x=BASE._replace(tenant="beta"),origin_tenant="beta"))
        self.assertRaises(ValueError,keys,origin_tenant="beta")
        self.assertNotEqual(keys(),keys(bindings={"k":3}))
        self.assertEqual(keys(),keys(host="gpu04",sql_ms=1000))

    def test_derived_binding(self):
        _,t = pair()
        s = t["steps"][0]
        child = dict(s,tool="daily_coverage",source_tool="growth_top",source_rows_sha256="original")
        def keys(**kwargs):
            return signatures(BASE,[s,dict(child,**kwargs)],["grant"])[1][1]
        self.assertNotEqual(keys(),keys(source_rows_sha256="other"))
        self.assertRaises(ValueError,keys,source_tool="other")

    def test_filing_visibility(self):
        def keys(x,suffix="xyz"):
            s = dict(status="ok",verified=True,sql_calls=1,tool="filings/latest_report",rows=[[1]],columns=["usd"],
                     bindings={"clock":x.at,"tenant":"alpha"},portfolio="top",portfolio_sha256="abc",
                     snapshot="filings-v2/2025-02-01/"+suffix,sql_sha256="c"*64,reference_sha256="a"*64)
            return signatures(x._replace(domain="filings"),[s],["grant"])[0][1]
        self.assertNotEqual(keys(BASE)[STRICT],keys(TARGET)[STRICT])
        self.assertNotEqual(keys(BASE)[STANDARD],keys(TARGET)[STANDARD])
        self.assertEqual(keys(BASE)[STATE],keys(TARGET)[STATE])
        self.assertNotEqual(keys(BASE)[STATE],keys(TARGET,"changed")[STATE])


if __name__ == "__main__":
    main()
