"""Raw redirect archive on gpu04. Mirror provenance and compact extracts to both hosts."""
from public_recheck30 import D,R,WORK,SQL,sha,encoded,save,read
from archive_frame29 import pack,HOSTS
import sys
def run(write):
    paths=[D/(n+'.py') for n in ['public_recheck30','test_public_recheck30','visibility30','redirect_table30','public_store30']]
    ap=read(R/'visibility30.json')
    assert ap['acquisition']==sha(D/'public_recheck30.py') and ap['not_returned']==132
    for name,h in ap['batches'].items():
        p=WORK/name;assert sha(p)==h;paths.append(p)
    pins={'visibility30':'bae1f9f5302973d4a76680cbd6be9ee666070fcab652de09c2a9647d90bbca5a',
          'redirect_table30':'9199e4eca4026a19a4bb3b49bc02c786cc9aa8696e8e2813abdc426c3bb0116d'}
    for n,h in pins.items():
        f=R/(n+'.json');data=WORK/(n+'.jsonl.gz')
        assert sha(f)==h and sha(data)==read(f)['details_sha256'] and sha(D/(n+'.py'))==read(f)['script']
        paths.extend([f,data])
    paths.append(WORK/'source.json')
    assert sha(WORK/SQL)==read(R/'redirect_table30.json')['source']==read(WORK/'source.json')['sha256']
    out=R/'public_recheck30_storage.json';receipts={}
    for host in HOSTS:
        files=paths+[WORK/SQL] if host=='gpu04' else paths
        receipts[host]=pack(host,'public_recheck30',{p.name:p for p in files},write and not out.exists())
    doc=dict(hosts=receipts,raw='gpu04',integrated=False,draw_allowed=False)
    if write:save(out,encoded(doc))
    assert read(out)==doc
    print(sha(out))
if __name__=='__main__':run(sys.argv[1:]==['--publish'])
