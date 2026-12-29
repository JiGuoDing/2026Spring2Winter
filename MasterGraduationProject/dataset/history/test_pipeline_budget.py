"""No network, no database or staging writes."""
import unittest,threading,subprocess
import next_archives as archive
from unittest.mock import patch,Mock
from pathlib import Path
import extend_bodies as ex
import fetch
import storage_budget as budget
from storage_budget import check,LIMIT

class Budget(unittest.TestCase):
    def test_combined_gate_counts_files_outside_phase_two(self):
        def sample(host,root):
            self.assertEqual(root,'/data1/jgd/workplace/agent_trace_dataset')
            return dict(bytes=LIMIT//2+1,parts={'phase2_20261225':LIMIT//2,'older':1},changed_during_scan=0)
        with patch.object(budget,'scan',side_effect=sample),patch.object(budget,'local',return_value={}):
            result=budget.measure(whole_root=True)
        self.assertFalse(result['within_budget'])
        self.assertEqual(result['remaining_bytes'],-2)
        with self.assertRaises(ValueError):budget.scan('gpu04','/data1')

    def test_two_nodes_combined_decimal(self):
        def entry(n):return dict(bytes=n,parts={'inputs':n},changed_during_scan=0)
        hosts={'gpu04':entry(LIMIT-1),'gpu05':entry(1)}
        self.assertTrue(check(hosts)['within_budget'])
        hosts['gpu05']=entry(2)
        self.assertFalse(check(hosts)['within_budget'])
        hosts['gpu05']['changed_during_scan']=1
        self.assertFalse(check(hosts)['stable_paths'])
        hosts['gpu05']['bytes']=3
        with self.assertRaises(ValueError):check(hosts)
        del hosts['gpu05']
        with self.assertRaises(ValueError):check(hosts)

class DetachedDecoder(unittest.TestCase):
    def test_lost_launch_receipt_and_busy_worker(self):
        answers=[subprocess.TimeoutExpired('ssh',90),Mock(stdout=b'busy\n'),
                 subprocess.CalledProcessError(255,'ssh'),Mock(stdout=b'ready\n')]
        with patch.object(archive,'remote',side_effect=answers) as ssh,patch.object(archive.time,'sleep'), \
             patch('resume_body_jobs.wait_job') as collect,patch.object(archive,'home') as home:
            (home/'p637.proof').is_file.return_value=True
            archive.launch_and_collect('gpu04',dict(job='p637',sha256='1'*64))
            self.assertEqual([a.args[1].split()[-1] for a in ssh.call_args_list],['launch','launch','poll','poll'])
            collect.assert_called_once_with(637)

    def test_no_local_receipt_no_completion(self):
        with patch.object(archive,'remote',return_value=Mock(stdout=b'ready\n')), \
             patch('resume_body_jobs.wait_job'),patch.object(archive,'home') as home:
            (home/'p638.proof').is_file.return_value=False
            with self.assertRaisesRegex(RuntimeError,'receipt missing'):
                archive.launch_and_collect('gpu05',dict(job='p638',sha256='1'*64))

    def test_bad_remote_state_never_resubmits(self):
        with patch.object(archive,'remote',side_effect=[Mock(stdout=b'started 45'),Mock(stdout=b'absent')]) as ssh, \
             patch.object(archive.time,'sleep'),patch('resume_body_jobs.wait_job') as collect:
            with self.assertRaisesRegex(RuntimeError,'unexpected worker'):
                archive.launch_and_collect('gpu04',dict(job='p637',sha256='1'*64))
            self.assertEqual(ssh.call_count,2)
            collect.assert_not_called()

class Prefetch(unittest.TestCase):
    def test_boundary_parent_owns_first_download(self):
        with patch.object(ex,'choices',side_effect=AssertionError('unexpected batch')):
            for first in [613,733,877]:
                ex.prefetch_next(first,threading.Event())

    def test_parallel_distinct_verified_files(self):
        expected=ex.read(ex.R/'ranges_685_708.json')
        seen=[];lock=threading.Lock()
        other=threading.Barrier(2,timeout=5)
        def accept(src,stop):
            other.wait()
            with lock:seen.append((src['file'],src['official_sha256']))
        with patch.object(fetch,'get_one',side_effect=accept),patch.object(ex,'ensure_space'):
            ex.prefetch_next(661,threading.Event())
        self.assertCountEqual(seen,[(x['file'],x['sha256']) for x in expected])

    def test_download_failure_stops_peers(self):
        stopped=threading.Event()
        def fail(src,stop):raise ValueError('short response')
        with patch.object(fetch,'get_one',side_effect=fail),patch.object(ex,'ensure_space'):
            with self.assertRaisesRegex(ValueError,'short response'):ex.prefetch_next(661,stopped)
        self.assertTrue(stopped.is_set())

    def test_reject_mismatched_route(self):
        expected=ex.read(ex.R/'ranges_685_708.json')
        expected[-1]['sha256']='wrong'
        jobs=ex.choices(685)
        with patch.object(ex,'choices',return_value=jobs),patch.object(ex,'read',return_value=expected),patch.object(fetch,'get_one') as get:
            with self.assertRaises(AssertionError):ex.prefetch_next(661,threading.Event())
            get.assert_not_called()

    def test_stopped_download_cannot_publish(self):
        stopped=threading.Event();stopped.set()
        with patch.object(fetch,'source',return_value=Path('not-a-live-source')),patch.object(fetch,'ensure_space'),patch.object(fetch.requests,'get') as get:
            fetch.get_one({'file':'sample','url':'https://dumps.wikimedia.org/other/sample','bytes':12},stop=stopped)
            get.assert_not_called()

    def test_actual_batch_schedule_without_publication(self):
        plan=ex.read(ex.R/'ranges_637_660.json')
        seen,progress=[],[]
        def verify(i):return dict(plan[i-637],counts={'ok':1}) if i>=637 else {'file':str(i)}
        read=ex.read
        def metadata(p):
            if p.name=='catalog_xml636_months18.json':
                return {'routes':[{'file':str(i)} for i in range(638)]}
            return read(p)
        def emit(path,obj):progress.append(obj)
        for fail in (False,True):
            seen.clear();progress.clear()
            def handle(i,r):
                if fail and i==637:raise ValueError('bad digest')
                seen.append(r['file'])
            with patch.object(ex.sys,'argv',['resume_body_jobs.py','--after-catalog','--run']),patch.object(ex,'read',side_effect=metadata), \
                patch.object(ex,'js',side_effect=emit),patch.object(ex,'ensure_space'),patch.object(ex,'wait_file'), \
                patch.object(ex,'remote'),patch.object(ex,'verify',side_effect=verify),patch.object(ex,'process_one',side_effect=handle), \
                patch.object(ex,'prefetch_next'),patch.object(ex,'publish_batch') as publish:
                if fail:
                    with self.assertRaises(AssertionError):ex.run(637)
                    publish.assert_not_called()
                    self.assertIn('p638',progress[-1]['failures'])
                else:
                    ex.run(637)
                    publish.assert_called_once_with(637,660)
                    self.assertCountEqual(seen,[r['file'] for r in plan])
                    self.assertEqual(progress[-1]['verified'],24)
                    self.assertFalse(progress[-1]['remaining'])

if __name__=='__main__':unittest.main()
