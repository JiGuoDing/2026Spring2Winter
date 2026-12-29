"""Verify and publish ordered metadata partitions only after local validation."""
from resume_rosters import transfer,read
from snapshot_index import dest
from base import *
import time
def main():
    stored={}
    for i in range(1,28):
        label=f'jan_stubs_main{i:02}'
        stamp=dest/f'part{i:02}.json'
        for _ in range(720):
            if stamp.is_file():break
            time.sleep(10)
        else:raise TimeoutError(i)
        info=read(stamp)
        data=stamp.with_suffix('.parquet')
        assert info['part']==i and sha(data)==info['sha256']
        ack=transfer('gpu04',label,{'stubmain/'+p.name:p for p in (data,stamp)})
        stored[str(i)]=dict(**ack,source=info['source'],sha256=info['sha256'],meta=sha(stamp),main=info['main'])
        js(R/'snapshot_storage.json',dict(utc=now(),verified=i,main=sum(v['main'] for v in stored.values()),files=stored))
if __name__=='__main__':main()
