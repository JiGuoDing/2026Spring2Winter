import unittest,hashlib
from pending_api29 import split,check_visible,args_for,immutable_query
from unittest.mock import patch
from pathlib import Path

def base36(h):
    n=int(h,16);s=''
    while n:
        n,i=divmod(n,36)
        s='0123456789abcdefghijklmnopqrstuvwxyz'[i]+s
    return s

class Pending(unittest.TestCase):
    def make(self,text='abc'):
        body=text.encode()
        sha=hashlib.sha1(body).hexdigest()
        ref=dict(rev=42,parent=12,ts='2025-01-31 23:59:59',nbytes=len(body),expected_digest=base36(sha),
                 raw_sha256=hashlib.sha256(body).hexdigest())
        slot=dict(content=text,contentmodel='wikitext',contentformat='text/x-wiki')
        dat=dict(metadata=dict(revid=42,parentid=12,timestamp='2025-01-31T23:59:59Z',sha1=sha,size=len(body),slots={'main':slot}))
        return ref,dat

    def test_visible(self):
        a,b=self.make('中文')
        self.assertEqual(check_visible(a,b)['verdict'],'plain_exact')
        for field,value in [('rev',6),('parent',7),('expected_digest','11'),('raw_sha256','bad'),('nbytes',2)]:
            self.assertEqual(check_visible(dict(a,**{field:value}),b)['verdict'],'field_mismatch')

    def test_future(self):
        a,b=self.make()
        b['metadata']['timestamp']='2025-02-01T00:00:00Z'
        a['ts']='2025-02-01 00:00:00'
        self.assertEqual(check_visible(a,b)['verdict'],'field_mismatch')

    def test_hidden(self):
        a,b=self.make()
        b['metadata']['texthidden']=True
        self.assertEqual(check_visible(a,b)['verdict'],'no_public_content')

    def test_directive(self):
        self.assertEqual(check_visible(*self.make('#REDIRECT [[Here]]'))['verdict'],'role_direct')

    def test_partial(self):
        self.assertEqual(split({'badrevids':{'4':{'revid':4}}},[3,4]),{4:dict(status='badrevids')})
        with self.assertRaises(AssertionError):split({'badrevids':{'6':{}}},[3,4])
        with self.assertRaises(AssertionError):args_for(list(range(21)))

    def test_stopped_on_refusal(self):
        with patch.object(Path,'exists',return_value=True),patch('pending_api29.fetch') as call:
            with self.assertRaises(RuntimeError):immutable_query()
            call.assert_not_called()
if __name__=='__main__':unittest.main()
