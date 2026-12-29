"""Offline checks for the pinned 1428 projection, disjoint cohorts and publication gates."""
import hashlib
import json
import unittest

if __package__:
    from .universe_build import DEST,LIVE,MANIFEST,RAW,ORDER,TYPES,digest,disjoint,duckdb,inputs,validate
else:
    from universe_build import DEST,LIVE,MANIFEST,RAW,ORDER,TYPES,digest,disjoint,duckdb,inputs,validate


class Universe(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db=duckdb.connect(config={'threads':1,'memory_limit':'512MB','temp_directory':''})
        cls.manifest=json.loads(MANIFEST.read_bytes())
        for name in ORDER:
            cls.db.execute(f'create table {name} as from read_parquet(?)',[str(DEST/f'universe_{name}.parquet')])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_hashes(self):
        self.assertEqual(self.manifest['source']['spec'],inputs())
        self.assertEqual(digest(RAW),self.manifest['source_stream_sha256'])
        for table in TYPES:
            report=self.manifest['tables'][table]
            self.assertEqual(report['sha256'],digest(DEST/f'universe_{table}.parquet'))
            self.assertEqual(report['rows'],self.db.execute(f'select count(*) from {table}').fetchone()[0])

    def test_gates_and_disjoint_ids(self):
        disjoint(self.db,LIVE/'objects_pages.parquet')
        facts=validate(self.db,self.manifest['source'])
        self.assertEqual(facts['id_list_sha256'],self.manifest['id_list_sha256'])
        self.assertEqual(self.manifest['tables']['pages']['rows'],50000)

    def test_detect_overlap(self):
        with self.assertRaises(AssertionError):
            disjoint(self.db,DEST/'universe_pages.parquet')

    def test_sha_priority_stability(self):
        seed=self.manifest['source']['spec']['seed']
        chosen=self.db.execute('select page_id,sha256(? || page_id::varchar) from pages order by page_id',[seed]).fetchall()
        self.assertTrue(all(hashlib.sha256((seed+str(page)).encode()).hexdigest()==key for page,key in chosen))


if __name__=='__main__':unittest.main()
