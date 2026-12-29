"""Repair just the two failed tasks after checking their existing outputs."""
from next_archives import *
if __name__=='__main__':
    seq=plan()
    for job in ('p24','p17'):
        idx=int(job[1:])-1
        r=seq[idx-12];host='gpu04' if idx%2==0 else 'gpu05'
        assert job in json.loads((R/'next_archive_progress.json').read_bytes())['failures']
        assert (P/'logs'/(host+'_source_'+job+'.json')).is_file()
        assert (home/(job+'.done')).exists()==(job=='p24')
        if job=='p17':
            remote(host,f'cd {ROOT} && test ! -e shards/p17 && test -f inputs/p17.json')
        process_one(idx,r)
        record=json.loads((home/(job+'.proof')).read_bytes())
        print(now(),'verified',job,record['counts']['ok'],flush=True)
