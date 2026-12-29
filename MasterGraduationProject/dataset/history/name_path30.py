"""Pre-opening title-path audit of the 54 originally flagged ordinary rows.

Only abstract title roles and non-personal event identifiers are persisted. --check
replays the frozen evidence. --check --rescan repeats the single-thread extraction.
"""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import sys

from inside_path29 import D, HOME, R, START, CUT, MONTHS, DEC_FOOTER, lower_priority
from inside_path29 import require, sha, encode, digest, select_rows, source_key, sort_key
from inside_extra29 import roster
from inside_review29 import flat, read

OUT = R / 'name_path30.json'
DETAILS = HOME / 'name_path30.jsonl.gz'
JAN_FOOTER = '2025-01-23 13:51:21'
PINS = {
    'inside_review29': '113d90313834f250eea230ca3808352c7765de880db834fbe360481eff11e107',
    'jan_event_details29': '420862e7c453bce24ee1e66a003ceb78a0ff6483cd856ff2f5bc197cbb3d0dd6',
    'moves27': 'be6f83dd6c7ca8d9b58feb66ac814c684a8dd047ca1c25aa7adfa1eb86ef9700',
    'jan23/roster_verified': '26468c6be4695f5ca06e946d476e372b704309b36a5e2e874f07df75f32a2c95',
    'dec01/roster_verified': 'b28330f8b668317f6799117708e043a97c215432ea0f90cf84b93eeb2c0c7b5f',
}
HELPERS = {
    'inside_review29.py': 'b7ca63b70d40540e038e4d65fb528b7da9b54197af29aeab7201fa6374fa994b',
    'inside_path29.py': '6a9aeaa769fa544adc34dc203b3ec321c198fa5808296cec2ceb9c5c638797e4',
    'inside_extra29.py': '98ffc22debd95bdc3665affdc7991d371ff6200b3cc6901ed979bc193eea6233',
}
PREFIX = {0: '', 2: 'User:', 3: 'User_talk:', 118: 'Draft:'}


def title(r):
    return PREFIX.get(r['ns'], str(r['ns']) + ':') + (r['title'] or '').replace(' ', '_')


def source():
    for f, h in HELPERS.items():
        require(sha(D / f) == h, f)
    docs = {k: json.loads(read(R / (k + '.json'), h)) for k, h in PINS.items()}
    flags = flat('inside_review29', docs['inside_review29']['details_sha256'])
    selected = {k: r for k, r in flags.items() if r['decision'] == 'hold_name_or_namespace'}
    detail = {r['page_id']: r for r in docs['jan_event_details29']['rows'] if r['page_id'] in selected}
    require(len(selected) == len(detail) == 54, 'scope')
    return docs, selected, detail


def peer_roster(c, label, stage, meta, ids):
    # Restrict probes to the independently identified prior holders of the final title.
    if not ids:
        return {}
    paths = [str(D / 'private' / ('roster_' + label) / stage / f) for f in meta['parts']]
    ranges = c.execute("""select file_name,try_cast(stats_min_value as bigint),
                       try_cast(stats_max_value as bigint) from parquet_metadata(?) where path_in_schema='page_id'""",
                       [paths]).fetchall()
    result = {}
    for pid in sorted(ids):
        for p, lo, hi in ranges:
            if lo <= pid <= hi:
                cur = c.execute("""select page_id,ns,title,rev,is_redirect,is_wikitext from read_parquet(?)
                                 where page_id=?""", [p, pid])
                cols = [a[0] for a in cur.description]
                for row in cur.fetchall():
                    require(pid not in result, 'duplicate prior holder')
                    result[pid] = dict(zip(cols, row, strict=True))
    return result


def relevant(log, names, refs):
    return log['src'] in names or log['dst'] in names or log['associated'] in refs


def scan(docs, selected, details):
    lower_priority()
    sys.path.append(str(D.parents[1] / 'design/research/public_data_audit_20261224/.deps'))
    import duckdb
    files = [D / 'private/events' / (m + '.parquet') for m in MONTHS]
    before = [p.stat().st_mtime_ns for p in files]
    for p in files:
        require(sha(p) == MONTHS[p.stem], p.name)
    filestr = [str(p) for p in files]
    with duckdb.connect(config={'threads': 1, 'memory_limit': '320MB', 'temp_directory': ''}) as c:
        dec, _ = roster(c, 'dec01', 'stage_62544', docs['dec01/roster_verified'], selected.keys())
        jan, _ = roster(c, 'jan23', 'stage_36688', docs['jan23/roster_verified'], selected.keys())
        own = select_rows(c, filestr, 'page_id in (select unnest(?)::bigint)', [sorted(selected)])
        refs = {k: {r['rev'], r['parent'], dec[k]['rev'], jan[k]['rev']} for k, r in selected.items()}
        names = {k: {details[k]['opening_title'], title(details[k]['event']), title(dec[k]), title(jan[k])}
                 for k in selected}
        for row in own:
            names[row['page_id']].add(title(row))
            refs[row['page_id']].update(z for z in (row['rev'], row['parent']) if z)
        wanted = sorted(set.union(*refs.values()) - {None, 0})
        keys = sorted({r['title'] for r in [*dec.values(), *jan.values(), *own] if r['title']}
                      | {r['event']['title'] for r in details.values()} | {r['opening_title'] for r in details.values()})
        linked = select_rows(c, filestr, """rev in (select unnest(?)::bigint) or parent in (select unnest(?)::bigint)
                  or (ns in (0,2,3,118) and replace(title,' ','_') in (select unnest(?)::varchar))""",
                             [wanted, wanted, keys])
        known = set.union(*names.values())
        log_path = D / 'private/moves27/log.jsonl.gz'
        require(sha(log_path) == docs['moves27']['sha256'] and docs['moves27']['selection'] ==
                ['2024-12-01', '2025-02-01'], 'movement log scope')
        with gzip.open(log_path) as stream:
            lookup = set(wanted)
            logs = [r for r in map(json.loads, stream) if START <= r['at_utc'] < CUT and relevant(r, known, lookup)]
        # A destination can be vacated by deletion or by a move to a temporary name.
        departures = {l['associated'] for l in logs if l['src'] in {v['opening_title'] for v in details.values()}
                      and l['kind'] == 'move' and l['associated']}
        dep_rows = select_rows(c, filestr, 'rev in (select unnest(?)::bigint)', [sorted(departures)]) if departures else []
        holders = {e['page_id'] for e in dep_rows}
        holders.update(e['page_id'] for e in linked if e['entity'] == 'page' and e['action'] == 'delete'
                       and title(e) in {v['opening_title'] for v in details.values()})
        holders -= selected.keys()
        holder_events = select_rows(c, filestr, 'page_id in (select unnest(?)::bigint)', [sorted(holders)]) if holders else []
        dec_other = peer_roster(c, 'dec01', 'stage_62544', docs['dec01/roster_verified'], holders)
        jan_other = peer_roster(c, 'jan23', 'stage_36688', docs['jan23/roster_verified'], holders)
    require(before == [p.stat().st_mtime_ns for p in files], 'input change')
    events = {}
    for row in own + linked + holder_events:
        require(events.setdefault(source_key(row), row) == row, 'conflicting event')
    evidence = []
    for k, flag in sorted(selected.items()):
        x = details[k]
        require(flag['rev'] == x['rev'] == x['event']['rev'] and x['event']['page_id'] == k, k)
        final = x['opening_title']
        ids = {p for p, r in dec_other.items() if title(r) == final}
        roles = {final: 'destination', title(x['event']): 'source'}
        require(len(roles) == 2, 'expected a title difference')
        def role(s):
            if s is None:
                return None
            if s not in roles:
                roles[s] = 'other_' + str(len(roles) - 1)
            return roles[s]

        def redacted(r, fields):
            return dict(**{f: r[f] for f in fields}, label=role(title(r)))

        def anchor(r):
            return redacted(r, ('page_id', 'rev', 'ns', 'is_redirect', 'is_wikitext')) if r else None

        def event(r):
            return redacted(r, ('page_id', 'rev', 'parent', 'ns', 'entity', 'action', 'ts', 'source_month', 'source_row'))

        related = [event(r) for r in sorted(events.values(), key=sort_key)
                   if r['page_id'] == k or r['page_id'] in ids or title(r) in names[k]
                   or (r['rev'] and r['rev'] in refs[k]) or (r['parent'] and r['parent'] in refs[k])]
        local_logs = [dict(log_id=l['log_id'], at=l['at_utc'], kind=l['kind'], operation=l['op'],
                           src=role(l['src']), dst=role(l['dst']), associated=l['associated'],
                           no_redirect=l['no_redirect']) for l in logs if relevant(l, names[k], refs[k])]
        peers = [dict(page_id=p, dec=anchor(dec_other[p]), jan=anchor(jan_other.get(p))) for p in sorted(ids)]
        evidence.append(dict(page_id=k, rev=flag['rev'], parent=flag['parent'], ts=flag['ts'],
                             event_ns=flag['event_ns'], historical_evidence=flag['reason'],
                             dec=anchor(dec[k]), jan=anchor(jan[k]), prior_holders=peers,
                             events=related, logs=local_logs))
    require(holders == {r['page_id'] for v in evidence for r in v['prior_holders']}, 'unassigned former holder')
    return evidence


def continuous(dec, head, revisions):
    seen = set()
    by_id = {r['rev']: r for r in revisions}
    if len(by_id) != len(revisions):
        return False
    current, last = head, CUT
    found = current == dec
    while current in by_id:
        if current in seen:
            return False
        seen.add(current)
        item = by_id[current]
        if item['ts'] > last or (found and item['ts'] > DEC_FOOTER):
            return False
        last, current = item['ts'], item['parent']
        found |= current == dec
    return found and len(seen) == len(revisions)


def handover(row, final_at):
    peers = row['prior_holders']
    other = [e for e in row['events'] if e['page_id'] != row['page_id'] and e['label'] == 'destination']
    outgoing = [l for l in row['logs'] if l['src'] == 'destination']
    if not peers and not other and not outgoing:
        return 'no_destination_rival_observed'
    if len(peers) != 1 or len(outgoing) != 1 or not final_at:
        return 'unresolved_destination_claim'
    p, log = peers[0], outgoing[0]
    pid = p['page_id']
    if (not p['dec']['is_redirect'] or p['dec']['label'] != 'destination'
            or not log['at'] < final_at or any(r['page_id'] != pid for r in other)):
        return 'unresolved_destination_claim'
    e = [r for r in row['events'] if r['page_id'] == pid]
    if (log['kind'] == 'delete' and not p['jan'] and len(e) == len(other) == 1 and
            e[0]['entity'] == 'page' and e[0]['action'] == 'delete' and e[0]['ts'] == log['at']):
        return 'prior_redirect_deleted'
    if (log['kind'] != 'move' or not p['jan'] or not p['jan']['is_redirect']
            or p['jan']['label'] != 'source' or other):
        return 'unresolved_destination_claim'
    back = [l for l in row['logs'] if l['src'] == log['dst'] and l['dst'] == 'source'
            and l['kind'] == 'move' and final_at < l['at']]
    revisions = [r for r in e if r['entity'] == 'revision']
    actions = [r for r in e if r['entity'] == 'page']
    if len(back) != 1 or len(actions) != 2 or not continuous(p['dec']['rev'], p['jan']['rev'], revisions):
        return 'unresolved_destination_claim'
    for l in [log, back[0]]:
        if not any(r['rev'] == l['associated'] for r in revisions):
            return 'unresolved_destination_claim'
        if not any(r['action'] == 'move' and r['ts'] == l['at'] and r['label'] == l['dst'] for r in actions):
            return 'unresolved_destination_claim'
    return 'prior_redirect_exchanged'


def classify(x):
    pid, dec, jan = x['page_id'], x['dec'], x['jan']
    own = [e for e in x['events'] if e['page_id'] == pid]
    others = [e for e in x['events'] if e['page_id'] != pid]
    revisions = [e for e in own if e['entity'] == 'revision' and e['action'] == 'create']
    moves = [e for e in own if e['entity'] == 'page' and e['action'] == 'move']
    refs = {x['rev'], x['parent'], dec['rev'], jan['rev']} | {i for e in revisions for i in [e['rev'], e['parent']]}
    refs -= {None, 0}
    issues = set()
    if any(r['page_id'] != pid or r['ns'] != 0 or r['is_redirect'] or not r['is_wikitext'] for r in (dec, jan)):
        issues.add('roster_role_changed')
    if any(not START <= e['ts'] < CUT for e in x['events']) or any(not START <= l['at'] < CUT for l in x['logs']):
        raise ValueError('out-of-period evidence')
    if any(e['parent'] in refs or e['rev'] in refs for e in others):
        issues.add('foreign_revision_or_child')
    if len(own) != len(revisions) + len(moves) or any(e['ns'] != 0 for e in own):
        issues.add('lifecycle_change')
    if not continuous(dec['rev'], x['rev'], revisions):
        issues.add('revision_path')
    if x['ts'] >= START and not any((r['rev'], r['parent'], r['ts'], r['label']) ==
                                    (x['rev'], x['parent'], x['ts'], 'source') for r in revisions):
        issues.add('revision_binding')
    end_at = None
    if moves:
        prior = dec['label']
        if dec['rev'] == x['rev'] and dec['label'] == 'destination':
            prior = 'source'
            if moves[-1]['ts'] > DEC_FOOTER:
                issues.add('invalid_roster_overlap')
        for move in moves:
            matches = [l for l in x['logs'] if l['kind'] == 'move' and l['at'] == move['ts']
                       and l['dst'] == move['label'] and l['src'] == prior and
                       any(r['rev'] == l['associated'] for r in revisions)]
            if len(matches) != 1:
                issues.add('unlinked_movement')
            prior = move['label']
        end_at = moves[-1]['ts']
        if (prior != 'destination' or x['ts'] >= end_at
                or not any(l['kind'] == 'move' and l['at'] == end_at and l['associated'] == x['rev']
                           and l['src'] == 'source' and l['dst'] == 'destination' for l in x['logs'])):
            issues.add('final_move_binding')
    elif x['ts'] >= START or revisions:
        issues.add('in_period_revision_title_not_explained')
    elif dec['label'] != 'destination' or dec['rev'] != x['rev']:
        issues.add('earlier_anchor_mismatch')
    if not moves and x['logs']:
        issues.add('unexplained_log')
    status = 'january_roster_matches'
    if jan['rev'] != x['rev'] or jan['label'] != 'destination':
        if (end_at and JAN_FOOTER < x['ts'] < end_at < CUT and jan['rev'] == x['parent']
                and jan['label'] == 'source' and dec['rev'] == jan['rev']):
            status = 'after_january_dump_before_opening'
        else:
            issues.add('january_replay_needed')
    hand = handover(x, end_at)
    if hand == 'unresolved_destination_claim':
        issues.add(hand)
    if any(e['label'] == 'source' and (not end_at or e['ts'] < end_at) for e in others):
        issues.add('source_claim_before_release')
    if issues:
        decision = 'hold_for_review'
    elif not moves and x['historical_evidence'] == 'unexplained_historical_name':
        decision = 'maintain_opening_earlier_name_unexplained'
    elif moves:
        decision = 'maintain_opening_with_verified_move'
    else:
        decision = 'maintain_opening_with_prior_move_witness'
    return dict(decision=decision, issues=sorted(issues), january_status=status, handover=hand,
                old_title_other_ids=sorted({r['page_id'] for r in others if r['label'] == 'source'}),
                revision_count=len(revisions), move_count=len(moves), december_to_final_title_changed=dec['label'] != 'destination')


def evaluate(evidence):
    records = [dict(evidence=x, **classify(x)) for x in evidence]
    require(len(records) == len({r['evidence']['page_id'] for r in records}) == 54, 'scope')
    count = lambda k: Counter(r[k] for r in records)
    report = dict(script=sha(Path(__file__)), helpers=HELPERS, sources=PINS, partitions=MONTHS,
                  start_inclusive=START, opening_exclusive=CUT, scope=len(records), decisions=count('decision'),
                  issues=Counter(i for r in records for i in r['issues']), january_status=count('january_status'),
                  destination_handover=count('handover'), old_title_taken_by_other_id=sum(bool(r['old_title_other_ids']) for r in records),
                  own_moves=sum(r['move_count'] for r in records), own_revisions=sum(r['revision_count'] for r in records),
                  december_to_final_title_changes=sum(r['december_to_final_title_changed'] for r in records),
                  original_namespace=Counter(str(x['event_ns']) for x in evidence),
                  historical_evidence=Counter(x['historical_evidence'] for x in evidence),
                  post_opening=dict(queried=False, used=False), draw_allowed=False, integrated=False,
                  membership_changed=False, approved_changes=0,
                  limits=['Flags from the original ordinary cohort only. Recommendations refer to the opening title, not continuous historical title validity.',
                          'Two roster snapshots and two monthly files are retrospective. The opening boundary is exclusive. January dump completion is distinct from February opening.',
                          'Roster part receipts were reused with targeted reads. Other claims were tested against the two monthly event files and movement logs, not a global title census.',
                          'A source title acquired by another page after a move does not transfer revision ownership or earlier traffic.',
                          'A witness around an earlier revision is not a complete move log. Missing events, private actions and pre-December branches are not excluded.',
                          'Post-opening records were not queried. Body and annual archive availability were not eligibility tests.'])
    return report, records


def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--check', action='store_true')
    group.add_argument('--save', action='store_true')
    parser.add_argument('--rescan', action='store_true')
    args = parser.parse_args()
    inputs = source()
    if args.save or args.rescan:
        evidence = scan(*inputs)
    else:
        require(sha(DETAILS) == json.loads(OUT.read_bytes())['details_sha256'], 'changed evidence')
        with gzip.open(DETAILS) as stream:
            evidence = [r['evidence'] for r in map(json.loads, stream)]
    require([r['page_id'] for r in evidence] == sorted(inputs[1]), 'changed scope')
    report, records = evaluate(evidence)
    payload = gzip.compress(b''.join(encode(r) for r in records), mtime=0)
    report['details_sha256'] = digest(payload)
    for path, data in ((DETAILS, payload), (OUT, encode(report))):
        if args.save and not path.exists():
            with path.open('xb') as stream:
                stream.write(data)
        require(path.read_bytes() == data, path)
    print(report['decisions'], report['issues'], report['destination_handover'], sha(OUT))


if __name__ == '__main__':
    main()
