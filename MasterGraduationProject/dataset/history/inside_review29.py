"""Recheck the original 265 ordinary rows flagged in the monthly comparison.

Only the small, pinned candidate extracts are read. No online calls or population edits.
"""
import argparse
import csv
import gzip
import hashlib
import io
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

D = Path(__file__).resolve().parent
HOME = D / 'private/tail3108'
R = D / 'results'
OUT = R / 'inside_review29.json'
DETAILS = HOME / 'inside_review29.jsonl.gz'
END = '2025-02-01 00:00:00'
PINS = {
    'opening_roles29': 'e02abc958928dfd67778e5dbf31163a03d173c07f46955ea55354a14028a63a0',
    'candidate_inputs29': 'c422de259d9abd7e507f93c29f9b68a37a357f95b9373d88ff387aa924c08435',
    'jan_ownership29': '66f001fdccd6325c16150057791d0fbfa97121f79a383e44efae897852d16fae',
    'jan_event_link29': '0ca2363a0b2e5bc9dbdbed6737353a765f6e13c16e00031192d5c8261dd07d77',
    'tail_index3108': 'c2102a68f92a8510d5a76f498316f104d50e558f1b6a7263fb6f2d9617271f7c',
    'jan_reconcile29': 'd1f85bbc1b1be7d4621800198f05a9b71535c1df09b4a163608fd59fcfe6fdae',
    'jan_event_details29': '420862e7c453bce24ee1e66a003ceb78a0ff6483cd856ff2f5bc197cbb3d0dd6',
    'jan_owner_path29': 'd08c909c09f4da532ce13ee3e036202ebb035c3ab341baa14f1e26a779ae4b92',
    'reverse_opening29': '6f722b59cee338c807ae566cf131032f0a258dd912a17aff42b22c50a3ee47e5',
    'jan_extra29': 'e9b13b907134f1b6fee3ee7415afe9c2496fb474b5285d40c68e6d7e4fac3756',
    'jan_extra29_events': '43158a63c1208f8eaa875a90d81b1c468cce65a2fcdb3c2349b29dde339666a3',
    'jan_extra29_event_lookup': '61f2f27ebcfeb8cf1bdfde3c37dd9f743fc896d600333b1883107efaf6cd17ed',
    'tail_projection3108': '5aee2ced7675f4e82060d6996c1340d40dcf39bf85838de9e9bd9bbc45cfc486',
    'tail_two_rosters29': '7f333e1b07045ed4f1dad0c92eb019dae6d10a58140201267159da2165c3fecd',
    'admit_open29': '48b0620bbc0ce3bc9bd02f4da50dae38f4b921154c0ba670294f40e49ee67072',
}


def validate(condition, error):
    if not condition:
        raise ValueError(error)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(path, digest):
    payload = path.read_bytes()
    validate(sha(payload) == digest, path)
    return payload


def index(items, ids=None):
    result = {}
    for row in items:
        pid = int(row['page_id'])
        if ids is None or pid in ids:
            validate(pid not in result, ('duplicate page', pid))
            result[pid] = row
    return result


def flat(name, digest, ids=None):
    compressed = read(HOME / (name + '.jsonl.gz'), digest)
    with gzip.GzipFile(fileobj=io.BytesIO(compressed), mode='rb') as stream:
        return index(map(json.loads, stream), ids)


def small_projection(meta, ids):
    """The frozen 7.4 MB exception extract, never the raw annual archive."""
    sys.path.append(str(D.parents[1] / 'design/research/public_data_audit_20261224/.deps'))
    import duckdb
    path = HOME / 'projection/review.parquet'
    validate(D / meta['path'] == path and meta['bytes'] == path.stat().st_size, 'review extract')
    read(path, meta['sha256'])
    with duckdb.connect(config={'threads': 1, 'memory_limit': '250MB', 'temp_directory': ''}) as conn:
        cursor = conn.execute("""select page_id, need, candidate_rev, rev, ts::varchar as ts,
            parent, nbytes, quality, digest, ties, scope, comparison
            from read_parquet(?) where page_id in ?""", [str(path), sorted(ids)])
        columns = [x[0] for x in cursor.description]
        result = index(dict(zip(columns, row, strict=True)) for row in cursor.fetchall())
    validate(result.keys() == ids, 'projection coverage')
    return result


def signature(row):
    return row['rev'], row['ts'], row['parent'] or 0


def movement(candidate, event, detail):
    moves = detail['nearby_actions']
    logs = detail['associated_logs']
    if not moves and not logs:
        return 'unexplained_historical_name'
    if len(moves) != 1:
        return 'ambiguous_move'
    move = moves[0]
    if not (move['action'] == 'move' and move['page_id'] == candidate['page_id']
            and move['ns'] == 0 and move['title'].replace(' ', '_') == candidate['title']
            and event['ts'] < move['ts'] < END
            and (datetime.fromisoformat(move['ts']) - datetime.fromisoformat(event['ts'])).total_seconds() <= 2):
        return 'ambiguous_move'
    if not logs:
        return 'nearby_move_only'
    if len(logs) == 1 and event['ns'] == 0:
        log = logs[0]
        if (log['kind'], log['associated'], log['src'], log['dst'], log['at_utc']) == (
                'move', event['rev'], event['title'].replace(' ', '_'), candidate['title'], move['ts']):
            return 'move_with_revision_log'
    return 'ambiguous_move'


def compare(candidate, stub, event, detail):
    """No body, popularity, archive coverage or post-opening diagnostics in the identity test."""
    if (signature(event) != signature(stub) or event['ts'] >= END
            or (candidate['page_id'], candidate['rev']) != (stub['page_id'], stub['rev'])):
        return 'revision_mismatch'
    if event['page_id'] != candidate['page_id']:
        return 'different_monthly_owner'
    if event['title'].replace(' ', '_') != candidate['title'] or event['ns'] != 0:
        return movement(candidate, event, detail)
    if event['nbytes'] is None and not event['content_hash']:
        return 'same_identity_missing_event_payload'
    return 'other_payload_review'


def annual(candidate, stub, projection):
    validate(projection['candidate_rev'] == candidate['rev'] and projection['need'] == 'pending', 'scope')
    if projection['comparison'] == 'not_targeted':
        return 'not_targeted'
    if projection['comparison'] == 'absent':
        return 'absent_from_targeted_projection'
    if projection['ties'] != 1 or signature(stub) != signature(projection):
        return 'annual_identity_difference'
    return 'unique_matching_annual_head'


def owner_pre(candidate, event, record):
    """Only pre-opening rows. No post fields, retrospective creation clock or prior decision."""
    validate(record['event'] == event and record['rev'] == candidate['rev'], 'owner evidence')
    pre = record['pre']
    for period in ('dec01', 'jan23'):
        slot = pre[period]
        r = slot['candidate']
        validate(slot['exact_candidate'] and slot['heads'] == [candidate['page_id']]
                 and r['ns'] == 0 and not r['is_redirect'] and r['is_wikitext']
                 and all(r[k] == candidate[k] for k in ('page_id', 'rev', 'title', 'nbytes')), period)
    validate(not any(pre[n] for n in ('direct_children', 'page_actions', 'title_or_revision_logs')),
             'new owner evidence')
    later = pre['later_revisions']
    validate(all(event['ts'] < r['ts'] < END and r['page_id'] == event['page_id'] for r in later),
             'unbound pre-opening revision')
    return [r['rev'] for r in later]


def audit():
    src = {n: json.loads(read(R / (n + '.json'), h)) for n, h in PINS.items()}
    def select(name, receipt=None, key='details_sha256'):
        return flat(name, src[receipt or name][key], ids)

    roles = flat('opening_roles29', src['opening_roles29']['details_sha256'])
    ids = {k for k, r in roles.items() if r['role'] == 'ordinary_evidence'}
    validate(len(ids) == 265 and len(roles) == 1175, 'role scope')
    outside = select('admit_open29')
    validate(not outside, 'overlap with excluded list')
    meta = src['candidate_inputs29']
    validate(meta['data_sha256'] == src['opening_roles29']['features_sha256'], 'candidate binding')
    raw = json.loads(gzip.decompress(read(HOME / 'candidate_inputs29.json.gz', meta['data_sha256'])))
    validate(raw['columns'] == meta['columns'] and raw['columns'][0] == 'page_id', 'candidate columns')
    candidates = index(dict(zip(raw['columns'], r, strict=True)) for r in raw['rows'] if r[0] in ids)
    del raw
    validate(candidates.keys() == ids, 'candidate coverage')
    prior = small_projection(src['tail_projection3108']['files']['review'], ids)
    jan = read(HOME / 'january_targets.csv.gz', src['tail_index3108']['targets_sha256'])
    with gzip.open(io.BytesIO(jan), 'rt', encoding='utf-8-sig', newline='') as stream:
        regular = index(csv.DictReader(stream), ids)
    hashes = src['jan_extra29']['sha256']
    loc = 'private/tail3108/extra29/locators.json'
    extra = index(json.loads(read(D / loc, hashes[loc]))['targets'], ids)
    checks = flat('extra29/checks', hashes['private/tail3108/extra29/checks.jsonl.gz'], ids)
    extra_events = select('extra29/events', 'jan_extra29_event_lookup')
    extra_link = select('extra29/crosscheck', 'jan_extra29_events')
    linked = select('recovery29/jan_event_link29', 'jan_event_link29')
    reconciled = select('jan_reconcile29')
    normal_events = select('recovery29/jan_ownership29', 'jan_ownership29', 'detail_sha256')
    validate(regular.keys() == normal_events.keys() == linked.keys() == reconciled.keys()
             and extra.keys() == checks.keys() == extra_events.keys() == extra_link.keys()
             and not regular.keys() & extra.keys() and regular.keys() | extra.keys() == ids, 'joins')
    owner = select('jan_owner_path29')
    reverse = select('reverse_opening29', key='cross_page_sha256')
    details = index(src['jan_event_details29']['rows'], ids)
    both = index(src['tail_two_rosters29']['rows'], ids)
    events = normal_events | extra_events
    validate(len(owner) == 140 and len(reverse) == 137 and len(details) == 76 and len(both) == 3,
             'diagnostic scope')
    records = []
    for pid in sorted(ids):
        role = roles[pid]
        candidate = candidates[pid]
        revision = candidate['rev']
        event, = events[pid]['events']
        validate(revision == role['rev'] == events[pid]['rev'] and candidate['nbytes'] > 0
                 and candidate['review_rev'] == revision and role['body'] == 'text_checked', pid)
        if pid in regular:
            t = regular[pid]
            stub = dict(page_id=pid, rev=int(t['rev']), parent=int(t['jan_parent'] or 0), ts=t['jan_ts'])
            proof, link = reconciled[pid], linked[pid]
            digest = link['early_body_sha1']
            validate(proof['verified'] and proof['assessment'] == link['prior'] == role['body']
                     and revision == proof['rev'] == link['rev'] and link['event_check'] == role['event']
                     and candidate['nbytes'] == int(t['jan_bytes']) and t['route'] == candidate['route'], pid)
            if t['title_check'] == 'matched':
                validate(t['title'] == candidate['title'] and proof['title_source'] == 'roster', pid)
            else:
                validate(t['title_check'] == 'other_revision' and candidate['route'] == 'replayed_main'
                         and proof['title_source'] == 'event_then_move', pid)
        else:
            stub = extra[pid]
            proof, link = checks[pid], extra_link[pid]
            digest = proof['digest']
            validate(proof['verified'] and proof['title_equal'] and proof['assessment'] == link['body'] == role['body']
                     and stub['candidate_title'] == stub['title'] == candidate['title']
                     and candidate['nbytes'] == stub['nbytes'] == proof['nbytes']
                     and signature(proof) == signature(stub) and link['rev'] == revision
                     and link['event'] == role['event'], pid)
        validate(digest and signature(event) == signature(stub) and event['ts'] < END, pid)
        if candidate['cohort'] in ('reviewed', 'restored'):
            validate((candidate['review_ts'], candidate['review_parent'], candidate['review_hash'])
                     == (stub['ts'], stub['parent'] or 0, digest), pid)
        if stub['ts'] >= '2025-01-22':
            validate((candidate['event_ts'], candidate['event_parent'], candidate['event_bytes'], candidate['event_hash'])
                     == (stub['ts'], stub['parent'] or 0, candidate['nbytes'], digest), pid)
        detail = details.get(pid)
        if detail:
            validate(detail['event'] == event and detail['snapshot_digest'] == digest
                     and detail['opening_title'] == candidate['title'] and detail['rev'] == revision, pid)
        finding = compare(candidate, stub, event, detail)
        head = annual(candidate, stub, prior[pid])
        row = dict(page_id=pid, rev=revision, route=candidate['route'], source='regular' if pid in regular else 'extra',
                   event=role['event'], event_page_id=event['page_id'], event_ns=event['ns'],
                   ts=stub['ts'], parent=stub['parent'] or 0, reason=finding, annual_identity=head,
                   january_body=role['body'], annual_body='not_verified_here', event_payload='matches_january',
                   two_rosters='not_rechecked_here', reverse_owner='not_applicable')
        if head == 'unique_matching_annual_head':
            annual_row = prior[pid]
            validate(annual_row['quality'] == 'missing' and annual_row['nbytes'] == -1
                     and not annual_row['digest'], pid)
            row['annual_body'] = 'missing_in_annual_export'
        if finding == 'same_identity_missing_event_payload':
            validate(role['event'] == 'event_incomplete' and candidate['route'] == 'stable_main', pid)
            row.update(event_payload='missing_length_and_digest', decision='no_monthly_identity_conflict')
            row['pending'] = ('confirm_rosters_and_branches' if head == 'unique_matching_annual_head'
                              else 'confirm_annual_head_rosters_and_branches')
        else:
            validate(event['nbytes'] == candidate['nbytes'] and event['content_hash'] == digest, pid)
            if finding == 'different_monthly_owner':
                validate(role['event'] == 'owner_differs', pid)
                row.update(decision='hold_owner_conflict', pending='establish_owner_at_opening',
                           reverse_owner='no_cross_page_hit_in_extract')
                if pid in owner:
                    row['foreign_later_revisions'] = owner_pre(candidate, event, owner[pid])
                    row['two_rosters'] = 'same_candidate_revision'
                if pid in reverse:
                    x = reverse[pid]
                    validate(x['association'] == 'other_page' and x['exported_page'] == event['page_id']
                             and signature(x) == signature(stub) and x['digest'] == digest
                             and x['nbytes'] == candidate['nbytes'], pid)
                    row['reverse_owner'] = 'annual_and_monthly_same_foreign_owner'
            else:
                validate(role['event'] == 'check_name_or_namespace_change' and detail
                         and finding in ('move_with_revision_log', 'nearby_move_only', 'unexplained_historical_name'), pid)
                row.update(decision='hold_name_or_namespace', pending='verify_full_move_and_version_path',
                           title_status=detail['title_status'], associated_logs=[x['log_id'] for x in detail['associated_logs']])
                if pid in both:
                    x = both[pid]
                    validate(x['both_rosters_match'] and x['bridge_quiet'] and signature(x) == signature(stub), pid)
                    row['two_rosters'] = 'same_candidate_revision'
        records.append(row)

    def count(field, items=records):
        return Counter(r[field] for r in items)

    validate(count('reason') == {'different_monthly_owner': 144, 'same_identity_missing_event_payload': 67,
            'move_with_revision_log': 10, 'nearby_move_only': 37, 'unexplained_historical_name': 7}, 'findings')
    owners = [r for r in records if r['decision'] == 'hold_owner_conflict']
    names = [r for r in records if r['decision'] == 'hold_name_or_namespace']
    incomplete = [r for r in records if r['decision'] == 'no_monthly_identity_conflict']
    validate(count('annual_identity', incomplete) == {'unique_matching_annual_head': 46, 'not_targeted': 21},
             'unexpected annual identity')
    report = dict(inputs=PINS, script=sha(Path(__file__).read_bytes()), opening_exclusive_utc=END,
                  scope=len(records), events=count('event'), source=count('source'), decisions=count('decision'),
                  findings=count('reason'), pending=count('pending'), january_body=count('january_body'),
                  annual_body=count('annual_body'), event_payload=count('event_payload'),
                  owner=dict(two_rosters=count('two_rosters', owners), reverse=count('reverse_owner', owners),
                             pre_opening_foreign_later_revisions=sum(bool(r.get('foreign_later_revisions')) for r in owners)),
                  names=dict(title_status=count('title_status', names), two_rosters=count('two_rosters', names),
                             event_ns=count('event_ns', names), routes=count('route', names)),
                  incomplete=dict(routes=count('route', incomplete), annual_identity=count('annual_identity', incomplete),
                                  annual_body=count('annual_body', incomplete)),
                  other_unresolved_owner_flags=sum(r['role'] == 'unresolved' and r['event'] == 'owner_differs'
                                                   for r in roles.values()),
                  excluded_overlap=0, draw_allowed=False, membership_changed=False, integrated=False,
                  post_used_for_selection=False, approved_changes=0, full_history=False,
                  limits=[
                      'Only flagged ordinary rows in the old candidate frame. This is not a complete census of conflicts.',
                      'January text was previously checked. Annual absence, annual text loss and identity are separate fields.',
                      'A length and digest missing together are not contrary identity evidence. Recheck anchors, branches and uncovered annual heads before claiming full symmetry.',
                      'Foreign owner conflicts remain held even with identical payloads or two concordant rosters. A reverse miss does not establish absence.',
                      'Move evidence is local to a two-second window. Linked movement logs cover December and January. The entire move and revision path is not certified.',
                      'The old stable_main route checks the January anchor and January 22-31 activity. It alone does not demonstrate the December chain.',
                      'Retrospective event and annual owner labels may disagree with the historic owner. No post-opening actions, creation clocks or heat features are used for adjudication.'])
    return report, records


def encoded(data):
    return (json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(',', ':')) + '\n').encode()


def main():
    parser = argparse.ArgumentParser()
    options = parser.add_mutually_exclusive_group()
    options.add_argument('--save', action='store_true')
    options.add_argument('--check', action='store_true')
    args = parser.parse_args()
    report, rows = audit()
    payload = gzip.compress(b''.join(encoded(row) for row in rows), mtime=0)
    report['details_sha256'] = sha(payload)
    for path, data in [(DETAILS, payload), (OUT, encoded(report))]:
        if args.save and not path.exists():
            with path.open('xb') as stream:
                stream.write(data)
        if args.save or args.check:
            validate(path.read_bytes() == data, path)
    print(report['decisions'], report['incomplete'], sha(encoded(report)))


if __name__ == '__main__':
    main()
