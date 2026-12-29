from sample_design import *
import unittest,random
class TestDesign(unittest.TestCase):
    def test_apportionment(self):
        rng=random.Random(410)
        for _ in range(500):
            c={i:rng.randint(1,900) for i in range(rng.randint(1,90))}
            n=rng.randint(len(c),sum(c.values()))
            r=quotas(c,n)
            self.assertEqual(sum(r.values()),n)
            self.assertEqual(r,quotas(dict(reversed(list(c.items()))),n))
            self.assertTrue(all(1<=r[k]<=v for k,v in c.items()))
        self.assertEqual(quotas({1:1,2:3,3:9999999},1000000),{1:1,2:1,3:999998})
        self.assertRaises(ValueError,quotas,{1:50},51)
    def test_snapshot(self):
        s=design()
        self.assertEqual(bucket(CUTOFF-timedelta(days=1),4096,None,s),(0,1,-1))
        self.assertEqual(bucket(CUTOFF-timedelta(days=91),65536,0,s),(4,2,0))
        self.assertRaises(ValueError,bucket,CUTOFF,1,0,s)
        self.assertRaises(ValueError,bucket,CUTOFF-timedelta(days=1),0,0,s)
    def test_draw(self):
        s=design()
        records=[(i,CUTOFF-timedelta(days=i%100+1),i*71,None if i%2 else i*7) for i in range(1,2001)]
        counts=Counter(bucket(*r[1:],s) for r in records)
        q=quotas(counts,400)
        ids=sample(records,counts,400,s)
        for k,v in ids.items():
            eligible=[p for p,*r in records if bucket(*r,s)==k]
            priority=lambda i:hashlib.sha256((s['seed']+'|enwiki|20250201|'+str(i)).encode()).hexdigest()
            self.assertEqual(v,sorted(sorted(eligible,key=priority)[:q[k]]))
        self.assertRaises(ValueError,sample,records+[records[-1]],counts,400,s)
        self.assertRaises(ValueError,sample,records[:-1],counts,400,s)
if __name__=='__main__':unittest.main()
