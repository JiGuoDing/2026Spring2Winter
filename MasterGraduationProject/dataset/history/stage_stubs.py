"""Move each closed input to gpu05 and maintain a separate, explicitly partial validation on gpu04."""
from resume_rosters import transfer,read
from stub_fetch import *
def raw():
    done={}
    for i,name in enumerate(read(index)['files'],1):
        for _ in range(2880):
            state=read(R/'jan_stubs_ready.json')
            if name in state['hashes']:break
            time.sleep(30)
        else:raise TimeoutError(name)
        p=folder/name
        assert sha(index)==state['pins'] and sha(p)==state['hashes'][name]
        ack=transfer('gpu05',f'jan_stubs_raw{i:02}',{'stub_raw/'+name:p})
        done[name]=dict(**ack,sha256=state['hashes'][name])
        js(R/'jan_stubs_storage.json',dict(utc=now(),verified=len(done),pins=state['pins'],files=done))
def projection(preview):
    dest=R/('jan_stubs_preview16.json' if preview else 'jan_stubs_projection.json')
    if preview and not dest.exists():
        info=read(R/'jan_stubs_progress.json')
        assert info['parsed']>=16
        info['parts']={k:info['parts'][k] for k in sorted(info['parts'])[:16]}
        info.update(utc=now(),parsed=16,selected=sum(x['counts']['selected'] for x in info['parts'].values()))
        js(dest,info)
    info=read(dest)
    assert info['parsed']==len(info['parts'])==(16 if preview else 27)
    assert info['pins']==sha(index) and info['targets']==sha(folder/'ids.txt')
    files={'ids.txt':folder/'ids.txt','info.json':dest,'files.json':index}
    for k,v in info['parts'].items():
        assert sha(folder/k)==v['sha256']
        files[k]=folder/k
    prefix='stub16/' if preview else 'stub23/'
    transfer('gpu04',dest.stem,{prefix+k:v for k,v in files.items()})
if __name__=='__main__':
    if '--raw' in sys.argv:raw()
    else:projection('--preview' in sys.argv)
