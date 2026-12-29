"""Local invariants. No real source writes, HTTP, or SSH."""
from unittest import TestCase
from unittest.mock import patch
from types import SimpleNamespace
from pathlib import Path
import importlib.util
import sqlite3
from release_space import ALLOCATIONS,TARGET,LIMIT,DATASET_ROOT,layout,physical_gate
from bridge_sources import safe_gap


def window_module():
    mock=SimpleNamespace(BASE=None,ROOT=None,codec=None,digest=None)
    spec=importlib.util.spec_from_file_location('window_probe',Path(__file__).with_name('window_store_node.py'))
    mod=importlib.util.module_from_spec(spec)
    with patch.dict('sys.modules',{'pack_history':mock}):
        spec.loader.exec_module(mod)
    return mod


class ProjectionTests(TestCase):
    def test_boundaries_and_parent_depth(self):
        w=window_module()
        c=sqlite3.connect(':memory:')
        self.addCleanup(c.close)
        c.execute("attach ':memory:' as src")
        c.execute('create table src.revision(rev integer primary key,page integer,ts text,parent integer,status text)')
        c.executemany('insert into src.revision values(?,?,?,?,?)',[
            (1,1,'2023-01-01',0,'ok'),(2,1,'2023-02-01',1,'ok'),
            (3,1,'2024-11-30 23:59:59',2,'ok'),(4,1,'2024-11-30 23:59:59',2,'missing'),
            (5,1,w.START,3,'empty'),(6,1,w.OPEN,5,'inconsistent'),
            (7,1,w.END,6,'ok'),(8,2,w.END,0,'ok'),
            (9,3,'2025-03-07 23:59:59',999,'ok')])
        self.assertEqual(w.select_window(c),5)
        self.assertEqual(list(c.execute('select rev from chosen order by rev')),[(2,),(3,),(4,),(5,),(6,),(9,)])

    def test_no_fallback_from_hidden_and_no_lookahead(self):
        w=window_module()
        c=sqlite3.connect(':memory:')
        self.addCleanup(c.close)
        c.execute('create table revision(page,rev,ts,parent,bytes,status,digest,kind)')
        c.executemany('insert into revision values(?,?,?,0,0,?,null,null)',[
            (1,1,'2025-01-30','ok'),(1,2,'2025-01-31','missing'),
            (1,3,w.OPEN,'ok'),(2,4,'2025-01-31','ok'),(2,5,'2025-01-31','empty')])
        self.assertEqual([(x[1],x[5]) for x in w.opening_rows(c,'revision')],[(2,'missing'),(4,'ok'),(5,'empty')])

    def test_budget(self):
        x=layout(ALLOCATIONS)
        self.assertTrue(x['meets_plan'])
        self.assertEqual(x['total'],TARGET)
        self.assertEqual(x['remaining'],LIMIT-TARGET)
        self.assertFalse(layout(dict(ALLOCATIONS,archive=300*10**9))['fits_total'])
        self.assertFalse(layout(dict(ALLOCATIONS,archive=201*10**9,window=125*10**9))['meets_plan'])
        for bad in [{},dict(ALLOCATIONS,archive=-1),dict(ALLOCATIONS,archive=1.1)]:
            with self.assertRaises(ValueError):layout(bad)

    def test_combined_cap_and_unstable_scan(self):
        def host(n):return dict(changed_during_scan=0,bytes=n,parts={'data':n})
        row=dict(root=DATASET_ROOT,physical=LIMIT,stable_paths=True,
                 hosts={'gpu04':host(LIMIT//2),'gpu05':host(LIMIT//2)})
        self.assertTrue(physical_gate(row)['within_budget'])
        row['hosts']['gpu04']=host(LIMIT//2+1)
        row['physical']+=1
        self.assertFalse(physical_gate(row)['within_budget'])
        row['hosts']['gpu04']['changed_during_scan']=1
        with self.assertRaises(ValueError):physical_gate(row)
        with self.assertRaises(ValueError):physical_gate(dict(row,hosts={}))

    def test_tail_staging_respects_primary(self):
        paths=[Path(f'{i}.7z') for i in range(5)]
        with patch.object(Path,'exists',lambda path:path.name in ('0.7z','1.7z.incomplete')):
            self.assertTrue(safe_gap(paths,4))
            self.assertFalse(safe_gap(paths,3))
            self.assertFalse(safe_gap(paths,1))
        with patch.object(Path,'exists',lambda path:path.name=='4.7z.incomplete'):
            self.assertFalse(safe_gap(paths,4))
