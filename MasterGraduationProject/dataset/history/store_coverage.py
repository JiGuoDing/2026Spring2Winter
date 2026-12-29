"""Publish immutable construction checkpoints. Never merge unfinished or stale roster partitions."""
from land import *
from population import S
from body_checkpoint import checkpoint
import time
def read(p):return json.loads(p.read_bytes())
def wait_file(p,timeout=14400):
    end=time.time()+timeout
    while not p.is_file():
        if time.time()>end:raise TimeoutError(p.name)
        time.sleep(60)
    return read(p)
def group(host,name,files):
    rec=P/'logs'/(host+'_'+name+'.json')
    if not rec.exists():send(host,name,files)
    ack=read(rec)
    assert set(ack['hashes'])=={'phase2_20261225/'+s for s in files}
    assert ack['bytes']==sum(p.stat().st_size for p in files.values())
    return dict(host=host,manifest=ack['manifest'],files=ack['files'],bytes=ack['bytes'])
def pack(end):
    tag=f'xml{end}_months15'
    if end==36:
        for j in range(1,37):wait_file(P/'expansion'/f'p{j:02}.proof')
        if not (R/(tag+'.json')).exists():checkpoint(36,15)
    info=read(R/(tag+'.json'))
    assert info['routed']==end+2 and info['opening_ids']==sum(info['opening_groups'].values())
    files={'routing/'+k:R/k for k in ['catalog_'+tag+'.json',tag+'.json']}
    acks=[group(host,tag+'_catalog',files) for host in ['gpu04','gpu05']]
    out={'population/'+tag+'.parquet':S/(tag+'.parquet')}
    if end==30:
        for f in ['prefix_015.json','prefix_015_months.csv','gap_015.json','bridge_events.json','december_exception.json']:
            out['population/'+f]=R/f
        for f in ['extend_frame','gap_reconcile','trace_exception','body_checkpoint','bridge_events','roster_source','roster_parse','roster_compare','jan_bridge']:
            out['method/'+f+'.py']=D/(f+'.py')
        out['population/gap_015.parquet']=S/'gap_015.parquet'
    acks.append(group('gpu04',tag+'_evidence',out))
    js(R/(tag+'_storage.json'),acks)
    if end==30:
        for f in ['prefix_015','jan22_31']:
            ack=group('gpu04','coverage_'+f,{'population/'+f+'.parquet':S/(f+'.parquet')})
            h=read(P/'logs'/('gpu04_coverage_'+f+'.json'))['hashes']
            assert list(h.values())==[read(R/('prefix_015.json' if f=='prefix_015' else 'bridge_events.json'))['frame_sha256' if f=='prefix_015' else 'sha256']]
            acks.append(ack)
            js(R/(tag+'_storage.json'),acks)
def rosters(transfer=group,december=False):
    sequence=[('dec01','roster_dec01','20241201')] if december else [('feb01','roster','20250201'),('jan23','roster_jan23','20250123')]
    for key,sub,day in sequence:
        r=R if key=='feb01' else R/key
        p=P/sub
        verified=wait_file(r/'roster_verified.json')
        root=p/read(p/'verified_directory.json')['directory']
        acks=[]
        raw='enwiki-'+day+'-page.sql.gz'
        ref=read(r/'roster_source.json')
        assert ref['sha1']==verified['source']
        prefix='rosters/'+key+'/'
        # Send each closed group once. Receipt records the local and remote byte digests.
        batches=[{raw:p/raw,'sha1sums.txt':p/'sha1sums.txt','roster_verified.json':r/'roster_verified.json','roster_source.json':r/'roster_source.json'}]
        names=sorted(verified['parts'])
        for i in range(0,len(names),10):
            batches.append({name:root/name for name in names[i:i+10]})
        for i,b in enumerate(batches):
            label=key+f'_table_{i:02}'
            acks.append(transfer('gpu04',label,{prefix+k:v for k,v in b.items()}))
            got=read(P/'logs'/('gpu04_'+label+'.json'))['hashes']
            for name in b:
                if name in verified['parts'] or name==raw:
                    assert got['phase2_20261225/'+prefix+name]==(ref['sha256'] if name==raw else verified['parts'][name])
            js(r/'roster_storage.json',dict(groups=len(batches),verified=len(acks),receipts=acks))
if __name__=='__main__':
    if sys.argv[1]=='rosters':rosters()
    elif sys.argv[1] in ('30','36'):pack(int(sys.argv[1]))
