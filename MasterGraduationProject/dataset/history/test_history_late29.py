import unittest,hashlib
from history_member29 import scan
from history_resolve29 import verdict
from history_checkpoint_late29 import reconcile
def digest(b):
    x=int(hashlib.sha1(b).hexdigest(),16);s=''
    while x:
        x,r=divmod(x,36);s='0123456789abcdefghijklmnopqrstuvwxyz'[r]+s
    return s.zfill(31)
class Check(unittest.TestCase):
    def target(self,body='Some text',owner=8):
        raw=body.encode();h=digest(raw)
        t=dict(page_id=8,rev=42,ts='2025-01-25 00:00:00',parent=41,title='Title',nbytes=len(raw),expected_digest=h)
        raw=('<mediawiki><page><title>Title</title><ns>0</ns><id>%s</id><revision><id>42</id>'
             '<parentid>41</parentid><timestamp>2025-01-25T00:00:00Z</timestamp><model>wikitext</model>'
             '<format>text/x-wiki</format><text bytes="%d">%s</text><sha1>%s</sha1></revision>'
             '<revision><id>43</id><text>new</text></revision></page></mediawiki>'%(owner,len(raw),body,h)).encode()
        o=scan([raw[i:i+3] for i in range(0,len(raw),3)],[t])
        self.assertEqual(len(o['records']),1)
        return t,o['records'][0]
    def test_payload(self):
        t,r=self.target('内容')
        self.assertEqual(verdict(t,r,True),'exact_ordinary_body')
        self.assertEqual(verdict(t,dict(r,observed_title='Other'),True),'snapshot_label_differs')
        self.assertEqual(verdict(t,dict(r,parent=37),True),'metadata_differs')
        self.assertEqual(verdict(t,dict(r,declared='1'),True),'digest_differs')
        with self.assertRaises(ValueError):verdict(t,dict(r,sha256='0'),True)
    def test_directive(self):
        self.assertEqual(verdict(*self.target('#REDIRECT [[Example]]'),True),'exact_redirect')
    def test_abstain(self):
        self.assertEqual(verdict(*self.target(owner=9),False),'owner_differs')
        self.assertEqual(verdict({},None,True),'revision_not_in_owner_volume')
        self.assertEqual(verdict({},None,False),'page_not_in_owner_volume')
    def test_no_substitution(self):
        ids=list(range(430))+[81719834]
        targets={p:dict(rev=p,prior='no_index') for p in ids[28:]}
        pending={p:dict(page_id=p,role='unresolved',rev=p,body='review_mismatch' if p<28 else 'no_index') for p in ids}
        row=dict(page_id=29,rev=29,prior='no_index',finding='snapshot_label_differs',payload_sha256='ok')
        rows=reconcile(pending,targets,{29:row})
        self.assertEqual(len(rows),431)
        self.assertTrue(all(x['role']=='unresolved' for x in rows))
        self.assertEqual(sum(x['finding']=='prior_conflict' for x in rows),28)
        with self.assertRaises(AssertionError):reconcile(pending,targets,{28:row})
        with self.assertRaises(AssertionError):reconcile(pending,targets,{0:row})
        with self.assertRaises(AssertionError):reconcile({},targets,{})
if __name__=='__main__':unittest.main()
