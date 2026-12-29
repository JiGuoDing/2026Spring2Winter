from copy import deepcopy
from datetime import date,timedelta
from unittest import TestCase
from track.policy import START,DAY,plan
from continuation import workflows as w

def entry(key='a',domain='wiki',tenant='alpha',day=1):
    pages=domain=='wiki'
    intent='growth_calendar' if pages else 'filings/capital_ratios'
    tool=w.wiki.PARENT if pages else w.finance.PARENT
    second='wiki_calendar' if pages else 'filings/liquidity_for_reports'
    r=dict(id=key,tenant=tenant,user=tenant+'-001',at='2025-02-%02dT13:00:00Z'%day,topic='coverage',
           object='all',scope=domain,language='zh',intent=intent,action='independent',steps=[tool,second],
           params=dict(k=10,width_days=3) if pages else dict(k=5,report_day='2023-12-31'))
    step=dict(tool=tool,verified=True,rows=[[8,1,9,8]] if pages else [['100','ABC',7,2,5]],
              status='ok',sql_calls=1,reference_sha256='ranking')
    return r,dict(id=key,at=r['at'],steps=[step,dict(tool=second,verified=True,status='ok')],status='ok')

def calendar():
    return {d:dict(ready=str(d)+'T00:00:00Z',stat_day=str(d-2*DAY))
            for d in (START+i*DAY for i in range(28))}

def reports(*days):
    return {date(2025,2,i):{'100':dict(ready='2025-02-%02dT00:00:00Z'%i)} for i in days}

class TestDuties(TestCase):
    def run_cases(self,*pairs,releases=None):
        return plan(pairs,releases or {},calendar())

    def test_follow_day(self):
        added,cases,_=self.run_cases(entry())
        self.assertEqual(len(added),1)
        self.assertEqual(added[0]['at'][:13],'2025-02-02T08')
        self.assertEqual(added[0]['case_source'],'a')
        self.assertIsNone(added[0]['parent'])
        self.assertNotIn(added[0]['at'],added[0]['text'])
        self.assertEqual(cases[0]['trigger']['stat_day'],'2025-01-31')

    def test_only_delivery_duty(self):
        r,t=entry()
        r['intent']='growth_top'
        self.assertEqual(self.run_cases((r,t))[1][0]['state'],'no_tracking_duty')
        r['intent']='growth_streak_detail';r['action']='resend'
        self.assertEqual(self.run_cases((r,t))[1][0]['state'],'resend')

    def test_nonempty_and_supported_scope(self):
        r,t=entry()
        r['object']='cohort'
        self.assertEqual(self.run_cases((r,t))[1][0]['state'],'outside_rolling_catalog')
        t['steps'][0].update(status='empty',rows=[])
        self.assertEqual(self.run_cases((r,t))[1][0]['state'],'empty_board')
        t['steps'][0].update(status='denied',sql_calls=0)
        self.assertEqual(self.run_cases((r,t))[1][0]['state'],'source_denied')

    def test_once_after_release(self):
        a=entry(domain='filings')
        rows,cases,_=self.run_cases(a,releases=reports(15))
        self.assertEqual(rows[0]['at'][:10],'2025-02-15')
        self.assertNotIn('100',rows[0]['text'])
        self.assertEqual(cases[0]['state'],'requested')
        self.assertEqual(self.run_cases(a)[1][0]['state'],'open_at_stop')
        self.assertEqual(self.run_cases(a,releases=reports(1))[1][0]['state'],'all_already_visible')

    def test_no_future_rank_or_direction(self):
        a=entry();b=deepcopy(a)
        b[1]['steps'][0]['rows'][0][3]=-17
        self.assertEqual(self.run_cases(a)[0],self.run_cases(b)[0])
        with self.assertRaises(ValueError):
            bad=reports(4);bad[date(2025,2,4)]['100']['ready']='2025-02-05T00:00:00Z'
            self.run_cases(entry(domain='filings'),releases=bad)

    def test_tenant_expiration_before_signal(self):
        a=entry(domain='filings',tenant='beta')
        rows,cases,_=self.run_cases(a,releases=reports(22))
        self.assertFalse(rows)
        self.assertEqual(cases[0]['state'],'access_expired')
        self.assertNotIn('trigger',cases[0])

    def test_deadline(self):
        rows,cases,_=self.run_cases(entry(day=28))
        self.assertFalse(rows)
        self.assertEqual(cases[0]['state'],'open_at_stop')

    def test_order_and_deduplication(self):
        a,b,c=entry('a'),entry('b'),entry('c',tenant='beta')
        rows,cases,_=self.run_cases(a,b,c)
        self.assertEqual(len(rows),2)
        self.assertEqual(cases[1]['linked_to'],'a')
        with self.assertRaises(ValueError):self.run_cases(b,a)
