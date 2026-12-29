"""Publish closed historical partitions outside the existing short-window glob, with resumable transfer."""
from resume_rosters import transfer,read
from land import *
def months():
    for i in range(288,-1,-1):yield f'{2001+i//12:04}-{1+i%12:02}'
def main():
    sequence=list(months())
    info=read(R/'latest_progress.json')
    assert len(sequence)==info['months']==info['expected']==289
    assert [x['month'] for x in info['observations']]==sequence
    prior=0
    for rec in info['observations']:
        assert rec==read(P/'latest'/(rec['month']+'.json'))
        assert rec['newer_ids']==prior
        prior+=rec['added_ids']
        assert rec['total_ids']==prior
    assert prior==info['ids']
    preexisting={m:read(P/'earlier'/(m+'.json'))['parquet_sha256'] if m=='2024-11'
        else sha(P/'events'/(m+'.parquet')) for m in sequence[:3]}
    remote('gpu04','cd '+ROOT+' && sha256sum --quiet -c -',input=''.join(f'{v}  partitions/events/{m}.parquet\n' for m,v in preexisting.items()).encode())
    for section,seq,folder,width in [('latest',sequence,'latest',24),('events',sequence[3:],'earlier',4)]:
        groups=[]
        completed=0
        for start in range(0,len(seq),width):
            group=seq[start:start+width]
            label=f'history289_{section}_{start//width+1:03}'
            marker=P/'logs'/('gpu04_'+label+'.json')
            files={}
            checks={}
            for m in group:
                src=P/folder/(m+'.parquet')
                meta=src.with_suffix('.json')
                obj=read(meta)
                key=f'history289/{section}/{m}'
                checks[key+'.parquet']=obj['sha256' if section=='latest' else 'parquet_sha256']
                checks[key+'.json']=sha(meta)
                if not marker.exists():assert sha(src)==checks[key+'.parquet']
                files[key+'.parquet']=src
                files[key+'.json']=meta
            receipt=transfer('gpu04',label,files)
            assert read(marker)['hashes']=={'phase2_20261225/'+k:v for k,v in checks.items()}
            groups.append(receipt)
            completed+=len(group)
            report=dict(complete=completed==len(seq),months=completed,expected=len(seq),through=group[-1],
                groups=groups,already_on_host=preexisting,bytes=sum(g['bytes'] for g in groups),latest_sha256=sha(R/'latest_progress.json'))
            js(R/f'history289_{section}_progress.json',report)
            print(now(),section,completed,flush=True)
        pin=R/f'history289_{section}.json'
        if not pin.exists():js(pin,report)
        assert read(pin)==report
if __name__=='__main__':main()
