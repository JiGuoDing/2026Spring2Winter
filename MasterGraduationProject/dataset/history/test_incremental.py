"""Small, isolated comparison with the full-build SQL, including cross-batch duplicate rejection."""
import gzip, tempfile, unittest, io
from pathlib import Path
from unittest.mock import patch
from contextlib import redirect_stdout
import body_checkpoint as b

class Projection(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p=self.p=Path(tmp.name)
        scope=patch.multiple(b,home=p,S=p,R=p)
        scope.start()
        self.addCleanup(scope.stop)
        conn=b.db(threads=1,limit='120MB')
        frame=p/'prefix_018.parquet'
        conn.execute(f"""copy (select i page_id,i rev,timestamp '2025-01-01' ts,
          case when i=8 then 'outside_main' else 'candidate' end flag from range(1,25) s(i))
          to '{frame.as_posix()}' (format parquet)""")
        conn.close()
        b.js(p/'prefix_018.json',dict(frame_sha256=b.sha(frame)))
        self.entries=[dict(job='p'+str(i),file=str(i)) for i in range(1,26)]
        self.routes=[dict(file=str(i)) for i in range(1,26)]
        self.lines={}
        for i in range(1,26):
            rev=100 if i==9 else i
            kind={3:'direct',4:'qualified',5:'other'}.get(i,'no_directive')
            state='missing' if i==6 else 'ok'
            self.lines[i]=f'{i}\t{rev}\t2025-01-01 00:00:00\t0\t8\t{state}\td\t{kind}\n'
            if i in (1,2):self.lines[i]+=self.lines[i].replace(f'{i}\t{i}\t',f'{i}\t{1000+i}\t',1)
            self.write(i,self.lines[i])
        self.run_merge(588,1,2,'xml588_months18')

    def write(self,i,text):
        with gzip.open(self.p/f'p{i}.tsv.gz','wt',encoding='utf-8',newline='') as stream:stream.write(text)

    def run_merge(self,end,length,count,name):
        with redirect_stdout(io.StringIO()):
            b.merge_projection(end,18,name,self.entries[:length],{'routes':self.routes[:length]},{'opening_rows':count})

    def test_matches_full_rebuild(self):
        self.run_merge(612,25,27,'increment')
        self.run_merge(588,25,27,'full')
        conn=b.db(threads=1,limit='120MB')
        self.addCleanup(conn.close)
        def read(name):
            return conn.execute("from read_parquet(?) order by page_id",[str(self.p/(name+'.parquet'))]).fetchall()
        got=read('increment')
        self.assertEqual(got,read('full'))
        self.assertEqual((len(got),got[1][1],got[1][-1],got[-1][-1]),(25,2,'tied','no_event'))

    def test_old_nonrepresentative_id_rejected(self):
        self.write(3,self.lines[3].replace('3\t3\t','3\t1001\t'))
        with self.assertRaises(AssertionError):self.run_merge(612,25,27,'duplicate')
        self.assertFalse((self.p/'duplicate.parquet').exists())

    def test_cutoff_excluded(self):
        self.write(3,self.lines[3].replace('2025-01-01','2025-02-01'))
        with self.assertRaises(AssertionError):self.run_merge(612,25,27,'future')
        self.assertFalse((self.p/'future.parquet').exists())

if __name__=='__main__':unittest.main()
