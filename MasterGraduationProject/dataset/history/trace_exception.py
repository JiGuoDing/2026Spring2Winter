"""Find the unaligned December revision by ID in both the derived and raw events. No editor fields."""
from importer import records
from base import *
def run():
    c=db(threads=1,limit='175MB')
    pid,rev,ts=json.loads((R/'gap_015.json').read_bytes())['examples_absent'][0]
    v=c.execute("""select parent,nbytes,digest,kind from read_parquet('private/sample/xml_without_annual_claim.parquet')
          where page_id=? and rev=? and ts=?""",[pid,rev,ts]).fetchone()
    f=P/'events/2024-12.parquet'
    x=c.execute("""select source_row,page_id,rev,ts,ns,parent,nbytes,content_hash from read_parquet(?)
            where rev=? or page_id=?""",[f.as_posix(),rev,pid]).fetchall()
    print('derived',v,x[:6],flush=True);c.close()
    meta=json.loads(f.with_suffix('.json').read_bytes())
    path=source(meta['input'])
    assert sha(path)==meta['sha256']
    raw=[]
    for i,line in enumerate(records(path),1):
        if str(rev).encode() not in line and str(pid).encode() not in line:continue
        z=line.split(b'\t')
        if z[60]==str(rev).encode() or z[28]==str(pid).encode():
            raw.append(dict(line=i,entity=z[2].decode(),time=z[4].decode(),page=z[28].decode(),
               revision=z[60].decode(),namespace=z[31].decode(),parent=z[61].decode(),
               nbytes=z[65].decode(),digest=z[67].decode()))
    assert i==meta['raw_rows']
    res=dict(expected_page=pid,expected_rev=rev,expected_time=ts,xml=v,raw=raw,
           raw_scan_rows=i,derived_rows=len(x),source_sha256=meta['sha256'],reassigned=False)
    js(R/'december_exception.json',res);print(res)
if __name__=='__main__':run()
