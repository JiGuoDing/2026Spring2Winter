"""Wait for the existing 289-month lookup, verify and mirror its small result once."""
from stable_identity29_parent_check import EXTRACT,ROWS,REPORT
from history_ship29 import guard
from archive_frame29 import bundle
from base import D,R,sha
from jan_ranges import read
import time,sys,subprocess

def check(write):
    start=time.monotonic()
    while not EXTRACT.exists():
        if not write or time.monotonic()-start>86400:raise RuntimeError('waiting for existing monthly lookup')
        time.sleep(40)
    if write:time.sleep(3)
    tool=D/'stable_identity29_parent_check.py'
    for mode in (['--save','--check'] if write else ['--check']):
        subprocess.run([sys.executable,'-B','-X','utf8',str(tool),mode],cwd=D,check=True)
    assert __debug__
    doc=read(REPORT)
    assert doc['source_sha256']==sha(EXTRACT) and doc['details_sha256']==sha(ROWS)
    assert doc['summary']['targets']==1329 and doc['script']==sha(tool)
    files=[REPORT,ROWS,EXTRACT,tool,D/'test_stable_identity29_parent_check.py',D/'parent_store29.py']
    print(bundle('stable_parents29',{p.name:p for p in files},write,R/'stable_parents29_storage.json'))
if __name__=='__main__':
    with guard('parent_store'):check(sys.argv[1:]==['--follow'])
