"""Fetch a pinned binary wheel into isolated storage. No package installation on the system."""
from land import *
import requests
NAME='duckdb-1.4.3-cp313-cp313-manylinux_2_26_x86_64.manylinux_2_28_x86_64.whl'
PIN='a2813f4635f4d6681cc3304020374c46aca82758c6740d7edbc237fe3aae2744'
if __name__=='__main__':
    dst=P/NAME
    if not dst.exists():
        meta=requests.get('https://pypi.org/pypi/duckdb/1.4.3/json',timeout=20).json()
        ref,=[x for x in meta['urls'] if x['filename']==NAME]
        assert ref['digests']['sha256']==PIN and ref['url'].startswith('https://files.pythonhosted.org/')
        body=requests.get(ref['url'],timeout=120)
        body.raise_for_status()
        assert hashlib.sha256(body.content).hexdigest()==PIN
        with dst.open('xb') as f:f.write(body.content)
    assert sha(dst)==PIN
    if not (P/'logs/gpu04_history_engine.json').exists():
        send('gpu04','history_engine',{'runtime/'+NAME:dst})
    code=f"""from node_audit import *
import zipfile
preflight()
f=ROOT/'runtime'/'{NAME}'
assert digest(f)=='{PIN}'
folder=ROOT/'runtime'/'python313'
folder.mkdir()
with zipfile.ZipFile(f) as z:
    assert all((folder/n).resolve().is_relative_to(folder) for n in z.namelist())
    z.extractall(folder)
sys.path.insert(0,str(folder))
import duckdb
assert duckdb.__version__=='1.4.3'
print(record('history_engine_unpacked',[p for p in folder.rglob('*') if p.is_file()],'PyPI duckdb 1.4.3 已校验 wheel','在建设版本内隔离运行，未修改系统环境')['files'])
"""
    remote('gpu04',f'cd {ROOT}/control && nice -n 15 /data1/jgd/software/miniconda3/bin/python -B -',input=code.encode())
