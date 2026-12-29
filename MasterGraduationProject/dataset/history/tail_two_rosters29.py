"""Diagnostic overlay only. python -B tail_two_rosters29.py [--check] from dataset/history.

Inspect all original two_rosters candidates, including those in the January
queue. No downloads, raw text, sample changes or candidate reclassification.
"""
import argparse
import csv
import gzip
import json
from collections import Counter
from pathlib import Path
from tail_january import D, P, R, WORK, duckdb, pin, read, require

OUT = R / 'tail_two_rosters29.json'


def keyed(rows, ids, key='page_id'):
    result = {}
    for r in rows:
        k = int(r[key])
        if k in ids:
            require(k not in result, f'ambiguous {key} {k}')
            result[k] = r
    require(result.keys() == set(ids), f'missing {key} {set(ids)-result.keys()}')
    return result


def select(con, sql, args):
    cur = con.execute(sql, args)
    cols = [c[0] for c in cur.description]
    return [dict(zip(cols, x, strict=True)) for x in cur.fetchall()]


def inputs_and_candidates(pins):
    frame = read(R/'tail_frame29.json', pins, '2c175f7a8dc528ec820230abf9f31c8acf83407bf3ea6edd71287431ff394b36')
    pin(D/'candidate_merge29.py', pins, frame['script'])
    source = read(R/'candidate_inputs29.json', pins, frame['inputs']['candidate_inputs29'])
    pin(D/'tail_candidate_inputs29.py', pins, source['script'])
    with gzip.open(pin(WORK/'candidate_inputs29.json.gz', pins, source['data_sha256'])) as f:
        raw = json.load(f)
    require(len(raw['rows']) == 195312 and raw['pins'] == source['pins'], 'initial frame')
    candidates = {}
    for values in raw['rows']:
        row = dict(zip(raw['columns'], values, strict=True))
        if row['route'] == 'two_rosters':
            pid = row['page_id']
            require(pid not in candidates and row['cohort'] == 'reviewed', 'cohort')
            candidates[pid] = row
    ids = sorted(candidates)
    with gzip.open(pin(WORK/'tail_frame29.jsonl.gz', pins, frame['overlay_sha256'])) as f:
        overlay = keyed(map(json.loads, f), ids)
    index = read(R/'tail_index3108.json', pins, 'c2102a68f92a8510d5a76f498316f104d50e558f1b6a7263fb6f2d9617271f7c')
    with gzip.open(pin(WORK/'january_targets.csv.gz', pins, index['targets_sha256']), 'rt', encoding='utf8') as f:
        queue = [r for r in csv.DictReader(f) if r['route']=='two_rosters']
    waiting = {pid for pid in ids if overlay[pid]['assessment']=='pending_january'}
    require(len(ids)==33 and len(queue)==len(waiting)==30 and index['target_count']==30997, 'route counts')
    targets = keyed(queue, waiting)
    with gzip.open(pin(WORK/'january_offsets.csv.gz', pins, index['offsets_sha256']), 'rt', encoding='utf8') as f:
        offsets = keyed(csv.DictReader(f), waiting)
    meta = read(R/'tail_projection3108.json', pins, frame['inputs']['tail_projection3108'])['files']['review']
    projection = pin(D/meta['path'], pins, meta['sha256'])
    return candidates, overlay, targets, offsets, projection, source['pins']


def diagnose(con):
    pins = {}
    pin(Path(__file__).resolve(), pins)
    pin(D/'tail_january.py', pins)
    cand, overlay, targets, offsets, projection, parents = inputs_and_candidates(pins)
    ids = sorted(cand)
    titles = [cand[i]['title'] for i in ids]
    revs = [cand[i]['rev'] for i in ids]
    require(len(set(revs))==len(ids), 'nonunique revision')
    held = read(R/'heldIdentity72.json', pins, 'e6f47e07c8429c86a798b418a9367f939caa3e79b72745a404b80155b7fa8bf2')['report']['inputs']
    bridge = read(R/'bridgegap3108.json', pins, '9e13478490a4cf2581e02334f365c83b6ae3a87b4e671f51506e99a1d8acbc65')['report']['inputs']
    pin(D/'node_held.py', pins, held['script'])
    pin(D/'node_bridgegap.py', pins, bridge['script'])
    require(bridge['held']==parents['heldIdentity72/held.parquet'], 'different upstream review')
    dec = read(R/'held_december.json', pins, '5c448e1cb82b499302084fc2010582b58f4dc56d43ce37e70c78043276dc9652')
    require(dec['sha256']==held['projection'] and dec['manifest']==held['december'], 'December source')
    require(read(R/'dec01/roster_verified.json', pins, dec['manifest'])['complete'], 'December roster')
    december = pin(P/'sample/held26/december.parquet', pins, dec['sha256'])
    directory = read(P/'roster_jan23/verified_directory.json', pins)['directory']
    jan = read(R/'jan23/roster_verified.json', pins, bridge['jan'])
    require(jan['complete'] and len(jan['parts'])==68, 'January roster')
    parts = [str(pin(P/'roster_jan23'/directory/f, pins, h)) for f,h in jan['parts'].items()]
    query = 'select * from read_parquet(?) where page_id in ?'
    d = keyed(select(con, query, [str(december), ids]), ids)
    j = keyed(select(con, query, [parts, ids]), ids)
    x = keyed(select(con, query, [str(projection), ids]), ids)

    # The stub XML and body block are distinct products of one dump cycle.
    # Reuse the signed extraction that supplied m in node_bridgegap.
    ready = read(R/'jan_stubs_ready.json', pins, 'e53090d95308917606e38ef81ef92d22a245a1c34f29fc5de0c74bda064b2cd2')
    stub = read(R/'jan_stubs_projection.json', pins, bridge['meta'])
    require(stub['parsed']==ready['verified']==27 and stub['pins']==ready['pins'], 'stub sources')
    evidence = []
    for part in range(1,28):
        f = f'subset{part:02d}.jsonl.gz'
        name = f'enwiki-20250123-stub-articles{part}.xml.gz'
        meta = stub['parts'][f]
        require(meta['source']==ready['hashes'][name]==bridge['files'][str(part)]['source'], name)
        with gzip.open(pin(P/'jan_stubs'/f, pins, meta['sha256'])) as stream:
            for r in map(json.loads,stream):
                if r['page_id'] in cand:
                    evidence.append(dict(r, stub_file=name, stub_projection=f))
    m = keyed(evidence,ids)
    # Independently join by revision across the relevant monthly event files.
    # Joining by page_id first would hide changes of ownership.
    monthly = []
    for month in sorted({r['ts'][:7] for r in evidence}):
        info = read(P/'earlier'/(month+'.json'), pins)
        require(info['input']==f'2026-11.enwiki.{month}.tsv.bz2', month)
        monthly.append(str(pin(P/'earlier'/(month+'.parquet'), pins, info['parquet_sha256'])))
    events = keyed(select(con, """select page_id,rev,ts,parent,nbytes,content_hash,title,ns,source_month,source_row
        from read_parquet(?) where rev in ? and entity='revision' and action='create'""", [monthly,revs]), revs, 'rev')

    # Guard against changes between the snapshot and the opening boundary.
    late = pin(P/'sample/jan22_31.parquet', pins, bridge['events'])
    changes = con.execute("""select count(*) from read_parquet(?) where
        page_id in ? or (ns=0 and title in ?) or rev in ?""", [str(late),ids,titles,revs]).fetchone()[0]
    require(changes==0, 'bridge event')
    with gzip.open(pin(P/'moves27/log.jsonl.gz',pins,bridge['log'])) as f:
        for log in map(json.loads, f):
            if '2025-01-22' <= log['at_utc'] < '2025-02-01':
                require(log['src'] not in titles and log['dst'] not in titles, 'bridge log')
    actions = [str(pin(P/'sample/claims18/actions.parquet', pins, bridge['actions'])),
               str(pin(P/'sample/held26/extra.parquet', pins, bridge['earlier']))]
    history = select(con, """select page_id,ts,entity,action,rev,source_row from read_parquet(?)
        where page_id in ? order by page_id,ts,source_row""",[actions,ids])
    rows = []
    for pid in ids:
        p, r, body = cand[pid], m[pid], x[pid]
        event = events[p['rev']]
        assessment = overlay[pid]['assessment']
        require(all((a['ns'],a['title'],a['rev'],a['nbytes'],a['is_redirect'],a['is_wikitext'])==
                    (0,p['title'],p['rev'],p['nbytes'],False,True) for a in (d[pid],j[pid])), 'roster')
        require((r['ns'],r['title'],r['rev'],r['nbytes'],r['redirect'],r['model'])==
                (0,p['title'],p['rev'],p['nbytes'],False,'wikitext') and r['digest'] and
                r['ts'] < '2025-01-22' and overlay[pid]['rev']==r['rev'], 'stub mismatch')
        check = (r['ts'],r['parent'],r['nbytes'],r['digest'])
        event_payload = (str(event['ts']),event['parent'] or 0,event['nbytes'],event['content_hash'])==check
        owner = event['page_id']==pid
        exact = owner and event_payload
        same_title = event['title']==r['title'] and event['ns']==0
        proposal = p['review_ts'] is not None and p['review_hash'] is not None
        require((p['review_ts'] is None)==(p['review_hash'] is None),'partial proposal')
        if proposal:
            require((p['review_ts'],p['review_parent'],p['review_hash'])==(r['ts'],r['parent'],r['digest']), 'proposal mismatch')
        if pid in targets:
            t, o = targets[pid], offsets[pid]
            require(int(t['rev'])==int(o['rev'])==r['rev'] and o['xml'].startswith('enwiki-20250123-') and
                    (t['jan_ts'],int(t['jan_parent'] or 0),int(t['jan_bytes']))==check[:3], 'queue')
            require(body['rev'] is None, 'unexpected old body')
        else:
            require((body['rev'],str(body['ts']),body['parent'],body['nbytes'],body['digest'])==
                    (r['rev'],*check) and (body['quality'],body['kind'],body['ties'])==('ok','no_directive',1),
                    'opening source')
        prior = [dict(ts=str(v['ts']),action=v['action'],source_row=v['source_row']) for v in history
                 if v['page_id']==pid and v['entity']=='page']
        rows.append(dict(r, assessment=assessment, in_january_queue=pid in targets,
            proposal_present=proposal, proposal_match=True if proposal else None,
            both_rosters_match=True, bridge_quiet=True, page_actions=prior,
            history_projection_match=True if pid not in targets else None,
            history_job=body['source_job'], january_xml=offsets[pid]['xml'] if pid in targets else None,
            same_export_as_january_body=True, independent_event_source=True,
            independent_event_match=exact, event_payload_match=event_payload, event_owner_match=owner,
            event_title_and_namespace_match=same_title, event_page_id=event['page_id'],
            event_title=event['title'], event_namespace=event['ns'], source_month=event['source_month'],
            source_row=event['source_row'], event_ts=str(event['ts']), event_parent=event['parent'],
            event_nbytes=event['nbytes'], event_digest=event['content_hash']))
    require({r['page_id'] for r in rows if r['assessment']=='review_mismatch'}=={3716627,42803072}, 'alerts')
    def counts(subset):
        return dict(total=len(subset), missing_proposal=sum(not r['proposal_present'] for r in subset),
                    matched_payload=sum(r['event_payload_match'] for r in subset),
                    matched_owner_and_payload=sum(r['independent_event_match'] for r in subset),
                    different_owner=sum(not r['event_owner_match'] for r in subset),
                    matched_owner_payload_name=sum(r['independent_event_match'] and
                        r['event_title_and_namespace_match'] for r in subset))
    return dict(inputs=pins, rows=rows, draw_allowed=False, integrated=False,
        initial_frame_size=195312, january_queue_size=30997, summary=counts(rows),
        by_assessment={k:counts([r for r in rows if r['assessment']==k]) for k in sorted({r['assessment'] for r in rows})},
        source_notes=[
            'heldIdentity72 proposals are mandatory for its own check decisions. The later two_rosters route used matching December and January page tables and the January stub, even without a proposal.',
            'review_rev in candidate_inputs29 is copied from the candidate for reviewed rows. Zero parent may reflect coalescing. Neither substitutes for absent proposal metadata.',
            'December 2024 is a different roster cycle. January page table, stub XML and queued articles multistream XML share enwiki-20250123. The stub digest is not an independent observation of the January body.',
            'Monthly revision events are a separate 2026-11 Wikimedia history product, retrospective and not a second publisher. Only the signed revision-month files were searched for these IDs. Event comparison is by revision first. independent_event_match requires owner, revision, UTC timestamp, parent, byte count and SHA1, with title and namespace reported separately.',
            'Different event owner requires review. A digest match alone cannot establish assignment. Queue rows have no new body checks here. No initial assessment or sample is changed.'])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--check',action='store_true')
    args = parser.parse_args()
    with duckdb.connect(config={'threads':2,'memory_limit':'380MB','temp_directory':''}) as con:
        result = diagnose(con)
    raw = (json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2)+'\n').encode('utf-8')
    if args.check:
        require(OUT.read_bytes()==raw,'changed evidence')
    else:
        with OUT.open('xb') as stream:
            stream.write(raw)
    print(result['by_assessment'])


if __name__=='__main__':
    main()
