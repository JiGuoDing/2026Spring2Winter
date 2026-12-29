"""Audit both directions. All comparisons with the February export are diagnostics, never admissions."""
from roster_source import *
import numpy as np
from population import S
def read(p):return json.loads(p.read_bytes())
def compare(n):
    base=read(R/f'prefix_{n:03}.json')
    categories=['absent','other_namespace','deleted','review','name_collision','unknown_identity','candidate_other_rev','candidate_same_rev']
    roster_types=['other_namespace','redirect','other_main','text']
    c=db(threads=1,limit='155MB')
    frame=S/f'prefix_{n:03}.parquet'
    # Positive values encode the observed latest candidate revision, other values are negative status codes.
    lut=np.zeros(90000000,dtype=np.int32)
    cursor=c.execute("""select page_id,case flag when 'outside_main' then -1 when 'deleted' then -2
       when 'review' then -3 when 'name_collision' then -4 when 'unknown_identity' then -5
       when 'candidate' then rev end as evidence from read_parquet(?)""",[frame.as_posix()])
    rows=0
    while batch:=cursor.fetchmany(70000):
        a=np.asarray(batch,dtype=np.int64)
        assert a[:,1].max()<2**31 and not (a[:,1]==0).any()
        lut[a[:,0]]=a[:,1];rows+=len(batch)
    assert rows==base['positive_ids']==np.count_nonzero(lut)
    assert (lut>0).sum()==base['groups']['candidate']
    print(now(),'frame ready',rows,flush=True)
    tab=np.zeros((4,8),dtype=np.int64)
    processed={};noted=[];start=time.time()
    while True:
        final=(R/'roster_verified.json').exists()
        if final:
            result=read(R/'roster_verified.json')
            directory=read(folder/'verified_directory.json')['directory']
            expected=len(result['parts'])
        else:
            info=read(folder/'progress.json')
            directory=info['directory'];expected=info['files']
        if processed and directory!=last:raise ValueError('staging output changed; restart reader')
        last=directory
        dest=folder/directory
        for i in range(len(processed),expected):
            f=dest/f'pages_{i:03}.parquet'
            pos=c.sql(f"""select page_id,rev,
               (case when ns<>0 then 0 when is_redirect then 1
                   when is_wikitext and nbytes>0 and rev>0 then 3 else 2 end)::tinyint as kind
               from read_parquet('{f.as_posix()}')""").fetchnumpy()
            ids=pos['page_id'];rev=pos['rev'];k=pos['kind']
            assert ids.min()>0 and ids.max()<len(lut)
            prior=lut[ids]
            cat=np.where(prior>0,6+(rev==prior),-prior)
            assert not (cat>7).any()
            tab+=np.bincount(8*k+cat,minlength=32).reshape(4,8)
            for j in np.flatnonzero((ids==70069766)|(ids==83752835)):
                noted.append(dict(page_id=int(ids[j]),rev=int(rev[j]),kind=roster_types[k[j]],evidence=categories[cat[j]]))
            processed[f.name]=sha(f)
            del ids,rev,prior,k,cat,pos
            start=time.time()
            print(now(),i+1,int(tab.sum()),flush=True)
        diag=dict(utc=now(),history_start=base['start'],parts=len(processed),roster_rows=int(tab.sum()),
              cross={v:dict(zip(categories,map(int,tab[ix]))) for ix,v in enumerate(roster_types)},
              exception_refs=noted,certified_time=False,sample_drawn=False,verified_source=final)
        if final:
            assert processed==result['parts'] and int(tab.sum())==result['rows']
            assert int(tab[1].sum())==result['redirects'] and int(tab[3].sum())==result['nonempty_wikitext_nonredirect']
            diag['candidate_absent_from_export']=int((lut>0).sum()-tab[:,6:].sum())
            assert diag['candidate_absent_from_export']>=0
            diag['event_ids_absent_from_export']=rows-int(tab[:,1:].sum())
            assert diag['event_ids_absent_from_export']>=0
            diag['frame_sha256']=base['frame_sha256']
            js(R/f'roster_compare_{n:03}.json',diag)
            print(diag);break
        js(folder/f'provisional_{n:03}.json',diag)
        if time.time()-start>3600:raise TimeoutError('no new roster partitions')
        time.sleep(20)
    c.close()
if __name__=='__main__':compare(int(sys.argv[1]))
