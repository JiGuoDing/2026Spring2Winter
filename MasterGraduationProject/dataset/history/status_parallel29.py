"""Local-only: read receipts, never read a large data archive or start remote work."""
from status_late29 import R,HOME,obj,get,signed,hashlib,datetime,timezone
from pathlib import Path
from collections import Counter
import gzip,json

def summary():
    assert __debug__
    main=get('history_resolve29_progress')
    ship=get('history_ship29_progress')
    download=get('history_source29_progress')
    ahead=get('history_ahead29_progress')
    reuse=get('history_reuse29_progress')
    print('UTC',datetime.now(timezone.utc).isoformat(),'local receipts and current markers')
    assert main['proofs'].keys()<=ship['signed_proofs'].keys()<=download['receipts'].keys()
    print('source, transport, primary decode, total',download['verified'],ship['signed'],main['processed'],download['volumes'])
    print('last verified source',download['utc'],'last primary status',main['utc'],'active decoders',main['active'],ahead['active'])
    print('errors',download['error'],ship['errors'],main['errors'],ahead['errors'])
    for k in main['proofs'].keys() & ahead['attempts'].keys():
        assert main['proofs'][k]==ahead['attempts'][k]['proof']
    for k in reuse['confirmed']:
        assert main['proofs'][str(k)]==reuse['offered'][str(k)]['proof']
    print('additional pre-reads confirmed by primary',len(reuse['confirmed']),'already included')
    for path in (HOME/'supplement29').glob('*.partial'):
        try:st=path.stat()
        except FileNotFoundError:continue
        print('partial source',path.name,st.st_size,datetime.fromtimestamp(st.st_mtime,timezone.utc).isoformat())
    latest=get('history_checkpoint_late29_progress')
    print('regular signed source checkpoint',latest['through'])
    signed('admit_open29','admit_open29')
    proposal=get('frame_proposal29_progress')
    if proposal['through']<74:
        label='extended_check29'
        signed(label,label)
        trial=get(label);n=74
        data=(HOME/'supplement29/extended_check29.json.gz').read_bytes()
        assert hashlib.sha256(data).hexdigest()==trial['details_sha256']
        rows=json.loads(gzip.decompress(data))['decisions']
    else:
        label=proposal['report'];n=proposal['through']
        signed(label,label)
        trial=get(label,proposal['sha256'])
        data=(HOME/'supplement29'/(label+'.jsonl.gz')).read_bytes()
        assert hashlib.sha256(data).hexdigest()==trial['details_sha256']
        rows=list(map(json.loads,gzip.decompress(data).splitlines()))
    assert len(rows)==len({x['page_id'] for x in rows})==236
    assert Counter(x['proposal'] for x in rows)==trial['counter'] and not trial['draw_allowed']
    print('signed page review',n,label,trial['counter'],'pending',trial['pending'])
    t=trial['trial']
    print('conditional addition',get('admit_open29')['count'],'population',t['conditional_population'],
          'moved',t['seats_reassigned'],'active or prior flags',t['unresolved_or_prior_flags'])
    join='check_union29_060'
    if (R/'check_union29_progress.json').exists():join=get('check_union29_progress')['report']
    signed(join,join)
    print('verified remote union',join,get(join)['result']['collisions'])
    if (R/'opening_review29_storage.json').exists():
        for k in ('inside_review29','inside_extra29','inside_path29','missing_directive29','conflict_body29_parents'):
            signed('opening_review29',k)
        print('prior ordinary flags',get('inside_review29')['decisions'])
    report=get('grow29_storage')
    release=get('grow29/summary',report['summary_sha256'])
    for host in ['gpu04','gpu05']:
        ack=report['hosts'][host]['receipt']
        assert ack['host']==host and ack['hashes']['phase2_20261225/unified_grow29/summary.json']==report['summary_sha256']
        for file,owner in report['files'].items():
            if owner==host:assert ack['hashes']['phase2_20261225/unified_grow29/'+file]==release['files'][file]
    signed('repeat_growth29','stability29_steps_grow29')
    signed('repeat_growth29','repeat_gap29')
    stats=get('stability29_steps_grow29')['results']['literal']['groups']['all/all']
    assert stats['requests']==report['verification']['requests'] and stats['cross_intent']==get('repeat_gap29')['summaries']['all']['requests']
    print('unified workload', {k:stats[k] for k in ['requests','executed_steps','cross_user','cross_intent','cross_intent_non_growth']})
    print('cumulative, no cache measurement, no sample drawn')
if __name__=='__main__':summary()
