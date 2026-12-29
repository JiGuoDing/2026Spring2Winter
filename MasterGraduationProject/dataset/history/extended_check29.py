"""Independently check the 74-volume prefix. Keep the main checkpoint schedule intact."""
from base import sha,D,P,R
from jan_ranges import encoded,read,digest,save
from history_speed29 import START,END,LOG,measure
from history_resolve29 import PLAN,PIN,PROGRESS,FOUND,DIR,CHECKS,CODE,inspect,ROLE
import history_checkpoint_late29 as primary
import frame_proposal29 as proposal
from archive_frame29 import bundle
from datetime import timedelta,datetime
from collections import Counter
import gzip,sys

def windows(rows):
    assert len(rows)==len({x['volume'] for x in rows})==74
    old=read(R/'history_speed29.json')
    delta=timedelta(minutes=15)
    assert old['windows']['15']['before']==measure(rows,START-delta,START)
    assert old['windows']['15']['after']==measure(rows,START,START+delta)
    assert old['after_six_minutes']==measure(rows,END-delta,END)
    later=measure(rows,END,END+delta)
    return dict(before=old['windows']['15']['before'],after=old['windows']['15']['after'],running=later,
       running_ratios={k:round(later['amounts'][k]/v,4) for k,v in old['windows']['15']['before']['amounts'].items()})
def run(write):
    assert __debug__ and sha(PLAN)==PIN
    base=proposal.origin()
    roster=base['baseline']
    body=proposal.HOME/'opening_roles29.jsonl.gz'
    pending={x['page_id']:x for x in proposal.lines(body,roster['details_sha256']) if x['role']=='unresolved'}
    meta=read(PROGRESS)
    helpers=read(R/'history_ahead29_progress.json')['attempts']
    reuse=read(R/'history_reuse29_progress.json')['offered']
    jobs=read(PLAN)['jobs'][:74]
    proofs={};seen={};rows=[];files={};log={}
    for line in LOG.read_text('utf8').splitlines():
        time,host,k,_,_,_=line.split(maxsplit=5)
        if int(k)>74:
            assert datetime.fromisoformat(time)>=END+timedelta(minutes=15)
            continue
        assert k not in log
        log[k]=(time,host)
    for task in jobs:
        n=task['seq'];k=str(n);host=task['host']
        time,machine=log[k]
        assert machine==host
        doc,pin=inspect(task,base['targets'],False,CODE.read_text('utf8'))
        assert pin==meta['proofs'][k]
        proofs[k]=pin
        if k in helpers:assert helpers[k]['proof']==pin
        if k in reuse:assert pin==reuse[k]['proof']
        for x in doc['rows']:
            assert x['page_id'] not in seen
            seen[x['page_id']]=x
        rows.append(dict(time=time,host=host,volume=n,compressed=task['bytes'],proof=pin,
            method=helpers.get(k,{}).get('state','main'),targets=len(task['pages']),**doc['counts']))
        if n>60:
            for folder,p in [('validation',CHECKS/('%03d.json'%n)),('observations',FOUND/('%03d.json.gz'%n)),
                             ('sources',DIR/('%03d.json'%n)),('transport',P/'logs'/(host+'_revision_feb29_%03d.json'%n))]:
                files[folder+'/'+p.name]=p
    earlier=R/'opening_late29_060.json'
    assert sha(earlier)=='6427ad097634deebe4fec5f5c7c3fa5909a0cf2fca869fc4d833e31a40e00721'
    assert all(proofs[k]==v for k,v in read(earlier)['proofs'].items())
    old=proposal.verify_storage('opening_late29_060',[earlier,DIR/'opening_late29_060.jsonl.gz'])
    ledger=primary.reconcile(pending,base['targets'],seen)
    snapshot=dict(through=74,proofs=proofs,**primary.projection(ledger,roster))
    decisions,moved=proposal.reconcile(base,ledger,snapshot)
    counter=Counter(x['proposal'] for x in decisions)
    assert len(ledger)==431 and sum(counter.values())==236
    trial=proposal.trial(decisions,list(base['admit_open29'].values()),snapshot,roster)
    path=DIR/'extended_check29.json.gz';out=R/'extended_check29.json'
    raw=gzip.compress(encoded(dict(ledger=ledger,decisions=decisions,speed_rows=rows)),mtime=0)
    scripts={f.name:sha(f) for f in [D/'extended_check29.py',D/'history_checkpoint_late29.py',D/'frame_proposal29.py',D/'history_speed29.py']}
    data=dict(scripts=scripts,through=74,base_storage=old,proposal_inputs=base['static_storage'],details_sha256=digest(raw),
              proofs=proofs,confirmed_reuse=sorted(int(k) for k in reuse.keys()&proofs.keys()),
              strict=snapshot['roles'],findings=snapshot['findings'],recovered_label=moved,counter=counter,
              pending=sum(v for k,v in counter.items() if k not in ('ordinary_version','redirect_version')),
              speed=windows(rows),trial=trial,integrated=False,membership_changed=False,draw_allowed=False,sample_drawn=False)
    if write:save(path,raw);save(out,encoded(data))
    assert path.read_bytes()==raw and out.read_bytes()==encoded(data)
    for p in [path,out,D/'extended_check29.py',D/'frame_proposal29.py']:files[p.name]=p
    print(counter,data['pending'],data['strict'],data['confirmed_reuse'],data['speed']['running_ratios'],flush=True)
    print(bundle('extended_check29',files,write,R/'extended_check29_storage.json'))
if __name__=='__main__':run(sys.argv[1:]==['--publish'])
