"""Offline regression checks for the 3108 complement. No private data needed."""
import collections,gzip,hashlib,json,unittest
from tail_stage import plan,check,PREFIX

def digest(b):return hashlib.sha256(b).hexdigest()

def fixture(body=b'3\t42\t2025-01-04 00:00:00\t0\t11\tok\tabcdef\tno_directive\n'):
    spec=dict(job='tail29_004',lo=3,hi=3,sha256='a'*64,file='x')
    data=gzip.compress(body,mtime=0)
    prefix=PREFIX+'shards/tail29_004/'
    hashes={prefix+f:'0'*64 for f in ('body.zst','stats.json','index.sqlite')}
    hashes[prefix+'opening.tsv.gz']=digest(data)
    raw=''.join(hashes[k]+'  '+k+'\n' for k in sorted(hashes)).encode()
    rec=dict(state='verified',spec=spec,receipt='X_body_tail29_004.txt',input_receipt='X_source_tail29_004.txt',
        input_hashes={PREFIX+'inputs/x':'a'*64,PREFIX+'inputs/tail29_004.json':digest(json.dumps(spec,sort_keys=True).encode())},
        counts=dict(total=1,ok=1,opening_rows=1),probe=dict(page=3),proof_sha256=digest(raw),hashes=hashes)
    return spec,rec,data

class CheckTail(unittest.TestCase):
    def test_groups(self):
        a=plan()
        self.assertEqual(len({r['file'] for r in a}),339)
        g=collections.defaultdict(set)
        for r in a:g[r['root']].add(r['host'])
        self.assertEqual(len(g),84)
        self.assertEqual({len(v) for v in g.values()},{1})
        self.assertEqual({r['host'] for r in a},{'gpu04','gpu05'})
        self.assertEqual([r['lo'] for r in a[:2]],[4848272]*2)
        self.assertEqual({r['host'] for r in a[:2]},{'gpu05'})
        self.assertEqual(sum(r['bytes'] for r in a),7421785035)
        self.assertEqual(len({r['lo'] for r in a if r['kind']=='revision_piece'}),61)
    def test_metadata(self):
        spec,rec,data=fixture()
        check(spec,rec,data)
        rec['input_hashes'][PREFIX+'inputs/x']='b'*64
        with self.assertRaises(AssertionError):check(spec,rec,data)
    def test_receipt(self):
        spec,rec,data=fixture()
        rec['hashes'][PREFIX+'shards/tail29_004/body.zst']='f'*64
        with self.assertRaises(AssertionError):check(spec,rec,data)
    def test_bounds(self):
        for row in (b'4\t42\t2025-01-04 00:00:00\t0\t11\tok\tabcdef\tno_directive\n',
                    b'3\t42\t2025-02-01 00:00:00\t0\t11\tok\tabcdef\tno_directive\n'):
            with self.assertRaises(AssertionError):check(*fixture(row))
    def test_future_only_piece(self):
        spec,rec,data=fixture(b'')
        rec.update(counts=dict(total=20,future=20),probe=None)
        check(spec,rec,data)
        rec['counts']['total']=21
        with self.assertRaises(AssertionError):check(spec,rec,data)
    def test_tampered_projection(self):
        spec,rec,data=fixture()
        with self.assertRaises(AssertionError):check(spec,rec,data+b'x')
