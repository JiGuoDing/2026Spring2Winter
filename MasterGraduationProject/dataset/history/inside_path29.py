"""One pre-opening event-path review, limited to two monthly Parquet files and 67 anchors.

--save reads the partitions in one low-priority thread. --check replays the frozen
matches without a full scan. --check --rescan also reproduces the two raw queries.
"""
import argparse
from collections import Counter, defaultdict
import ctypes
import gzip
import hashlib
import json
import os
from pathlib import Path
import sys

D = Path(__file__).resolve().parent
HOME = D / 'private/tail3108'
R = D / 'results'
OUT = R / 'inside_path29.json'
DETAILS = HOME / 'inside_path29.jsonl.gz'
ANCHORS = 'a5b6aa0557b4bed608f240b049fc5eb33555d70b99d77dee00d0ddd3a9df6bed'
MONTHS = {
    '2024-12': '88ceb428f7025e2111a85e5554d249c59d32b9892e91e24bcaa6840b90bc8761',
    '2025-01': '60222498cdd78d41425d27ae40522770a76f8f162d1a70cb2c181fa0185650b6',
}
START = '2024-12-01 00:00:00'
CUT = '2025-02-01 00:00:00'
DEC_FOOTER = '2024-12-03 16:12:45'


def require(condition, error):
    if not condition:
        raise ValueError(error)


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def digest(payload):
    return hashlib.sha256(payload).hexdigest()


def encode(obj):
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':')) + '\n').encode()


def lower_priority():
    if os.name == 'nt':
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        kernel.SetPriorityClass.argtypes = (ctypes.c_void_p, ctypes.c_uint)
        if not kernel.SetPriorityClass(kernel.GetCurrentProcess(), 0x4000):
            raise ctypes.WinError(ctypes.get_last_error())
    else:
        os.nice(10)


def load_targets():
    source = R / 'inside_extra29.json'
    path = HOME / 'inside_extra29.jsonl.gz'
    require(sha(source) == ANCHORS, 'unexpected cohort')
    require(sha(path) == json.loads(source.read_bytes())['details_sha256'], 'changed anchor rows')
    with gzip.open(path) as stream:
        rows = list(map(json.loads, stream))
    data = {v['page_id']: v for v in rows}
    require(len(rows) == len(data) == len({v['jan']['title'] for v in rows}) == 67, 'duplicate ids or titles')
    for pid, r in data.items():
        require(r['jan']['page_id'] == r['dec']['page_id'] == pid and r['ts'] < CUT
                and r['dec']['title'] == r['jan']['title'] and r['rev'] == r['jan']['rev'], pid)
    return data


def source_key(r):
    return r['source_month'], r['source_row']


def sort_key(r):
    return r['ts'], source_key(r)


def reference_set(anchor, own):
    values = {anchor['jan']['rev'], anchor['dec']['rev'], anchor['parent']}
    values.update(v for e in own for v in (e['rev'], e['parent']))
    return {x for x in values if x}


def select_rows(c, files, where, args):
    cur = c.execute("""select page_id, entity, action, ts::varchar as ts, ns, title, rev, parent,
                      source_month, source_row from read_parquet(?) where """ + where, [files, *args])
    cols = [v[0] for v in cur.description]
    found = [dict(zip(cols, v, strict=True)) for v in cur.fetchall()]
    for r in found:
        require(r['source_month'] in MONTHS and r['source_month'] == r['ts'][:7]
                and START <= r['ts'] < CUT, 'out-of-window occurrence')
    return found


def scan(data):
    lower_priority()
    sys.path.append(str(D.parents[1] / 'design/research/public_data_audit_20261224/.deps'))
    import duckdb
    paths = [D / 'private/events' / (m + '.parquet') for m in MONTHS]
    files = [str(p) for p in paths]
    stats = [p.stat().st_mtime_ns for p in paths]
    for path in paths:
        require(sha(path) == MONTHS[path.stem], path)
    with duckdb.connect(config={'threads': 1, 'memory_limit': '320MB', 'temp_directory': ''}) as c:
        own = select_rows(c, files, 'page_id in (select unnest(?)::bigint)', [sorted(data)])
        references = sorted({v for pid, r in data.items()
                             for v in reference_set(r, [x for x in own if x['page_id'] == pid])})
        titles = sorted(r['jan']['title'] for r in data.values())
        linked = select_rows(c, files, """rev in (select unnest(?)::bigint)
                   or parent in (select unnest(?)::bigint)
                   or (ns=0 and replace(title, ' ', '_') in (select unnest(?)::varchar))""",
                             [references, references, titles])
    require([p.stat().st_mtime_ns for p in paths] == stats, 'partition changed while reading')
    hits = {}
    for row in own + linked:
        require(hits.setdefault(source_key(row), row) == row, 'source row conflict')
    require(len(own) == len({source_key(x) for x in own})
            and len(linked) == len({source_key(x) for x in linked}), 'repeated row')
    return sorted(hits.values(), key=sort_key)


def same_title(row, title):
    return row['ns'] == 0 and (row['title'] or '').replace(' ', '_') == title


def is_revision(row):
    return row['entity'] == 'revision' and row['action'] == 'create'


def assess(anchor, rows):
    """Follow parents, then verify that no other observed branch or lifecycle event is unexplained."""
    pid, dec, jan = anchor['page_id'], anchor['dec']['rev'], anchor['jan']['rev']
    title = anchor['jan']['title']
    for r in rows:
        require(START <= r['ts'] < CUT and r['ts'][:7] == r['source_month'], 'wrong month')
    own = [r for r in rows if r['page_id'] == pid]
    refs = reference_set(anchor, own)
    issues = set()
    foreign = []
    for e in rows:
        if e['page_id'] == pid:
            continue
        reasons = []
        if e['rev'] in refs:
            reasons.append('other_owner_of_reference')
        if e['parent'] in refs:
            reasons.append('other_page_child')
        if same_title(e, title):
            reasons.append('same_title_other_page')
        if reasons:
            foreign.append(dict(row=e, reasons=reasons))
            issues.update(reasons)

    revisions = {}
    siblings = defaultdict(list)
    for e in own:
        if not is_revision(e):
            issues.add('lifecycle_or_other_action')
            continue
        if not same_title(e, title):
            issues.add('name_or_namespace_changed')
        if not e['rev'] or e['rev'] in revisions:
            issues.add('duplicate_or_unknown_revision')
        revisions[e['rev']] = e
        if e['parent']:
            siblings[e['parent']].append(e['rev'])
        if e['ts'] > anchor['ts']:
            issues.add('later_revision')
    if any(len(v) > 1 for v in siblings.values()):
        issues.add('branch')
    if START <= anchor['ts'] < CUT:
        e = revisions.get(jan)
        if not e or (e['ts'], e['parent'] or 0) != (anchor['ts'], anchor['parent'] or 0):
            issues.add('january_metadata_disagrees')

    # A roster dump may contain early December revisions also present in the first monthly file.
    current = jan
    seen = set()
    chain = []
    overlap = []
    last = CUT
    reached = current == dec
    while current in revisions:
        if current in seen:
            issues.add('cycle')
            break
        seen.add(current)
        e = revisions[current]
        if e['ts'] >= last:
            issues.add('time_order_unresolved')
        if reached:
            if e['ts'] > DEC_FOOTER:
                issues.add('late_december_anchor')
            overlap.append(current)
        else:
            chain.append(current)
        current, last = e['parent'], e['ts']
        if current == dec:
            reached = True
    if not reached:
        issues.add('missing_link_to_december')
    if seen != revisions.keys():
        issues.add('unexplained_revision')

    return dict(page_id=pid, rev=jan, dec_rev=dec, relationship=anchor['relationship'],
                annual_identity=anchor['annual_identity'], annual_body=anchor['annual_body'],
                january_body=anchor['january_body'], issues=sorted(issues), own_events=own,
                references=sorted(refs), foreign_matches=foreign, december_overlap=overlap[::-1],
                ordered_path_after_december=chain[::-1],
                intermediate_revs=chain[:0:-1] if reached else None,
                path_status='requires_review' if issues else 'consistent_in_two_months')


def analyse(data, hits):
    details = [assess(anchor, hits) for _, anchor in sorted(data.items())]
    known = {source_key(e) for r in details for e in r['own_events']}
    known.update(source_key(v['row']) for r in details for v in r['foreign_matches'])
    require(len(known) == len(hits), 'unassigned event')
    references = {v for x in details for v in x['references']}
    statuses = Counter(r['path_status'] for r in details)
    earlier = [r for r in details if r['relationship'] == 'intermediate_revisions_unchecked']
    annual = {group: Counter(r['path_status'] for r in details if r['annual_identity'] == group)
              for group in {r['annual_identity'] for r in details}}
    report = dict(script=sha(Path(__file__)), input_sha256=ANCHORS, partitions=MONTHS,
                  start_inclusive=START, opening_exclusive=CUT, scope=len(data),
                  page_id_matches=sum(len(r['own_events']) for r in details), unique_hits=len(hits),
                  references_searched=len(references), titles_searched=len(data), hit_scope=Counter(
                      r['source_month'] for r in hits), observed_actions=Counter(
                          r['entity'] + '.' + r['action'] for r in hits),
                  path_status=statuses, annual_identity_by_path=annual,
                  issues=Counter(i for r in details for i in r['issues']),
                  foreign_matches=sum(len(r['foreign_matches']) for r in details),
                  december_overlap=sum(len(r['december_overlap']) for r in details),
                  revisions_after_december_anchor=sum(len(r['ordered_path_after_december']) for r in details),
                  previously_unchecked=len(earlier),
                  previous_gaps_resolved=sum(not r['issues'] for r in earlier),
                  intermediate_revisions=sum(len(r['intermediate_revs']) for r in earlier if not r['issues']),
                  verified_intermediate_counts=sorted(len(r['intermediate_revs']) for r in earlier if not r['issues']),
                  integrated=False, membership_changed=False, draw_allowed=False, full_history=False,
                  post_used_for_selection=False,
                  limits=[
                      'Only events in December 2024 and January 2025. Neither older branches nor unobserved events can be ruled out.',
                      'Foreign-owner check covers both anchor revisions, the January parent and all same-page monthly revisions and parents. Same-title search uses exact main-namespace title with spaces folded to underscores.',
                      'No second census of historical roster claims, move logs or suppressed events. Absence in the queried partitions is not proof of nonexistence.',
                      'The two monthly labels come from retrospective exports. They do not establish the original publication time of the data.',
                      'Body availability and annual coverage are reported separately and play no role in the path test. A path match does not change eligibility.'])
    return report, details


def replay():
    report = json.loads(OUT.read_bytes())
    require(sha(DETAILS) == report['details_sha256'], 'changed detail rows')
    values = {}
    with gzip.open(DETAILS) as f:
        for row in map(json.loads, f):
            for e in row['own_events'] + [v['row'] for v in row['foreign_matches']]:
                require(values.setdefault(source_key(e), e) == e, 'changed source row')
    return sorted(values.values(), key=sort_key)


def main():
    parser = argparse.ArgumentParser()
    command = parser.add_mutually_exclusive_group(required=True)
    command.add_argument('--save', action='store_true')
    command.add_argument('--check', action='store_true')
    parser.add_argument('--rescan', action='store_true')
    args = parser.parse_args()
    data = load_targets()
    hits = scan(data) if args.save or args.rescan else replay()
    report, details = analyse(data, hits)
    payload = gzip.compress(b''.join(encode(r) for r in details), mtime=0)
    report['details_sha256'] = digest(payload)
    for path, raw in ((DETAILS, payload), (OUT, encode(report))):
        if args.save and not path.exists():
            with path.open('xb') as stream:
                stream.write(raw)
        require(path.read_bytes() == raw, path)
    print(report['path_status'], report['issues'], report['verified_intermediate_counts'], sha(OUT))


if __name__ == '__main__':
    main()
