"""Offer already completed and independently validated read-ahead results to a later primary job.
Never write over an active or finished result. The primary verifier alone publishes its own checks.
"""
from base import now,sha,R,D,js
from history_ahead29 import h,DEST,SCRATCH,name,read,PINS,MARKER
from history_ship29 import guard,PLAN,PIN,STATUS as TRANSFER
import os,time,sys
STATE=R/'history_reuse29_progress.json'
def ahead(main,task):
    host=task['host'];n=task['seq']
    return not main['errors'] and str(n) not in main['proofs'] and 0<main['active'].get(host,0)<n
def comparable(main,helper):
    common=set(main['proofs']).intersection(helper['attempts'])
    for key in common:assert main['proofs'][key]==helper['attempts'][key]['proof']
    return [int(k) for k in common if helper['attempts'][k]['state']=='kept_separate']
def run():
    assert __debug__ and os.name=='nt' and sha(PLAN)==PIN
    for k,v in PINS.items():assert sha(D/k)==v
    tasks=read(PLAN)['jobs'];targets=h.refs()
    code=h.CODE.read_text(encoding='utf8')
    h.FOUND=SCRATCH/'observations';h.CHECKS=SCRATCH/'validation'
    assert h.FOUND!=DEST
    start=time.monotonic()
    sent=read(STATE)['offered'] if STATE.exists() else {}
    prev=None
    while True:
        master=read(h.PROGRESS);pre=read(MARKER)
        agreement=comparable(master,pre)
        if len(agreement)<10:raise RuntimeError('insufficient prior duplicate checks')
        for key,item in pre['attempts'].items():
            n=int(key);task=tasks[n-1];src=h.FOUND/name(n);dst=DEST/name(n)
            assert task['seq']==n and task['host']==item['host']
            if item['state']!='kept_separate' or key in sent or dst.exists() or not ahead(master,task):continue
            assert key in read(TRANSFER)['signed_proofs']
            doc,proof=h.inspect(task,targets,False,code)
            assert proof==item['proof'] and doc['observation']==item['observation']==sha(src)
            if not ahead(read(h.PROGRESS),task):continue
            try:os.link(src,dst)
            except FileExistsError:continue
            assert sha(dst)==doc['observation'] and os.path.samefile(src,dst)
            sent[key]=dict(proof=proof,utc=now())
            print(now(),task['host'],key,proof,flush=True)
        matches=sorted(int(k) for k in sent if k in master['proofs'])
        for i in matches:assert sent[str(i)]['proof']==master['proofs'][str(i)]
        done=master['closed'] or bool(master['errors']) or time.monotonic()-start>21600
        status=(len(sent),len(matches),len(agreement),done)
        if status!=prev:
            js(STATE,dict(utc=now(),offered=sent,confirmed=matches,
                separate_matching=len(agreement),closed=done,authoritative=False,draw_allowed=False))
            prev=status
        if done:break
        time.sleep(3)
if __name__=='__main__':
    if sys.argv[1:]!=['--follow']:raise ValueError('use --follow')
    with guard('reuse'):run()
