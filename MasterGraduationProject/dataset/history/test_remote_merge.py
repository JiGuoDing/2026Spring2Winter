"""Synthetic in-memory merger tests. No SSH, task launches or production receipts."""
import gzip
import io
import json
import unittest
import zlib
from unittest.mock import patch

import remote_merge as client
import remote_merge_node as node
import duckdb


def packet(lines):
    return gzip.compress(('\n'.join(lines)+'\n').encode())


def row(pid,rev,ts='2025-01-31 23:59:59',checksum='abc'):
    return f'{pid}\t{rev}\t{ts}\t0\t3\tok\t{checksum}\tno_directive'


def setup():
    d=duckdb.connect(config={'threads':1,'memory_limit':'240MB','temp_directory':''})
    d.execute("""create table old_snapshot(page_id bigint,rev bigint,ts timestamp,parent bigint,
      nbytes bigint,quality varchar,digest varchar,kind varchar,ties bigint,flag varchar,outcome varchar);
      insert into old_snapshot values (1,8,'2024-01-01',0,3,'ok','abc','no_directive',2,null,'no_event');
      create table anchor(page_id bigint,rev bigint,ts timestamp,flag varchar);
      insert into anchor values (2,20,'2025-01-31 23:59:59','candidate'),
      (3,32,'2025-01-31 23:59:59','candidate')""")
    return d


def run(d,lines,tied=None,high=4):
    if tied is None:tied=[[1,1,8],[1,1,9]]
    spec=dict(inputs=[['p1405',1,high,len(lines),0,'-']],prior_counts=[1,2])
    return node.materialize(d,spec,[packet(lines)],tied)


class Merge(unittest.TestCase):
    def test_new_and_old_and_ties(self):
        with setup() as db:
            stats=run(db,[row(2,20),row(3,33),row(3,32),row(4,40,checksum='')])
            self.assertEqual(stats,dict(added=3,tied_pages=1,opening_ids=4,opening_rows=6))
            self.assertEqual(db.execute('select page_id,rev,ties,outcome,digest from fresh order by 1').fetchall(),
                [(2,20,1,'three_key_text','abc'),(3,32,2,'tied','abc'),(4,40,1,'no_event',None)])
            db.execute('create temp table candidate as select * from expected order by page_id desc')
            self.assertEqual(sum(r[0] for r in node.compare(db,'expected',4)),4)
            db.execute("update candidate set digest='' where page_id=4")
            with self.assertRaises(ValueError):node.compare(db,'expected',4)

    def test_reject_unsafe_rows(self):
        for reason,lines in [
            ('old page',[row(1,10)]),('old representative',[row(2,8)]),
            ('old hidden revision',[row(2,9)]),('repeated revision',[row(2,10),row(3,10)]),
            ('beyond range',[row(5,10)]),('cutoff',[row(2,10,'2025-02-01 00:00:00')]),
            ('different times',[row(2,20),row(2,21,'2024-12-01 00:00:00')])]:
            with self.subTest(reason=reason),setup() as db,self.assertRaises(AssertionError):
                run(db,lines)
        with setup() as db,self.assertRaises(AssertionError):
            run(db,[row(3,30)],tied=[[1,1,8]])

    def test_invalid_comparison(self):
        for sql in ['delete from candidate where page_id=2',
                    'insert into candidate select * from candidate limit 1',
                    'update candidate set page_id=17 where page_id=2']:
            with self.subTest(sql=sql),setup() as db:
                run(db,[row(2,20)])
                db.execute('create temp table candidate as select * from expected')
                db.execute(sql)
                with self.assertRaises((ValueError,AssertionError)):node.compare(db,'expected',2)

    def test_transport_checks(self):
        data=packet([row(2,20)])
        ties_raw=json.dumps([[1,1,8],[1,1,9]]).encode()
        ties=zlib.compress(ties_raw)
        expected=dict(end=1428,shadow=True,ties=(len(ties),node.digest(ties)),
            ties_raw=node.digest(ties_raw),ties_count=2,
            inputs=[[f'p{i}',i,i,1,len(data),node.digest(data)] for i in range(1405,1429)])
        stream=data*24+ties
        self.assertEqual(len(node.load_inputs(io.BytesIO(stream),expected)[0]),24)
        for bad in [b'X'+stream[1:],stream[:-1],stream+b'x']:
            with self.assertRaises((AssertionError,ValueError)):node.load_inputs(io.BytesIO(bad),expected)
        expected['inputs'][4][1]=1408
        with self.assertRaises(AssertionError):node.load_inputs(io.BytesIO(stream),expected)

    def test_only_reserved_batches(self):
        node.validate_window(1428,True)
        for n in range(1932,2485,24):node.validate_window(n,False)
        for n,shadow in [(1428,False),(1932,True),(1908,False),(1920,False),(2508,False)]:
            with self.assertRaises(ValueError):node.validate_window(n,shadow)
        with patch.object(client,'execute') as execute:
            with self.assertRaises(AssertionError):client.publish_batch(1908,1932)
            execute.assert_not_called()


if __name__=='__main__':unittest.main()
