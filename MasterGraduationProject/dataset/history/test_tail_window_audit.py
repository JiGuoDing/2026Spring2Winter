"""Offline checks for split-page cutoff and physical readback semantics."""
import ast
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import tail_window_audit as audit


def row(rev, parent, ts, status='ok', job='tail29_002', offset=0):
    return audit.Row(rev, ts, parent, 1, status, format(0,'d'), 'no_directive', 0, offset, job)


def project(rows, date=audit.START, conflict=False):
    return audit.window(rows,date,{(r.job,r.rev):r.status for r in rows},conflict)


BASE = row(200,0,'2024-11-30 23:59:59')
FIRST = row(44,200,'2024-12-01 00:00:00')
SECOND = row(12,44,'2025-02-01 00:00:00')


class Windows(unittest.TestCase):
    def test_exact_boundaries_and_reverse_archive_order(self):
        rows=[SECOND,FIRST,BASE,row(89,12,'2025-03-08 00:00:00','missing')]
        before=project(rows)
        after=project(rows,audit.OPEN)
        self.assertEqual(before['start_exclusive_seed']['ordered_head'],200)
        self.assertEqual(after['start_exclusive_seed']['ordered_head'],44)
        self.assertEqual((before['event_count'],after['event_count']),(2,1))
        self.assertTrue(after['unique_timestamp_replay'])

    def test_parent_ordered_tie_is_not_time_unique(self):
        tie=row(1,12,SECOND.ts)
        w=project([tie,SECOND,BASE,FIRST])
        self.assertTrue(w['ordered_replay'])
        self.assertFalse(w['unique_timestamp_replay'])
        self.assertEqual(w['same_second_parent_ordered'],1)
        self.assertIsNone(w['unique_timestamp_suffix_from'])

    def test_branch_cycle_and_duplicate(self):
        for group in ([SECOND,row(103,44,SECOND.ts)], [SECOND,SECOND],
                      [row(3,4,FIRST.ts),row(4,3,FIRST.ts)]):
            self.assertIsNone(audit.ordered(group))
            w=project([BASE,*group])
            self.assertEqual(w['ambiguous_groups'],1)
            self.assertFalse(w['ordered_replay'])
        loop=project([BASE,FIRST._replace(parent=FIRST.rev)])
        self.assertEqual(loop['same_second_parent_ordered'],0)
        self.assertEqual(loop['ambiguous_groups'],1)

    def test_start_ambiguity_retained(self):
        w=project([BASE,row(99,200,BASE.ts)])
        self.assertTrue(w['start_exclusive_seed']['tie'])
        self.assertFalse(w['ordered_replay'])
        self.assertFalse(project([FIRST])['ordered_replay'])
        self.assertFalse(project([BASE],conflict=True)['ordered_replay'])
        self.assertTrue(project([BASE])['ordered_replay'])

    def test_parent_break_and_first_later_snapshot(self):
        w=project([BASE,FIRST,SECOND._replace(parent=71)])
        self.assertEqual(w['discontinuities'],1)
        self.assertEqual(w['unique_timestamp_suffix_from'],'2025-02-01 00:00:01')

    def test_unreadable_is_never_backfilled(self):
        rows=[BASE,FIRST._replace(status='missing'),SECOND]
        self.assertEqual(project(rows)['body_checks']['missing'],1)
        self.assertFalse(project(rows,audit.OPEN)['start_exclusive_seed']['unique_readable'])
        self.assertFalse(project(rows)['ordered_replay'])
        rows.insert(0,row(90,0,'2004-01-01 00:00:00','inconsistent'))
        self.assertTrue(project([rows[0],BASE,FIRST,SECOND])['ordered_replay'])

    def test_node_runtime_and_gate(self):
        code=Path(audit.__file__).read_text(encoding='utf8')
        ast.parse(code,feature_version=(3,8))
        with patch('tail_status.snapshot',return_value=dict(verified=338,reviewed=338,all_sources=339)), \
             patch('tail_window_audit.run_host') as call:
            with self.assertRaises(AssertionError):
                audit.inputs()
            call.assert_not_called()


class Readback(unittest.TestCase):
    def test_body_bytes_digest_and_empty(self):
        with sqlite3.connect(':memory:') as db:
            db.execute('create table block(id,addr,compressed,raw,sha256)')
            db.execute('insert into block values(0,0,1,1,?)',(hashlib.sha256(b'a').hexdigest(),))
            r=BASE._replace(digest='0')
            missing=FIRST._replace(block=None,status='missing')
            out=audit.verify_rows(db,io.BytesIO(b'a'),[r,missing],lambda b,n:b)
            self.assertEqual(out[r.job,r.rev],'digest_mismatch')
            self.assertEqual(out[missing.job,missing.rev],'missing')
            blank=SECOND._replace(size=0,status='empty',digest='phoiac9h4m842xq45sp7s6u21eteeq1')
            self.assertEqual(int(blank.digest,36),int(hashlib.sha1(b'').hexdigest(),16))
            self.assertEqual(audit.verify_rows(db,io.BytesIO(b'a'),[blank],lambda b,n:b)[blank.job,blank.rev],'ok')
            with self.assertRaises(AssertionError):
                audit.verify_rows(db,io.BytesIO(b'b'),[r],lambda b,n:b)

    def test_scoped_aggregate_with_seed_in_another_signed_job(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            (root/'inputs').mkdir()
            refs=[]
            raw=b'a'
            n=int(hashlib.sha1(raw).hexdigest(),16)
            digest=''
            while n:
                n,k=divmod(n,36)
                digest='0123456789abcdefghijklmnopqrstuvwxyz'[k]+digest
            for job,records in [('tail29_001',[BASE]),('tail29_002',[SECOND,FIRST])]:
                shard=root/'shards'/job
                shard.mkdir(parents=True)
                path=root/'inputs'/(job+'.json')
                path.write_text(json.dumps(dict(host='gpu05',job=job,file=job,sha256='a',lo=1,hi=1)))
                db=sqlite3.connect(shard/'index.sqlite')
                db.execute('create table revision(page,rev,ts,parent,bytes,status,digest,kind,block,offset)')
                db.execute('create table block(id,addr,compressed,raw,sha256)')
                db.execute('insert into block values(0,0,1,1,?)',(hashlib.sha256(raw).hexdigest(),))
                db.executemany('insert into revision values(1,?,?,?,?,?,?,?,?,?)',
                               [r._replace(digest=digest)[:-1] for r in records])
                db.commit()
                db.close()
                (shard/'body.zst').write_bytes(raw)
                (shard/'stats.json').write_bytes(b'{}')
                (shard/'opening.tsv.gz').write_bytes(b'')
                refs.append(dict(job=job,rows=len(records),spec_sha256=audit.file_sha(path),file=job,
                                 sha256='a',hashes={p.name:audit.file_sha(p) for p in shard.iterdir()}))
            prior=dict(host='gpu05',sources=refs,input_rows=3,unique_revisions=3,opening=[dict(rev=44)],
                       statuses={'ok':3},foreign_count=0,counts={'duplicate_revision':0,'conflicting_revision':0},
                       status='verified',opening_tied=False,root_count=1,reasons=[])
            item=dict(page=1,prior=prior,prior_sha256='a',expected=44,projection='test')
            result=audit.page_check(item,root,lambda b,n:b)
            self.assertEqual(result['physical_checked'],{'ok':3})
            self.assertEqual(result['experiment']['start_exclusive_seed']['ordered_head'],44)
            self.assertTrue(result['window']['unique_timestamp_replay'])
            (shard/'body.zst').write_bytes(b'changed')
            with self.assertRaises(AssertionError):
                audit.page_check(item,root,lambda b,n:b)


if __name__=='__main__':
    unittest.main()
