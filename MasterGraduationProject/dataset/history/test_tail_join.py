"""Offline tests only. No host, network, or existing archive writes."""
import ast
import csv
import gzip
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import tail_join as t


P = 4848272
JOBS = ['p06', 'tail29_001', 'tail29_002']


def row(rev, parent, ts='2024-01-01 00:00:00', pid=P, status='ok'):
    return (pid, rev, ts, parent, 1, status, 'a' if status=='ok' else None, 'no_directive', '', '')


class Contract(unittest.TestCase):
    def test_bind_every_split_page(self):
        from tail_acquire import R, pending
        plan = pending()
        assigned = {x['file']: 'tail29_%03d' % i for i,x in enumerate(plan, 1)}
        with (R/'annual_archive_routes.csv').open(encoding='utf-8-sig', newline='') as f:
            entries = list(csv.DictReader(f))
        pages = {int(r['start_page']) for r in entries if r['kind']=='revision_piece'}
        self.assertEqual(len(pages), 61)
        with patch('tail_acquire.pending', return_value=plan):
            count = 0
            for page in pages:
                refs = sorted((r for r in entries if int(r['start_page'])<=page<=int(r['end_page'])),
                              key=lambda r: r['kind'])
                jobs = [assigned.get(r['file'], 'p06') for r in refs]
                req = t.request(page, 'gpu05', jobs)
                self.assertEqual([x['file'] for x in req['sources']], [r['file'] for r in refs])
                count += len(jobs)-1
            self.assertEqual(count, 256)
            for jobs in [JOBS[:2], JOBS[1:]+JOBS[:1], JOBS+['tail29_003'], JOBS+JOBS[:1]]:
                with self.assertRaises(ValueError):
                    t.request(P, 'gpu05', jobs)
            with self.assertRaises(ValueError):
                t.request(P, 'gpu04', JOBS)

    def test_node_source_has_no_windows_import_at_execution(self):
        source = Path(t.__file__).read_text(encoding='utf8')
        ast.parse(source, feature_version=(3,8))
        namespace = {}
        exec(compile(source, '<node>', 'exec'), namespace)
        self.assertTrue(callable(namespace['node']))

    def test_remote_timeout_and_incomplete_local_proof(self):
        response = dict(page=P, host='gpu05', sources=[dict(job=j) for j in JOBS],
                        integrated=False, status='verified', reasons=[])
        with patch('land.remote') as remote, patch('tail_join.Path.is_file', return_value=False), \
                patch('tail_join.request', return_value=dict(sources=response['sources'])):
            remote.return_value.stdout = json.dumps(response).encode()
            result = t.audit(P, 'gpu05', JOBS)
            self.assertEqual(remote.call_args.kwargs['timeout'], 360)
            self.assertEqual(result['status'], 'blocked')
            self.assertEqual(result['missing_local_proofs'], JOBS)

    def test_existing_manifest_and_tampered_copy(self):
        spec = t.request(P, 'gpu05', JOBS)['sources'][0]
        d = Path(t.__file__).parent/'private/expansion'
        hashes = json.loads((d/'p06.done').read_bytes())['ack']['hashes']
        proof = json.loads((d/'p06.proof').read_bytes())
        result = dict(file=spec['file'], sha256=spec['sha256'], manifest=proof['receipt'],
                      manifest_sha256=t.hashlib.sha256(''.join(hashes[k]+'  '+k+'\n'
                      for k in sorted(hashes)).encode()).hexdigest(),
                      spec_sha256=t.sha(d/'p06.json'), hashes={k.split('/')[-1]:v for k,v in hashes.items()})
        report = dict(sources=[result])
        t.verify_local(dict(sources=[spec]),report,d.parent)
        self.assertEqual(report['missing_local_proofs'],[])
        result['manifest_sha256'] = 'changed'
        with self.assertRaisesRegex(ValueError, 'saved manifest'):
            t.verify_local(dict(sources=[spec]),report,d.parent)

    def test_branch_cycle_and_gap(self):
        report = t.reconcile(P, 'm', {'m':[], 'a':[row(1,0), row(2,1), row(3,1), row(4,5)],
                                          'b':[row(5,4), row(6,7), row(8,6)]})
        self.assertEqual(report['counts']['cycle'], 1)
        self.assertEqual(report['counts']['branching'], 1)
        self.assertEqual(report['counts']['missing_parent'], 1)
        self.assertEqual(report['examples']['missing_parent'], [(6,7)])
        self.assertTrue(report['opening_tied'])
        self.assertEqual(len(report['opening']), 7)

    def test_conflict_and_duplicate(self):
        report = t.reconcile(P, 'm', {'m':[row(1,0)], 'a':[row(1,0),row(2,1)],
                                          'b':[row(2,0), row(3,2, status='missing')]})
        self.assertEqual(report['counts']['duplicate_revision'], 1)
        self.assertEqual(report['counts']['conflicting_revision'], 1)
        self.assertEqual(report['counts']['unreadable_body'], 1)
        self.assertIn('existing_opening_changed', report['reasons'])

    def test_order_and_opening_boundary(self):
        data = {'m':[], 'a':[row(5,1,'2025-02-01 00:00:00'), row(1,8,'2025-01-31 23:59:59')],
                'b':[row(8,0)]}
        for d in [data, dict(reversed(data.items()))]:
            report = t.reconcile(P, 'm', d)
            self.assertEqual(report['reasons'], [])
            self.assertTrue(report['adds_opening'])
            self.assertFalse(report['main_has_pre_stop_revision'])
            self.assertEqual(report['opening'][0]['rev'], 1)
            self.assertEqual(report['cross_parent_edges'], 1)
        data['b'] = [row(8,0,'2025-02-02 00:00:00')]
        self.assertIn('parent_later', t.reconcile(P, 'm', data)['reasons'])


class Storage(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()/'phase2_20261225'
        (self.root/'inputs').mkdir(parents=True)
        self.req = dict(page=P, host='gpu05', sources=[])
        host = patch('tail_join.socket.gethostname', return_value='gpu05')
        host.start()
        self.addCleanup(host.stop)

    def add(self, rows, future=0, wrong_export=False):
        job = JOBS[len(self.req['sources'])]
        path = self.root/'shards'/job
        path.mkdir(parents=True)
        archive = self.root/'inputs'/(job+'.xml.7z')
        archive.write_bytes(job.encode())
        spec = dict(job=job, file=archive.name, sha256=t.sha(archive), bytes=len(job),
                    lo=P, hi=P if job!='p06' else P+1, host='gpu05')
        self.req['sources'].append(spec)
        (self.root/'inputs'/(job+'.json')).write_text(json.dumps(spec), encoding='utf8')
        (path/'body.zst').write_bytes(b'test')
        (path/'stats.json').write_text(json.dumps(dict(source=archive.name, sha256=t.sha(archive),
            counts=dict(total=len(rows)+future, future=future, pages=1))), encoding='utf8')
        db = sqlite3.connect(path/'index.sqlite')
        db.execute('create table revision(page,rev integer primary key,ts,parent,bytes,status,digest,kind,target,fragment)')
        db.executemany('insert into revision values (?,?,?,?,?,?,?,?,?,?)', rows)
        db.commit()
        db.close()
        with gzip.open(path/'opening.tsv.gz','wt',encoding='utf8') as f:
            for r in t.opening(rows):
                if not wrong_export:
                    f.write('\t'.join(str(x) for x in r[:8])+'\n')
        receipt = self.root/('UPLOAD_SHA256_20261229_body_'+job+'.txt')
        receipt.write_text(''.join(t.sha(path/n)+'  '+(path/n).relative_to(self.root.parent).as_posix()+'\n'
                             for n in t.FILES), encoding='utf8')

    def test_read_only_and_no_future_rows(self):
        self.add([row(22,0,pid=P+1)])
        self.add([], future=1)
        self.add([row(4,0)])
        before = {p:t.sha(p) for p in self.root.rglob('*') if p.is_file()}
        report = t.node(self.req, self.root)
        self.assertEqual(report['status'], 'verified')
        self.assertEqual(report['main_opening'], [])
        self.assertEqual(report['sources'][1]['archive_future'], 1)
        self.assertEqual(before, {p:t.sha(p) for p in self.root.rglob('*') if p.is_file()})
        json.dumps(report)
        (self.root/'shards'/'tail29_001'/'body.zst').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'receipt'):
            t.node(self.req, self.root)

    def test_collision_with_other_main_page(self):
        self.add([row(2,0,pid=P+1)])
        self.add([row(2,1,'2024-12-25 09:00:00')])
        self.add([row(1,0)])
        report = t.node(self.req,self.root)
        self.assertEqual(report['status'],'blocked')
        self.assertEqual(report['foreign_count'],1)
        self.assertIn('foreign_revision',report['reasons'])

    def test_wrong_piece_page(self):
        self.add([row(1,0)])
        self.add([row(2,1,pid=P+1)])
        with self.assertRaisesRegex(ValueError, 'piece ownership'):
            t.node(self.req,self.root)

    def test_wrong_opening_export(self):
        self.add([row(2,0)], wrong_export=True)
        self.add([row(3,2)])
        with self.assertRaisesRegex(ValueError, 'opening export'):
            t.node(self.req,self.root)


if __name__ == '__main__':
    unittest.main()
