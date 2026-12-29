"""Entirely offline tests. No invocation of SSH or the remote worker."""
import copy
import hashlib
import json
import unittest

import body_codec as audit
import body_codec_roundtrip as full
from body_codec_worker import Store, pair_starts, revision_slice


def encoded_sha1(text):
    n = int.from_bytes(hashlib.sha1(text).digest(), 'big')
    digits = '0123456789abcdefghijklmnopqrstuvwxyz'
    result = ''
    while n:
        n, d = divmod(n,36)
        result = digits[d] + result
    return result.rjust(31,'0')


class FrameTests(unittest.TestCase):
    def test_pair_starts(self):
        for n in range(1,60):
            for limit in (1, 2, 24, 50):
                starts = pair_starts(n,limit)
                self.assertEqual(starts,sorted(set(starts)))
                self.assertEqual(len(starts),min(limit,(n+1)//2))
                self.assertTrue(all(i%2 == 0 and 0 <= i < n for i in starts))
                self.assertEqual(starts[0],0)
                if len(starts)>1:
                    self.assertIn(n-1-starts[-1],(0,1))
        for args in ((0,3), (2,-1)):
            with self.assertRaises(ValueError):
                pair_starts(*args)

    def test_revision_bytes_and_empty(self):
        data = '字'.encode()
        frame = b'pre' + data + b'\x00'
        self.assertEqual(revision_slice(frame,3,len(data),encoded_sha1(data),'ok'),data)
        self.assertEqual(revision_slice(frame,3,0,encoded_sha1(b''),'empty'),b'')
        for tup in [(-1,0,'empty'),(0,-1,'ok'),(7,1,'ok'),(0,0,'ok'),
                    (0,0,'missing'),(0,0,'inconsistent'), (0,1,'empty'),(0,1,'ok')]:
            with self.assertRaises(ValueError):
                revision_slice(frame,tup[0],tup[1],encoded_sha1(b''),tup[2])

    def test_paired_directory_and_tampering(self):
        store = Store()
        def entry(i,data):
            return i,len(data),hashlib.sha256(data).hexdigest()
        def decode(frame, nraw):
            return frame[::-1]
        store.add(b'zyxba',[entry(2,b'ab'),entry(3,b'xyz')])
        store.add(b'1',[entry(5,b'1')])
        self.assertEqual(store.read(3,decode),b'xyz')
        self.assertEqual(store.read(5,decode),b'1')
        self.assertEqual(store.read(2,decode),b'ab')
        with self.assertRaises(ValueError):
            store.add(b'other',[entry(5,b'other')])
        store.data[0] ^= 1
        with self.assertRaises(ValueError):
            store.read(3,decode)
        with self.assertRaises(ValueError):
            store.read(2,lambda frame,n:b'ab')


class AuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.audit = json.loads(audit.RESULT.read_bytes())
        cls.full = json.loads(full.RESULT.read_bytes())

    def test_audit(self):
        audit.verify(self.audit)
        self.assertFalse(self.audit['changed_dataset'])
        self.assertFalse(self.audit['candidate_data_on_disk'])
        for case in self.audit['cases']:
            self.assertEqual(case['selected_blocks'],case['original_rebuilt'])
            if case['selected_blocks'] == case['all_blocks']:
                self.assertEqual(case['modes']['existing']['stream_digest'],case['original_sha256'])
            for m in case['modes'].values():
                self.assertEqual(len(m['read_ns']),case['selected_blocks'] * audit.RUNS)

    def test_full(self):
        full.verify(self.full,self.audit)
        self.assertFalse(self.full['changed_dataset'])
        self.assertFalse(self.full['candidate_data_on_disk'])
        for case in self.full['cases']:
            self.assertNotEqual(case['restored_sha256'],case['candidate_sha256'])
            for probes in case['read_ns'].values():
                self.assertEqual(set(probes),set(full.METHODS))
                self.assertTrue(all(len(series)==384 for series in probes.values()))

    def test_fails_closed(self):
        corrupt = copy.deepcopy(self.full)
        corrupt['cases'][0]['restored_sha256'] = 'bad'
        with self.assertRaises(AssertionError):
            full.verify(corrupt,self.audit)
        corrupt = copy.deepcopy(self.audit)
        corrupt['summary']['chosen_bytes'] += 1
        with self.assertRaises(AssertionError):
            audit.verify(corrupt)


if __name__ == '__main__':
    unittest.main()
