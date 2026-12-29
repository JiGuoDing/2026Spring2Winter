import unittest,gzip,json
from collections import Counter
from queue_jan_targets29 import reject,select,TARGETS,OUTPUT,read,sha

class QueueProbe(unittest.TestCase):
    def test_reason_preserves_failures(self):
        r=dict(jan_title='Page',jan_rev=8,jan_bytes=31)
        loc=dict(title='Page')
        s=dict(rev=8,nbytes=31,redirect=False,wiki=True,ts='2024-01-01 00:00:00',parent=7)
        f=dict(s,ns=0,title='Page',model='wikitext')
        self.assertIsNone(reject(r,loc,[s],[f]))
        self.assertIsNone(reject(r,loc,[s],[]))
        self.assertEqual(reject(r,None,[s],[]),'no_index_entry')
        self.assertEqual(reject(r,loc,[],[]),'no_stub')
        self.assertEqual(reject(r,loc,[s,s],[]),'ambiguous_stub')
        self.assertEqual(reject(r,dict(title='Else'),[s],[]),'index_title')
        self.assertEqual(reject(r,loc,[s],[dict(f,parent=2)]),'subset_disagrees')
        for change,error in [({'rev':2},'stub_revision'),({'nbytes':3},'stub_length'),
                             ({'ts':'2025-02-01 00:00:00'},'stub_role_or_time'),
                             ({'redirect':True},'stub_role_or_time'),({'wiki':False},'stub_role_or_time')]:
            self.assertEqual(reject(r,loc,[dict(s,**change)],[]),error)

    def test_exact_queue_and_blocks(self):
        rows=select()
        report=read(OUTPUT)
        self.assertEqual(sha(TARGETS),report['targets_sha256'])
        body=json.loads(gzip.decompress(TARGETS.read_bytes()))
        refs={r['page_id']:r for r in body['targets']}
        self.assertFalse(body['held'])
        self.assertEqual(set(rows),set(refs))
        blocks=body['blocks']
        self.assertEqual(Counter(pid for b in blocks for pid in b['pages']),Counter(rows.keys()))
        for b in blocks:
            for pid in b['pages']:
                t=refs[pid]
                self.assertEqual((rows[pid]['jan_rev'],rows[pid]['jan_title']),(t['rev'],t['title']))
                self.assertEqual((b['xml'],b['start'],b['end']),(t['xml'],t['start'],t['end_inclusive']))
            if 'cached' in b:
                self.assertEqual(b['size'],b['end']-b['start']+1)
                self.assertEqual(len(b['sha256']),64)
