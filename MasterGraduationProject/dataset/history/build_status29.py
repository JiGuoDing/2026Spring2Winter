"""Local progress with no network or writes. Do not mix signed checkpoints and ongoing reads."""
from pathlib import Path
from datetime import datetime,timezone
import json,hashlib,sys

R=Path(__file__).resolve().parent/'results'
HOSTS={'gpu04','gpu05'}

def data(root,name):
    return json.loads((root/(name+'.json')).read_bytes())

def hash_file(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def require(ok,what):
    if not ok:raise ValueError(what)

def archived(root):
    # No provisional total, even when the local row-level check is complete.
    label='opening_feb29' if (root/'opening_feb29_storage.json').exists() else 'opening_checked29'
    ack=data(root,label+'_storage')
    doc=data(root,label)
    digest=hash_file(root/(label+'.json'))
    require(digest==ack['frame'] and set(ack['receipts'])==HOSTS,'checkpoint or hosts')
    for host,details in ack['receipts'].items():
        rec=details['receipt']
        require(rec['host']==host and rec['hashes']['phase2_20261225/'+label+'/'+label+'.json']==digest,'receipt')
    total=doc['fixed_denominator']
    checked=doc['checked_same_frame']
    flags=doc['flags']
    require(ack['recomputed']==dict(rows=total,joined=doc['overlay_size'],missing_keys=0,checked=checked,
        strata=len(doc['cells']),overlaps_with_external_queue=0,draw_allowed=False),'remote join')
    require(total==6945523 and len(doc['cells'])==75 and doc['separate_review_population']==3869,'scope')
    require(total-checked==flags['body_open'] and flags['union']==flags['body_open']+flags['event_flag']-flags['overlap'],'flags')
    require(not any((doc['draw_allowed'],doc['membership_changed'],doc['full_history'],ack['integrated'],ack['draw_allowed'])),'scope changed')
    return dict(name=label,checked=checked,candidates=total,percent=round(100*checked/total,5),
                flags=flags,separate=doc['separate_review_population'])

def state(src,now):
    elapsed=(now-datetime.fromisoformat(src['utc'])).total_seconds()
    return dict(last_update_utc=src['utc'],seconds_since_update=int(elapsed),closed=src['closed'],error=src.get('error'))

def report(root=R):
    current=archived(root)
    now=datetime.now(timezone.utc)
    a=data(root,'feb_read29_progress')
    b=data(root,'feb_store29_progress')
    c=data(root,'queue_jan_read29_progress')
    require(a['accounted']==sum(a['findings'].values())<=a['expected']==2515,'February coverage')
    require(0<=a['stats']['requests']<=a['requests'] and b['signed_volumes']<=b['expected_volumes']==68,'February batches')
    if b['closed']:
        require(b['archive']==hash_file(root/'feb_store29.json') and b['signed_volumes']==68,'February signing')
    require(c['queue_only'] and c['done']<=c['expected'] and c['targets']+c['held']==1329,'outside scope')
    queue=dict(**state(c,now),targets=c['targets'],requests_done=c['done'],requests_total=c['expected'])
    if c['closed']:
        external=data(root,'queue_jan_storage29')
        done=data(root,'queue_jan_read29')
        require(external['outside_current_candidates'] and not external['integrated'] and not external['draw_allowed']
                and set(external['hosts'])==HOSTS,'review receipts')
        for host,row in external['hosts'].items():
            rec=row['receipt']
            require(rec['host']==host and rec['hashes']['phase2_20261225/queue_jan_review29/queue_jan_read29.json']
                    ==hash_file(root/'queue_jan_read29.json'),'queue report')
        require(sum(done['classifications'].values())==c['targets'],'queue accounting')
        queue['findings']=done['classifications']
    cat=data(root,'continuation_catalog')
    delivery=data(root,'continuation_distribution')
    require({r['host'] for r in delivery['receipts']}==HOSTS,'catalog hosts')
    for files in delivery['index']['files'].values():
        require(files['results/continuation_catalog.json'][1]==hash_file(root/'continuation_catalog.json'),'catalog hash')
    return dict(as_of=now.isoformat(),signed_checkpoint=current,
            feb_read=dict(**state(a,now),requests_done=a['stats']['requests'],requests_total=a['requests'],
                          accounted=a['accounted'],targets=a['expected'],findings=a['findings']),
            feb_store=dict(**state(b,now),volumes=b['signed_volumes'],expected=b['expected_volumes']),
            outside_candidates=queue,catalog=dict(version=delivery['index']['version'],available_sql=cat['business_sql'],
                original_requests=cat['count'],original_sql=cat['original_business_sql'],new_requests=cat['new_requests']),
            draw_allowed=False,full_history=False)

if __name__=='__main__':
    json.dump(report(),sys.stdout,indent=2,ensure_ascii=False)
    print()
