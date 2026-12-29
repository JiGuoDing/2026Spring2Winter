"""Close the first eight newly verified archives while the remainder of the fixed grid continues."""
from store_coverage import *
from body_replay_check import run
def main(n=68):
    assert n in (68,72)
    for i in range(61,n+1):wait_file(P/'expansion'/f'p{i:02}.proof')
    name=f'xml{n}_months18'
    if not (R/(name+'.json')).exists():checkpoint(n,18)
    path=S/(name+'.parquet')
    meta=read(R/(name+'.json'))
    assert meta['routed']==n+2 and sha(path)==meta['opening_sha256']
    files={'routing/'+k:R/k for k in ('catalog_'+name+'.json',name+'.json')}
    acks=[group(h,name+'_catalog',files) for h in ('gpu04','gpu05')]
    acks.append(group('gpu04',name+'_evidence',{'population/'+path.name:path}))
    if not (R/(name+'_storage.json')).exists():js(R/(name+'_storage.json'),acks)
    if not (R/f'bodyMatch{n}.json').exists():run(n)
if __name__=='__main__':main(int(sys.argv[1]) if len(sys.argv)>1 else 68)
