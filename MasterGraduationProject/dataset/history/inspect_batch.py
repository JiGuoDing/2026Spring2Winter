from land import *
import base64,time
from collections import Counter
home=P/'expansion'
def read_once():
    all_data=[]
    for node in ['gpu04','gpu05']:
        jobs=['p%02d'%i for i in range(1,13) if ('gpu04' if i%2 else 'gpu05')==node]
        missing=[j for j in jobs if not (home/(j+'.proof')).exists()]
        if missing:
            cmd=f'cd {ROOT}/control && nice -n 12 python3 -B - '+ ' '.join(missing)
            for r in json.loads(remote(node,cmd,input=(D/'inspect_node.py').read_bytes(),stdout=subprocess.PIPE,timeout=160).stdout):
                if not r:continue
                job=r['job']
                assert job in jobs and r['host']==node
                spec=json.loads((home/(job+'.json')).read_bytes())
                assert all(r[k]==v for k,v in spec.items())
                dest=home/(job+'.tsv.gz')
                data=base64.b64decode(r.pop('opening'),validate=True)
                if not dest.exists():
                    with dest.open('xb') as w:w.write(data)
                assert sha(dest)==hashlib.sha256(data).hexdigest()
                js(home/(job+'.proof'),r)
        for j in jobs:
            f=home/(j+'.proof')
            if f.exists():all_data.append(json.loads(f.read_bytes()))
    if all_data:
        tot=Counter()
        for x in all_data:tot.update(x['counts'])
        report=dict(checked_utc=now(),total_packs=12,verified_packs=len(all_data),counts=tot,
          source_bytes=sum(x['bytes'] for x in all_data),shard_bytes=sum(x['shard_bytes'] for x in all_data),shards=all_data)
        js(R/'node_shards.json',report)
        print(now(),len(all_data),tot,flush=True)
    return len(all_data)
if __name__=='__main__':
    for i in range(16 if '--follow' in sys.argv else 1):
        try:
            if read_once()==12:break
        except (subprocess.CalledProcessError,subprocess.TimeoutExpired) as e:
            print('waiting for connection',type(e).__name__,flush=True)
        if '--follow' in sys.argv:time.sleep(60)
