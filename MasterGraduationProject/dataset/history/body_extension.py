"""Check newly closed XML evidence against the revised 72-archive population without revising old outputs."""
from run_held import *
from body_checkpoint import verify,home
def build(n):
    assert n in (76,84,108)
    for _ in range(1440):
        if all((home/f'p{i:02}.proof').is_file() for i in range(73,n+1)):break
        time.sleep(90)
    else:raise TimeoutError(n)
    catalog=read(R/'ranges_061_084.json')
    if n==108:catalog+=read(R/'ranges_085_108.json')
    extras={};upload={}
    for i in range(73,n+1):
        packet=verify(i);entry=catalog[i-61]
        assert all(entry[key]==packet[key] for key in ['job','file','sha256','host'])
        name=packet['job']
        f=home/(name+'.tsv.gz')
        dst='extension_inputs/'+name+'.tsv.gz'
        extras[dst]=[sha(f),packet['counts']['opening_rows'],packet['lo'],packet['hi'],packet['sha256']]
        prior={76:72,84:76,108:84}[n]
        if i<=prior:
            assert read(R/f'extension{prior}_input.json')[dst]==extras[dst]
        else:upload[dst]=f
    dest=R/f'extension{n}_input.json'
    if not dest.exists():js(dest,extras)
    assert read(dest)==extras
    key=f'extension{n}_source'
    if not (P/'logs'/('gpu04_'+key+'.json')).exists():send('gpu04',key,upload)
    retry('extension',f'extension{n}',n)
if __name__=='__main__':build(int(sys.argv[1]))
