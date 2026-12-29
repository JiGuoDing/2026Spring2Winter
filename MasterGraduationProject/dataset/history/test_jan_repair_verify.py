"""From dataset/history run python -B -m unittest test_jan_repair_verify."""
import bz2
from collections import Counter
import hashlib
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from xml.sax.saxutils import escape

import jan_repair_verify as v


D = Path(__file__).resolve().parent
PAYLOAD = '本文包含 &amp;、<符号> 和 "引号"，不是标记。'


def base36(n):
    alphabet = '0123456789abcdefghijklmnopqrstuvwxyz'
    digits = ''
    while n:
        n,b = divmod(n,36)
        digits = alphabet[b]+digits
    return (digits or '0').rjust(31,'0')


def sample(pid,body=PAYLOAD,parent=11,title='A & "B" &amp; C'):
    raw = body.encode()
    digest = base36(int.from_bytes(hashlib.sha1(raw).digest(),'big'))
    target = dict(page_id=pid,rev=pid+100,ts='2025-01-23 14:00:00',parent=parent,nbytes=len(raw),
                  title=title.replace(' ','_'),expected_digest=digest,title_source='event')
    name = escape(title, {'"':'&quot;'})
    ancestor = f'<parentid>{parent}</parentid>' if parent else ''
    page = (f'<page><title>{name}</title><ns>0</ns><id>{pid}</id>'
            f'<revision><id>{pid+100}</id>{ancestor}<timestamp>2025-01-23T14:00:00Z</timestamp>'
            f'<contributor><id>345</id></contributor><model>wikitext</model><format>text/x-wiki</format>'
            f'<text bytes="{len(raw)}" sha1="{digest}">{escape(body)}</text>'
            f'<sha1>{digest}</sha1></revision></page>')
    return target,page


def block(*pages):
    return bz2.compress(('\n'.join(pages)).encode())


class TestPageChecks(unittest.TestCase):
    def setUp(self):
        self.a,self.x = sample(7)
        self.b,self.y = sample(8,parent=0)

    def check_isolated(self,xml,reason,target=None):
        rows = v.verify_block(block(self.y,xml),{8:self.b,7:target if target is not None else self.a})
        self.assertEqual([r['page_id'] for r in rows],[7,8])
        self.assertFalse(rows[0]['verified'])
        self.assertEqual(rows[0]['reason'],reason)
        self.assertNotEqual(rows[0]['quality'],'ok')
        self.assertTrue(rows[1]['verified'])
        self.assertEqual(rows[1]['quality'],'ok')

    def test_single_decode_content_and_omitted_root_parent(self):
        rows = v.verify_block(block(self.x,self.y),{7:self.a,8:self.b})
        self.assertEqual([r['parent'] for r in rows],[11,0])
        for row in rows:
            self.assertTrue(row['verified'] and row['event_digest_verified'])
            self.assertEqual(row['raw_sha256'],hashlib.sha256(PAYLOAD.encode()).hexdigest())
            self.assertEqual(row['kind'],'no_directive')
            self.assertNotIn(PAYLOAD,json.dumps(row,ensure_ascii=False))
        explicit = self.y.replace('<timestamp>','<parentid>0</parentid><timestamp>')
        self.assertTrue(v.verify_block(block(explicit),{8:self.b})[0]['verified'])
        self.check_isolated(self.x.replace('<parentid>11</parentid>',''),'parent_mismatch')
        self.check_isolated(self.x.replace('<parentid>11</parentid>','<parentid>107</parentid>'),
                            'parent_mismatch',dict(self.a,parent=107))

    def test_isolated_record_errors(self):
        variants = [
            ('<id>7</id>','<id>9</id>','page_not_in_block'),
            ('<id>7</id>','<id>7</id><id>7</id>','multiple_id'),
            ('<revision>','<revision></revision><revision>','multiple_revision'),
            ('<title>A','<title>Other','title_mismatch'),
            ('<ns>0','<ns>1','namespace_mismatch'),
            ('<id>107','<id>108','revision_mismatch'),
            ('<parentid>11','<parentid>12','parent_mismatch'),
            ('<parentid>11','<parentid>x','invalid_parentid'),
            ('2025-01-23T','2025-02-01T','timestamp_mismatch'),
            ('2025-01-23T','2025-13-31T','invalid_timestamp'),
            ('wikitext','Scribunto','model_mismatch'),
            ('text/x-wiki','text/html','format_mismatch'),
            ('<text ','<text deleted="deleted" ','deleted_text'),
            ('<text ','<text><x/></text><text ','multiple_text'),
            ('bytes="','bytes="1','length_mismatch'),
            ('<sha1>','<sha1 deleted="deleted">','invalid_sha1'),
            ('<sha1>','<sha1>#','invalid_sha1'),
            ('sha1="'+self.a['expected_digest']+'"','sha1="a"','text_sha1_mismatch'),
            ('<sha1>'+self.a['expected_digest'],'<sha1>a','sha1_mismatch'),
            ('<revision>','<redirect title="B"/><revision>','redirect_marker')]
        for original,replacement,reason in variants:
            with self.subTest(reason=reason):
                self.check_isolated(self.x.replace(original,replacement),reason)
        self.check_isolated(self.x+self.x,'duplicate_page')
        self.check_isolated(self.x,'event_digest_mismatch',dict(self.a,expected_digest='2'))
        self.check_isolated(self.x,'length_mismatch',dict(self.a,nbytes=1))
        self.check_isolated(self.x,'target_id_mismatch',dict(self.a,page_id=8))
        self.check_isolated(self.x,'title_mismatch',dict(self.a,title='Earlier_name_before_move'))

    def test_redirect_and_uncertain_text(self):
        for body,kind in [('#REDIRECT [[B]]','direct'),('#REDIRECT [[Talk:B]]','qualified'),
                          ('<!-- intro -->\n#REDIRECT [[B]]','uncertain'),('   ','empty')]:
            item,page = sample(7,body=body)
            row = v.verify_block(block(page),{7:item})[0]
            self.assertFalse(row['verified'])
            self.assertEqual(row['kind'],kind)
            self.assertEqual(row['reason'],'directive_'+kind)

    def test_block_errors_never_salvage_partial_xml(self):
        good = block(self.x)
        bad = [b'',b'not compressed',good[:-1],good+b'junk',good+block(self.y),
               block(self.x,self.y[:-5]),block('garbage',self.x),block(self.x,'<other/>'),
               block('<!DOCTYPE page [<!ENTITY bad "bad">]>',self.x),
               block('<p>'*70+'</p>'*70,self.x),block('<siteinfo/>')]
        for raw in bad:
            with self.assertRaises(v.BlockError):
                v.verify_block(raw,{7:self.a})
        with patch.object(v,'MAX_COMPRESSED',len(good)-1), self.assertRaises(v.BlockError):
            v.verify_block(good,{7:self.a})
        with patch.object(v,'MAX_XML',120), self.assertRaises(v.BlockError):
            v.verify_block(good,{7:self.a})

    def test_boundary_wrapper_and_terminal_stream(self):
        preamble = '<?xml version="1.0" encoding="UTF-8"?><mediawiki xmlns="http://www.mediawiki.org/xml/export-0.11/"><siteinfo/>'
        for raw in [block(preamble,self.x),block(self.x,'</mediawiki>'),
                    block(preamble,self.x,'</mediawiki>'),block(self.x)+block('</mediawiki>')]:
            self.assertTrue(v.verify_block(raw,{7:dict(self.a,end_inclusive=None)})[0]['verified'])
        for raw in [block(self.x)+block(self.y),block(self.x)+block('</mediawiki>')+b'junk']:
            with self.assertRaises(v.BlockError):
                v.verify_block(raw,{7:dict(self.a,end_inclusive=None)})


class TestSignedSources(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.targets = v.load_targets()

    def test_target_inventory_and_move(self):
        self.assertEqual(len(self.targets),30997)
        self.assertEqual(Counter(t['title_source'] for t in self.targets.values()),
                         {'roster':30572,'event':424,'event_then_move':1})
        self.assertEqual(sum(t['parent']==0 for t in self.targets.values()),54)
        self.assertEqual(sum(t['expected_digest'] is not None for t in self.targets.values()),425)
        self.assertEqual(self.targets[61044317]['title'],'Issiaga_Camara_(footballer,_born_1993)')
        self.assertEqual(self.targets[61044317]['expected_digest'],'9khs2zxknzp71i804cspxcg3nojk3hq')
        self.assertEqual(self.targets[2397127]['title'],'SM&A')
        self.assertIn('"Lubelczyk"',self.targets[8033016]['title'])

    def test_first_seven_original_blocks(self):
        report = json.loads((D/'results/tail_snapshot_first3108.json').read_bytes())
        signed = {x['page_id']:x for x in report['rows']}
        seen = set()
        for filename,info in report['blocks'].items():
            raw = (D/'private/tail3108/snapshot_first'/filename).read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(),info['sha256'])
            subset = {pid:self.targets[pid] for pid in info['pages']}
            for t in subset.values():
                self.assertEqual((t['start'],t['end_inclusive']),(info['start'],info['end']))
            results = v.verify_block(raw,subset)
            self.assertEqual(len(results),len(subset))
            for row in results:
                self.assertTrue(row['verified'])
                src = signed[row['page_id']]
                seen.add(row['page_id'])
                for a,b in [('rev','revision'),('nbytes','body_bytes'),('digest','sha1'),
                            ('parent','parent'),('raw_sha256','raw_sha256')]:
                    self.assertEqual(row[a],src[b])
                self.assertEqual(row['ts'].replace(' ','T')+'Z',src['ts'])
        self.assertEqual((len(report['blocks']),len(seen)),(7,9))


if __name__=='__main__':
    unittest.main()
