import unittest,bz2,hashlib
from bridge_read29 import verify

def checksum(body):
    x=int(hashlib.sha1(body.encode()).hexdigest(),16);s=''
    while x:
        x,i=divmod(x,36);s='0123456789abcdefghijklmnopqrstuvwxyz'[i]+s
    return s

class Peek(unittest.TestCase):
    def setUp(self):
        self.t=dict(page_id=1,rev=4,parent=3,title='X',ts='2025-01-28 15:03:00',index_title='X',
                    nbytes=None,expected_digest=None,end_inclusive=999,prior='no_xml_body')
    def block(self,n=2,rev=4):
        return bz2.compress(f"""<page><title>X</title><ns>0</ns><id>1</id><revision><id>{rev}</id>
        <parentid>3</parentid><timestamp>2025-01-28T15:03:00Z</timestamp><model>wikitext</model>
        <text bytes="{n}">ok</text><sha1>{checksum('ok')}</sha1></revision></page>""".encode())

    def test_length_missing(self):
        row,=verify(self.block(),{1:self.t})
        self.assertEqual(row['decision'],'xml_only_payload')
        self.assertIsNone(row['event_nbytes'])
        self.assertIsNone(self.t['nbytes'])
        self.assertFalse(row['event_digest_verified'])

    def test_length_invalid(self):
        row,=verify(self.block(4),{1:self.t})
        self.assertEqual(row['decision'],'length_mismatch')

    def test_later_revision(self):
        row,=verify(self.block(rev=9),{1:self.t})
        self.assertEqual(row['decision'],'revision_mismatch')

    def test_independent_fields(self):
        for v,expected in [({},'matching_event_payload'),({'nbytes':3},'length_mismatch'),
                   ({'expected_digest':checksum('xx')},'event_digest_mismatch'),
                   ({'index_title':'Y'},'index_title_differs'),({'nbytes':None},'xml_only_payload')]:
            target=dict(self.t,nbytes=2,expected_digest=checksum('ok'));target.update(v)
            row,=verify(self.block(),{1:target})
            self.assertEqual(row['decision'],expected)
if __name__=='__main__':unittest.main()
