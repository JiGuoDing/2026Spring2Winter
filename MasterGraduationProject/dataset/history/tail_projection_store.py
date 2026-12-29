"""Publish and independently read back the 3108 opening delta. CPU only, no promotion."""
import argparse
import json
import subprocess
from base import D,P,R,sha
from land import ROOT,remote,send
from tail_routes import load,write_once

TAG='tail_projection29'
HOSTS=('gpu04','gpu05')
INDEX=P/'tail3108/projection/index.json'
REPORT=R/'tail_projection29_storage.json'
PINS={
    'tail_projection3108':'5aee2ced7675f4e82060d6996c1340d40dcf39bf85838de9e9bd9bbc45cfc486',
    'tail_window3108':'2fa1cd2e524373fd5df9e89fb2e8a91c27df19d5a3545402dbeec62a51ead5a3',
    'tail_review3108':'df027c205953492b35f328539f06834958b0169b7a7cfa722a42530d91dfcb08'}
SCRIPTS=('tail_projection','tail_review','tail_join','tail_stage','tail_status','tail_window_audit',
         'tail_legacy','tail_legacy_node','tail_routes','tail_xml_diagnosis','revision_ledger',
         'test_tail_projection','test_tail_window_audit','test_tail_review','test_tail_stage',
         'test_tail_join','test_tail_routes','tail_projection_store')
REMOTE_PYTHON='/data1/jgd/software/miniconda3/bin/python'


def prepare():
    reports={k:R/(k+'.json') for k in PINS}
    assert all(sha(p)==PINS[k] for k,p in reports.items())
    projection,window,review=[load(p) for p in reports.values()]
    for r in (projection,window):
        assert all(sha(D/name)==digest for name,digest in r['pins'].items())
        assert not r['integrated'] and not r['draw_allowed']
    assert review['finished'] and review['verified']==339 and len(review['split'])==61
    assert all(sha(D/name)==digest for name,digest in review['pins']['code'].items())
    assert set(review['split'])==set(window['pages'])==set(projection['split_pages'])
    for page,details in review['split'].items():
        assert details['sha256']==window['pages'][page]['prior_sha256']==projection['split_pages'][page]['sha256']
    assert sha(D/'node_audit.py')=='e1a2cd57f9e849a9c79d04fbf86458522dbd8036c0256c42443466e746bef866'
    common={p.relative_to(D).as_posix():p for p in reports.values()}
    common.update({s+'.py':D/(s+'.py') for s in SCRIPTS})
    files={h:dict(common) for h in HOSTS}
    directory={}
    for key,entry in projection['files'].items():
        p=D/entry['path']
        assert sha(p)==entry['sha256'] and p.stat().st_size==entry['bytes']
        machines=['gpu04'] if key=='opening' else list(HOSTS)
        for host in machines: files[host][p.name]=p
        directory[key]=dict(entry,path=p.name,hosts=machines)
    index=dict(checkpoint=3108,directory=ROOT+'/'+TAG,files=directory,integrated=False,sample_drawn=False,
               draw_allowed=False,common_sha256={k:sha(p) for k,p in common.items()},
               notes=['All equal-second opening revisions are retained. Representative is for compatibility only.',
                      'Review includes untargeted and absent pages. No decision on eligibility.',
                      'Scripts reference the original repository, private inputs and signed receipts.'])
    write_once(INDEX,(json.dumps(index,sort_keys=True,indent=2)+'\n').encode())
    return {h:{TAG+'/'+k:p for k,p in dict(f,**{'index.json':INDEX}).items()} for h,f in files.items()}


def inspect(host,source):
    cmd=f'cd {ROOT} && nice -n 16 {REMOTE_PYTHON} -B -'
    pre=f"""import sys,socket,os,pwd,shutil,json
from pathlib import Path
sys.path[:0]=['runtime/python313','control']
from node_audit import BASE,ROOT,digest
assert Path.cwd()==ROOT and ROOT.resolve()==ROOT and ROOT==Path({ROOT!r})
assert digest(ROOT/'control/node_audit.py')=={sha(D/'node_audit.py')!r}
assert socket.gethostname().split('.')[0]=={host!r} and pwd.getpwuid(os.getuid()).pw_name=='jgd'
assert ROOT.stat().st_uid==os.getuid() and shutil.disk_usage(ROOT).free>10**12
target=ROOT/{TAG!r}
assert target.resolve()==target and not target.is_symlink()
"""
    return json.loads(remote(host,cmd,input=(pre+source).encode(),stdout=subprocess.PIPE,timeout=120).stdout)


def readback(host,files):
    mark=P/'logs'/(host+'_'+TAG+'.json')
    rec=load(mark)
    assert rec['host']==host and rec['files']==len(files)
    assert rec['hashes']=={'phase2_20261225/'+name:sha(p) for name,p in files.items()}
    assert rec['bytes']==sum(p.stat().st_size for p in files.values())
    result=inspect(host,f"""rec={rec!r}
manifest=BASE/rec['manifest']
assert manifest.parent==ROOT and manifest.resolve()==manifest
assert manifest.read_text().splitlines()==[h+'  '+k for k,h in sorted(rec['hashes'].items())]
assert {{str(p.relative_to(BASE)) for p in target.rglob('*') if p.is_file()}}==set(rec['hashes'])
for name,h in rec['hashes'].items():
    p=BASE/name
    assert p.resolve()==p and target in p.parents and digest(p)==h
info=json.loads((target/'index.json').read_bytes())
counts={{}}
if rec['host']=='gpu04':
    import duckdb
    c=duckdb.connect(config={{'threads':2,'memory_limit':'1800MB','temp_directory':''}})
    for name,item in info['files'].items():
        table=str(target/item['path'])
        schema=[list(r[:2]) for r in c.execute('describe select * from read_parquet(?)',[table]).fetchall()]
        assert schema==item['schema']
        n,p=c.execute('select count(*),count(distinct page_id) from read_parquet(?)',[table]).fetchone()
        assert n==item['rows'] and p==(1299174 if name=='opening' else 199181)
        counts[name]={{'rows':n,'distinct_pages':p,'schema_verified':True}}
    c.close()
print(json.dumps(dict(files=len(rec['hashes']),manifest_sha256=digest(manifest),tables=counts)))
""")
    if host=='gpu05':
        # This host has no DuckDB environment. Compare the entire replica to the gpu04-verified file.
        table=files[TAG+'/review.parquet']
        raw=remote(host,f'nice -n 16 cat {ROOT}/{TAG}/review.parquet',stdout=subprocess.PIPE,timeout=120).stdout
        assert raw==table.read_bytes()
        result['replica_bytes_compared']=len(raw)
    return dict(receipt=rec,local_receipt_sha256=sha(mark),readback=result)


def run(publish):
    if not __debug__:raise RuntimeError('requires assertions')
    packs=prepare()
    needed=[]
    for host,files in packs.items():
        info=inspect(host,"""print(json.dumps(dict(free=shutil.disk_usage(ROOT).free,present=target.exists(),
                    signed=len(list(ROOT.glob('UPLOAD_SHA256_*_tail_projection29.txt'))))))""")
        mark=P/'logs'/(host+'_'+TAG+'.json')
        print(host,info,len(files),sum(p.stat().st_size for p in files.values()),flush=True)
        if mark.exists():
            assert info['present'] and info['signed']==1
        else:
            assert not REPORT.exists() and not info['present'] and not info['signed']
            needed.append(host)
    if needed and not publish:return
    results={}
    for host,files in packs.items():
        if host in needed:send(host,TAG,files)
        results[host]=readback(host,files)
    report=dict(checkpoint=3108,directory=ROOT+'/'+TAG,index_sha256=sha(INDEX),reports=PINS,hosts=results,
                bytes=sum(x['receipt']['bytes'] for x in results.values()),integrated=False,
                sampled=False,draw_allowed=False,replica='review.parquet')
    write_once(REPORT,(json.dumps(report,sort_keys=True,indent=2)+'\n').encode())
    print('Readback verified',report['bytes'],sha(REPORT))


if __name__=='__main__':
    cli=argparse.ArgumentParser()
    cli.add_argument('--publish',action='store_true')
    run(cli.parse_args().publish)
