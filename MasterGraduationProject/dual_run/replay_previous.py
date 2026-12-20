"""Check two historical integrations with their own locked source snapshots."""
from pathlib import Path
from zipfile import ZipFile
import subprocess
import sys
from .candidate import sha
from .runtime import ROOT,EXP,read
import shutil

SOURCES={
    'exp3_answer_20261220_1346':('final_sources.zip','6e3416dc84770f8584f5ce3db08bd0b6905184cf076a3a5e70108a21a8272ab1','answer_pack'),
    'exp3_policy_20261220_113144':('sources.zip','4d39b6b840721d01083d2f1c72ee8ea15381330803d94e6b13c3b2784350598e','policy_pack')}


def verify(destination):
    for batch,(archive,h,module) in SOURCES.items():
        src=ROOT/'docs/operations'/batch
        if sha(src/archive)!=h:
            raise ValueError('Unrecognized historical code')
        for line in (src/'SHA256SUMS.txt').read_text('utf-8-sig').splitlines():
            checksum,name=line.split('  ',1)
            assert sha(src/name)==checksum
        stage=destination/batch
        stage.mkdir(parents=True,exist_ok=False)
        with ZipFile(src/archive) as z:
            for k in z.namelist():
                path=stage/k
                if not path.resolve().is_relative_to(stage.resolve()) or path.suffix!='.py':
                    raise ValueError(k)
                path.parent.mkdir(parents=True,exist_ok=True)
                with path.open('xb')as f:
                    f.write(z.read(k))
        subprocess.run([sys.executable,'-B','-m','dual_run.'+module,'verify',str(src),'rebuild'],
                       cwd=stage,check=True)


def verify_integration(destination):
    """Verify the preceding full integration without changing its code or data."""
    src=ROOT/'docs/operations/exp3_integration_20261220_1442'
    for line in (src/'SHA256SUMS.txt').read_text('utf-8-sig').splitlines():
        checksum,name=line.split('  ',1)
        assert sha(src/name)==checksum
    source=src/'evidence/source.zip'
    if sha(source)!='becbc93e0882a3eb44d29d4d417b918f3df364c04b09f384042c1995b6a21124':
        raise ValueError('Unknown integration snapshot')
    stage=destination/src.name
    stage.mkdir(parents=True,exist_ok=False)
    with ZipFile(source) as z:
        for member in z.namelist():
            path=stage/member
            if not path.resolve().is_relative_to(stage.resolve()) or path.suffix!='.py':
                raise ValueError(member)
            path.parent.mkdir(parents=True,exist_ok=True)
            with path.open('xb') as handle:
                handle.write(z.read(member))
    for name in ['MANIFEST.json',*read(EXP/'MANIFEST.json')['files']]:
        path=stage/EXP.relative_to(ROOT)/name
        assert path.resolve().is_relative_to(stage.resolve())
        if path.exists():
            assert sha(path)==sha(EXP/name)
            continue
        path.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(EXP/name,path)
    subprocess.run([sys.executable,'-B','-m','dual_run.integration_review','verify',
                    str(src/'evidence'),'rebuild'],cwd=stage,check=True)


if __name__=='__main__':
    assert __debug__
    verify(Path(sys.argv[1]).resolve())
    if '--integration' in sys.argv[2:]:
        verify_integration(Path(sys.argv[1]).resolve())
