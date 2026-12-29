"""Freeze the physical reads of the complete January target list. No eligibility decisions."""
from jan_ranges import *
from collections import Counter

def spans(blocks,penalty=2*MB,cap=32*MB):
    """Minimize sum(bytes + per-request overhead) for ordered non-overlapping ranges."""
    dp=[0];links=[0]
    for j,(right,end,_) in enumerate(blocks):
        if end is None:
            assert j==len(blocks)-1
            links.append(j);dp.append(dp[j]+penalty)
            continue
        assert right<=end and end-right<cap
        best=None
        for i in range(j,-1,-1):
            cost=end-blocks[i][0]+1
            if cost>cap:break
            entry=(dp[i]+cost+penalty,i)
            if best is None or entry<best:best=entry
            if i and blocks[i][0]-blocks[i-1][1]-1>penalty:break
        dp.append(best[0]);links.append(best[1])
    out=[];j=len(blocks)
    while j:
        i=links[j];part=blocks[i:j]
        out.append(dict(start=part[0][0],end=part[-1][1],blocks=part))
        j=i
    return out[::-1]

def pinned():
    p=read(PILOT);assert p['equal_blocks']==24 and p['pins']==PINS
    old=read(R/'tail_snapshot_first3108.json')
    cached={(1,v['start']):(HOME/'snapshot_first'/k,v['sha256']) for k,v in old['blocks'].items()}
    for w in p['windows']:
        for k,h in w['blocks'].items():
            n=w['source']
            cached[n,int(k)]=(WORK/'trial'/f'{n:02}_{k}.block',h)
    assert len(cached)==31
    for path,h in cached.values():assert sha(path)==h
    return cached

def build():
    seq=inventory();cached=pinned()
    batches=[];wanted=set();by_host=Counter();bytes_by_host=Counter()
    plans={};count=0;open_ends=0;target_bytes=0;net_bytes=0
    for n,s in seq.items():
        host='gpu04' if n%3==0 else 'gpu05'
        groups=[]
        local=[];fresh=[]
        for b in s['blocks']:
            if (n,b[0]) in cached:
                path,h=cached[n,b[0]]
                local.append(dict(start=b[0],end=b[1],blocks=[b],cached=path.relative_to(D).as_posix(),sha256=h))
            else:fresh.append(b)
        if local:groups.append(local)
        rows=[];need=total=0
        for span in spans(fresh):
            a,v=span['start'],span['end']
            sz=sum((b-a+1) if b is not None else MB for a,b,_ in span['blocks'])
            n_bytes=v-a+1 if v is not None else 0
            if rows and (need+sz>8*MB or total+n_bytes>128*MB or len(rows)>=18):
                groups.append(rows)
                rows=[];need=total=0
            rows.append(span);need+=sz;total+=n_bytes
            count+=1;net_bytes+=n_bytes;open_ends+=int(v is None)
        if rows:groups.append(rows)
        for chunk in groups:
            key=f'j29_{len(batches)+1:04}'
            size=0;pages=0
            for span in chunk:
                for a,b,ids in span['blocks']:
                    assert not wanted.intersection(ids)
                    wanted.update(ids);pages+=len(ids)
                    size+=b-a+1 if b is not None else 0
            item=dict(key=key,host=host,source=n,xml=s['xml'],pages=pages,spans=chunk)
            batches.append(item);by_host[host]+=1;bytes_by_host[host]+=size;target_bytes+=size
    assert len(wanted)==30997 and target_bytes==2684984831 and open_ends==4
    assert sum(len(s['blocks']) for x in batches for s in x['spans'])==26196
    return dict(version=1,pins=PINS,pilot_sha256=sha(PILOT),request_penalty_bytes=2*MB,range_cap=32*MB,
        scripts={f:sha(D/f) for f in ['jan_ranges.py','jan_plan29.py']},stats=dict(
         targets=len(wanted),compressed_blocks=26196,reuse_blocks=len(cached),requests=count,
         transfer_bytes_except_last_four=net_bytes,open_ends=open_ends,selected_bytes_except_last_four=target_bytes,
         batches=by_host,selected_bytes_by_host=bytes_by_host),batch=batches,draw_allowed=False,integrated=False)

def load():
    data=read(PLAN)
    assert data['scripts']=={f:sha(D/f) for f in ['jan_ranges.py','jan_plan29.py']}
    assert data['pins']==PINS and sha(PILOT)==data['pilot_sha256']
    for f,h in PINS.items():assert sha(R/f)==h
    assert __debug__
    return data

if __name__=='__main__':
    data=build()
    save(PLAN,encoded(data))
    print(data['stats'],sha(PLAN))
