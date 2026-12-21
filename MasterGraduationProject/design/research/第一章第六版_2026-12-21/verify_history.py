"""Read-only historical audits. Rebuild the exact thesis file set in a temporary project."""
import json, os, shutil, subprocess, sys, tempfile, hashlib
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
BASE = 'sim/results/v5_tool_formal_20261221'
LAST = 'sim/results/v5_exp2_combined_20261221_r2'
E3 = 'docs/operations/exp3_formal_20261220_1553'
env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONHASHSEED='0',
           OPENBLAS_NUM_THREADS='1', MKL_NUM_THREADS='1', OMP_NUM_THREADS='1')
env.pop('PYTHONPATH', None)
def run(*args, cwd=ROOT):
    subprocess.run([sys.executable, '-B', *args], cwd=cwd, env=env, check=True)
def check():
    lock=json.loads((ROOT/LAST/'protocol.json').read_text('utf8'))['lock']
    with tempfile.TemporaryDirectory(prefix='ch1-archive-') as work:
        dest=Path(work)
        def copy(k):
            (dest/k).parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(ROOT/k,dest/k)
        for name in ['sim/tool_costs','sim/pilots',BASE,BASE+'_review',LAST,LAST+'_review',
                     *['sim/results/'+k for k in lock['legacy']['protected']]]:
            shutil.copytree(ROOT/name,dest/name)
        for d in ['dataset/common','dataset/contracts']:
            shutil.copytree(ROOT/d,dest/d,dirs_exist_ok=True)
        for p in (ROOT/'dataset/costs').glob('*.py'):
            copy(p.relative_to(ROOT))
        for p in (ROOT/'sim/tool_costs').rglob('profile.json'):
            for name in json.loads(p.read_bytes()).get('inputs',{}):
                assert (ROOT/name).resolve().is_relative_to(ROOT)
                copy(name)
        for p in (ROOT/'sim').glob('*.py'):
            copy(p.relative_to(ROOT))
        for k,h in {**lock['files'],**lock['legacy']['inputs']}.items():
            assert hashlib.sha256((ROOT/k).read_bytes()).hexdigest()==h,k
            copy(k)
        run('-m','sim.verify_formal_costs',BASE,BASE+'_review',cwd=dest)
        run('-m','sim.verify_combined',cwd=dest)
        for line in (ROOT/E3/'SHA256SUMS.txt').read_text('utf8').splitlines():
            h,k=line.split('  ',1)
            assert hashlib.sha256((ROOT/E3/k).read_bytes()).hexdigest()==h,k
        run(E3+'/verify_archive.py',str(dest/'recomputed'))
if __name__=='__main__':
    if not __debug__: raise RuntimeError("Enable Python assertions")
    check()
