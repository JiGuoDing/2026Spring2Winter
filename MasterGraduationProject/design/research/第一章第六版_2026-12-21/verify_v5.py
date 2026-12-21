"""Reconstruct fifth-draft document checks in an ephemeral, hash-verified directory."""
import hashlib, os, subprocess, sys, re, tempfile, shutil, zipfile
from pathlib import Path
from urllib.parse import unquote
if not __debug__: raise RuntimeError('Enable assertions')
H=Path(__file__).resolve().parent
root=H.parents[2]
archive='design/archive/第五版路径估值基线_2026-12-15'
v5='sim/results/v5_gdsf'
e3='dataset/darp_eval/exp3_multiscene'
revs=['9ddf1fd8b724102153150f388a17064cd76d7054','d49c07fce289f42b5583d67eb26a6a6f244a083b']
sha=lambda b:hashlib.sha256(b).hexdigest()
def manifest(p):
    return {name:h for h,name in (line.split('  ',1) for line in (root/p/'SHA256SUMS').read_text('utf8').splitlines())}
def copy_evidence(dest,early):
    def put(k,b):
        p=dest/k
        assert p.resolve().is_relative_to(dest)
        p.parent.mkdir(parents=True,exist_ok=True)
        if p.exists():assert p.read_bytes()==b,k
        else:p.write_bytes(b)
    def copy(k):
        src=root/k
        if (dest/k).exists():return
        assert src.resolve().is_relative_to(root)
        if src.is_file():put(k,src.read_bytes())
        elif src.is_dir():(dest/k).mkdir(parents=True,exist_ok=True)
        else:raise FileNotFoundError(k)
    with zipfile.ZipFile(H/'history/before-v6.zip') as backup:
        for k,h in manifest(v5).items():
            b=(root/k).read_bytes()
            if sha(b)!=h and k in backup.namelist(): b=backup.read(k)
            if sha(b)!=h:
                for rev in revs:
                    git=subprocess.run(['git','show',rev+':MasterGraduationProject/'+k],cwd=root,capture_output=True)
                    if git.returncode:continue
                    b=git.stdout
                    if sha(b)==h:break
                    b=b.replace(b'\n',b'\r\n')
                    if sha(b)==h:break
            assert sha(b)==h,k
            put(k,b)
    for k,h in manifest(archive).items():
        if k.startswith(('sim/results/','dataset/','thesis/ch1/figures/')):
            if not early and k in [e3+'/exp3_engine.py',e3+'/run_exp3_multiscene.py']:
                b=subprocess.check_output(['git','show',revs[0]+':MasterGraduationProject/'+k],cwd=root)
                assert sha(b).upper() in (root/'SESSION_HANDOFF.md').read_text('utf8')
                put(k,b)
                continue
            b=(root/archive/k).read_bytes()
            assert sha(b)==h
            put(k,b)
    for folder in [archive,'sim/results/v5_ch1','dataset/costs/repair_v2',e3+'/events',
                   'design/research/实验二_GDSF场景改造验证_2026-12-15',e3+'/runs/live_162_gemma26b_fp8',e3+'/runs/short_24_gemma26b_fp8','dataset/common']:
        for p in (root/folder).rglob('*'):
            if p.is_file() and '__pycache__' not in p.parts:copy(p.relative_to(root))
    copy(e3+'/SCHEMA_CONTRACT.json')
    copy(e3+'/docs/docs_v0.jsonl')
    copy(e3+'/short_streams.json')
    copy(e3+'/docs/docs_events.jsonl')
    copy('dataset/db/executor.py')
    for p in (root/e3/'db').rglob('*.sqlite'):copy(p.relative_to(root))
    for d in ('sim','dataset/costs'):
        for p in (root/d).glob('*.py'):copy(p.relative_to(root))
    for k in ['dataset/costs/deployment_profiles.json',v5+'/SHA256SUMS',e3+'/README.md','AGENTS.md','SESSION_HANDOFF.md','design/archive/README.md']:
        copy(k)
    for k in ['thesis/ch1/第一章_改后初稿_第五版.md','design/research/第五版第一章_实验设计_2026-12-11.md',
              'design/research/第五版第一章_重算成本感知GDSF研究基线里程碑_2026-12-15.md',
              'README.md','SESSION_HANDOFF.md','design/current/README.md','design/archive/README.md',archive+'/说明.md']:
        doc=dest/k
        for link in re.findall(r'\[[^\]\n]*\]\(([^)\n]+)\)',doc.read_text('utf8')):
            if link.startswith(('http:','https:','#')):continue
            copy((doc.parent/unquote(link).partition('#')[0]).resolve().relative_to(dest))
with tempfile.TemporaryDirectory(prefix='ch1-fifth-') as temp:
    target=Path(temp).resolve()
    copy_evidence(target,True)
    env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',PYTHONHASHSEED='0',OPENBLAS_NUM_THREADS='1')
    env.pop('PYTHONPATH',None)
    subprocess.run([sys.executable,'-B','-m','sim.audit_v5_ch1_consistency','--legacy-only'],cwd=target,env=env,check=True)
    later=target/'handoff_snapshot'
    copy_evidence(later,False)
    checks="""
from sim import audit_v5_ch1_consistency as a, audit_v5_gdsf as g
p=a.ROOT
a.audit_layer1_calibration(p)
e1=a.audit_layer2_exp1(p)
a.audit_layer3_exp2(p)
current=g.verify()
e3=a.audit_layer4_exp3(p)
a.audit_layer5_docs(p,e1=e1,e2=None,e3=e3)
files=a.verify_manifest(p,p/'sim/results/v5_gdsf/SHA256SUMS')
g.verify_documents(current,files)
print('PASS fifth draft, design, figures, handoff and',len(files),'baseline files in second snapshot')
"""
    subprocess.run([sys.executable,'-B','-c',checks],cwd=later,env=env,check=True)
