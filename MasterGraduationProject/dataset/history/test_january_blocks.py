"""Offline validation of multistream boundaries and fail-closed historical identity checks."""
import bz2,hashlib,unittest
from trace_january_blocks import index_offsets,verify_block

class Blocks(unittest.TestCase):
    def setUp(self):
        size=hashlib.sha1(b'abc').digest()
        digits='0123456789abcdefghijklmnopqrstuvwxyz'
        v=int.from_bytes(size,'big')
        code=''
        while v:
            v,d=divmod(v,36)
            code=digits[d]+code
        self.item=[17,25,'2025-01-01T12:00:00Z',3,'An_example',20,code]
        self.xml=f'''<mediawiki><siteinfo/><page><title>An example</title><id>17</id><ns>0</ns>
            <revision><id>25</id><parentid>20</parentid><timestamp>2025-01-01T12:00:00Z</timestamp>
            <model>wikitext</model><text bytes="3">abc</text><sha1>{code}</sha1></revision></page></mediawiki>'''.encode()
    def test_shared_and_last_offsets(self):
        data=bz2.compress(b'0:17:An example\n0:19:Name:Part\n23:31:Last')
        self.assertEqual(index_offsets(data,{17,19,31}),{17:[0,22,'An_example'],19:[0,22,'Name:Part'],31:[23,None,'Last']})
    def test_first_and_last_headers(self):
        for data in [self.xml,self.xml.split(b'<siteinfo/>')[1],self.xml.split(b'</mediawiki>')[0]]:
            self.assertTrue(verify_block(bz2.compress(data),self.item,'An_example')['other_xml_verified'])
    def test_wrong_title_revision_time_hash_or_parent(self):
        for idx,value in enumerate([22,26,'2025-02-01T00:00:00Z',4,'Other',23,'1']):
            item=self.item.copy()
            item[idx]=value
            with self.assertRaises(AssertionError):verify_block(bz2.compress(self.xml),item,'An_example')
        for bad in (self.xml.replace(b'abc',b'bad'),self.xml.replace(b'<ns>0',b'<ns>2'),
                    self.xml.replace(b'<ns>',b'<redirect/><ns>')):
            with self.assertRaises(AssertionError):verify_block(bz2.compress(bad),self.item,'An_example')

if __name__=='__main__':unittest.main()
