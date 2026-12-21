"""Small validation fixtures only. Synthetic times are never used by the calibration."""
from unittest import TestCase
from unittest.mock import patch
from types import SimpleNamespace
from .validate import bundle, VAL, FORMAL, read, gate, MODE, settings, POLICIES, byte, entry
from .profile import Service, prices
from .engine import measured, Residency
from .freeze import fill


def fixture(rows):
    sql={'a':dict(difficulty='join',samples=[5020.,5130.],source='normal'),
         'b':dict(difficulty='nested_agg',samples=[5150.,5260.],source='normal')}
    rag={k:dict(domain=k[0],permission=k[1],samples=[910.,830.])
         for k in {(r['domain'],r['permission']) for r in rows}}
    return Service(dict(sql={'normal':sql},rag=rag,prices={'normal':prices(sql,rag)},
                        probes={'normal':{1:dict(mean=3.,p50=3.)}}),
                   'normal',VAL,{r['query_text']:'a' for r in rows})


class TestService(TestCase):
    def test_equal_vote(self):
        sql={'x':dict(difficulty='join',samples=[10.,20.,30.,40.]),
             'y':dict(difficulty='join',samples=[1.,2.]),
             'z':dict(difficulty='nested_agg',samples=[5.,7.])}
        p=prices(sql,{'a':dict(samples=[1.,1.])})
        self.assertEqual(p['sql_mean']['join'],13.25)
        self.assertEqual(p['sql_p50']['join'],6.)
        self.assertEqual(p['sql_p50']['all'],6.)

    def test_fallback(self):
        jobs={k:dict(sql='SELECT * FROM fact_'+t,difficulty='join')
              for k,t in zip('abcd',['a','b','a','d'])}
        values=fill(jobs,{'a':[2.],'b':[3.]},'normal')
        self.assertEqual(values['c']['templates'],['a'])
        self.assertEqual(values['d']['templates'],['a','b'])
        self.assertRaises(ValueError,fill,jobs,{},'normal')

    def test_aggregate(self):
        rows=[dict(domain='d',permission='p',req_id='r',query_text='q')]
        s=fixture(rows)
        self.assertEqual(s.sample(rows[0],'sql'),s.sample(dict(rows[0],eval_only="ignored"),'sql'))
        self.assertEqual(s.sample(dict(rows[0],domain='x'),'rag')[1],'permission')
        self.assertRaises(ValueError,s.sample,dict(rows[0],permission='q'),'rag')
        self.assertRaises(KeyError,s.sample,dict(rows[0],query_text='missing'),'sql')

    def test_expiry_between_events(self):
        g=gate(1.5)
        d,n=g.daily_counts[0]
        t=86400/n
        r=Residency(g,0,4*t)
        c=SimpleNamespace(resp_pool={1:SimpleNamespace(domain=d,reuse_stamp=0)},
                          items={('resp',1):SimpleNamespace(suspended=False,known_stale=False,size_bytes=4)},
                          pool_bytes={'resp':4},budget_bytes=5)
        r.settle(c,t)
        r.notifications[d]+=1
        self.assertAlmostEqual(r.result(c)['expired'],2.)

    def test_binding_release(self):
        b=bundle()
        old=(entry.MGKPoolQueue,entry.DeterministicEventQueue,b.act_emp_by_diff)
        s=fixture(b.get_stream(VAL)[:5])
        with self.assertRaises(RuntimeError):
            with measured(b,s):
                with measured(b,s):
                    self.fail()
        self.assertEqual(old,(entry.MGKPoolQueue,entry.DeterministicEventQueue,b.act_emp_by_diff))

    def test_replays(self):
        b=bundle()
        rows=b.get_stream(VAL)[:96]
        req={r['req_id']:r for r in rows}
        s=fixture(rows)
        g=gate(1.5)
        first=[]
        with measured(b,s) as m:
            cfg=entry.SimConfig(stream_name=VAL,c1_mode=MODE,**settings())
            entry.run_simulation(b,cfg,raws_override=rows,updates_override=[],cost=s.cost,
                                 reuse_policy=g,outcomes=first)
            report=m.verify(first,req)
            self.assertGreater(report['long_sql'],0)
            self.assertGreater(report['calls']['rag'],0)
        with patch.object(b,'get_stream',return_value=rows),patch.object(b,'get_updates',return_value=[]):
            for p in POLICIES:
                with self.subTest(policy=p), measured(b,s,byte_gate=g,horizon=(0,172800)) as m:
                    trace,stages=[],{}
                    byte.run_v5_byte_simulation(b,stream_name=VAL,policy=p,outcomes=trace,call_trace=stages,
                        budget_lock=read(FORMAL/'v5_budget_lock.json'),reuse_policy=g,enable_shadow_audit=False)
                    report=m.verify(trace,req,stages)
                    self.assertGreater(report['long_sql'],0)
                    self.assertGreater(report['calls']['rag'],0)
                    if hasattr(m.cache,'means'):
                        self.assertEqual(m.cache.means,s.cost.act_exec_by_diff_mean)
