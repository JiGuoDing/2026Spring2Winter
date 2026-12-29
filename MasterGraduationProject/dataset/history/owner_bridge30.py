"""Dated head checks for 204 owner disagreements. Local projections only.

--extract materializes a narrow, immutable look-up with one low-priority thread.
--save records an opinion only, --check reproduces it without reopening big tables.
"""
from collections import Counter, defaultdict
import gzip
import json
import sys
from pathlib import Path
from inside_path29 import lower_priority, require, sha, encode, digest

D = Path(__file__).resolve().parent
P = D / 'private'
H = P / 'tail3108'
R = D / 'results'
SOURCE = H / 'owner_bridge30_source.json.gz'
DETAILS = H / 'owner_bridge30.jsonl.gz'
REPORT = R / 'owner_bridge30.json'
START, CUT, STOP = '2024-12-01 00:00:00', '2025-02-01 00:00:00', '2025-03-08 00:00:00'
DEC_FOOTER = '2024-12-03 16:12:45'
JAN_FOOTER = '2025-01-23 13:51:21'
FEB_FOOTER = '2025-02-01 09:31:21'
PINS = {
    'countercases29': '0256a0ae2f6aeb7b2f39adee5463d5e1baf1e5a29791685ad6dc2c94290aab12',
    'conflict_body29': 'da5a380cd701eb8664ce0f4eebac1ac8f34f4a3c5effef42249039b9b4ce681e',
    'conflict_body29_parents': '71a281dad7a521a20e30db9b56b35df40cd0b46a3672fcb2850ce73ae076dad4',
    'jan_owner_path29': 'd08c909c09f4da532ce13ee3e036202ebb035c3ab341baa14f1e26a779ae4b92',
    'jan_extra29': 'e9b13b907134f1b6fee3ee7415afe9c2496fb474b5285d40c68e6d7e4fac3756',
    'jan_extra29_event_lookup': '61f2f27ebcfeb8cf1bdfde3c37dd9f743fc896d600333b1883107efaf6cd17ed',
    'queue_map29': '8ad244351aa3252ff3bd3615bf84bffa554bba347bf19049a104c511c51ef8e8',
    'queue_jan_evidence29': 'ba74283806f5d73eef992864a672f9e9982749b9bab730976d0c0cfc001b3f04',
    'anchor_identity29': 'b1f331f4090b9522e0a617ef2e3dbc6e84cbb269d43bd3c2de2c7d4f588a51c9',
    'identity_projection29': '2a5dc61998929ac627bbfffee4bf2e79a418dad0cd2229b172562a019970c2ae',
    'identity_bracket29': '4981bc7e6bfef39da5dfa53e375311ec2f7083205f30da2269d9f812ea74a745',
    'inside_review29': '113d90313834f250eea230ca3808352c7765de880db834fbe360481eff11e107',
    'candidate_inputs29': 'c422de259d9abd7e507f93c29f9b68a37a357f95b9373d88ff387aa924c08435',
    'reverse_opening29': '6f722b59cee338c807ae566cf131032f0a258dd912a17aff42b22c50a3ee47e5',
    'pending_api29': '9bf006acb14885f0eb1bc3e1a1d8ed24a2bd4a76ea19044c2ae7d90a5361c147',
    'moves27': 'be6f83dd6c7ca8d9b58feb66ac814c684a8dd047ca1c25aa7adfa1eb86ef9700',
    'dec01/roster_verified': 'b28330f8b668317f6799117708e043a97c215432ea0f90cf84b93eeb2c0c7b5f',
    'jan23/roster_verified': '26468c6be4695f5ca06e946d476e372b704309b36a5e2e874f07df75f32a2c95',
    'jan_event_link29': '0ca2363a0b2e5bc9dbdbed6737353a765f6e13c16e00031192d5c8261dd07d77',
    'snapshot_index': '3e10e51b44300ef588c1be29a03b75dbba713b407f7bd842698c2307b817d4c3',
    'frame_after29': '6b383c6ef2e5163a9a0976516b90451cecdd5fdf466a3ac5014b26e68bfddc76',
}
PARTITIONS = {
    '2024-12': '88ceb428f7025e2111a85e5554d249c59d32b9892e91e24bcaa6840b90bc8761',
    '2025-01': '60222498cdd78d41425d27ae40522770a76f8f162d1a70cb2c181fa0185650b6',
    '2025-02': '3ea18247a0595f2dfacc79f93c7a723234d64b278c3a3c8556262cea8a17952e',
    '2025-03': 'd76650e7919524f1174a73a2419546a40e42fe9a5b773febd2db0a3c32902fad',
}


def checked(path, signature):
    data = path.read_bytes()
    require(digest(data) == signature, path)
    return data


def written(path, raw, save):
    if save and not path.exists():
        with path.open('xb') as out:
            out.write(raw)
    require(path.read_bytes() == raw, path)


def keyed(rows):
    table = {}
    for row in rows:
        require(row['page_id'] not in table, 'duplicate ID')
        table[row['page_id']] = row
    return table


def flat(name, signature):
    raw = checked(H / (name + '.jsonl.gz'), signature)
    return keyed(map(json.loads, gzip.decompress(raw).splitlines()))


def obj(name, signature):
    return json.loads(gzip.decompress(checked(H / (name + '.json.gz'), signature)))


def targets():
    docs = {k: json.loads(checked(R / (k + '.json'), h)) for k, h in PINS.items()}
    def data(name):
        return flat(name, docs[name]['details_sha256'])

    old = data('conflict_body29')
    flags = {k: r for k, r in data('inside_review29').items() if r['event'] == 'owner_differs'}
    outside = keyed(r for r in docs['countercases29']['countercases'] if r['reason'] == 'different_monthly_owner')
    require((len(old), len(flags), len(outside), len(old.keys() | flags.keys() | outside.keys())) ==
            (28, 144, 32, 204), 'scope mismatch')
    path = data('jan_owner_path29')
    link = flat('recovery29/jan_event_link29', docs['jan_event_link29']['details_sha256'])
    checks = flat('extra29/checks', docs['jan_extra29']['sha256']['private/tail3108/extra29/checks.jsonl.gz'])
    extra = flat('extra29/events', docs['jan_extra29_event_lookup']['details_sha256'])
    queue = flat('queue_map29', docs['queue_map29']['data_sha256'])
    stable = flat('queue_jan29/evidence', docs['queue_jan_evidence29']['details_sha256'])
    events = obj('anchor_identity29_gpu04', docs['anchor_identity29']['source_sha256'])['events']
    inputs = obj('candidate_inputs29', docs['candidate_inputs29']['data_sha256'])
    require(inputs['columns'][:4] == ['page_id', 'title', 'rev', 'nbytes'], 'columns')
    c = {x[0]: x[1:4] for x in inputs['rows'] if x[0] in old or x[0] in flags}
    require(len(c) == 172 and len(path) == 167, 'join mismatch')
    records = []
    for pid, r in sorted({**flags, **old, **outside}.items()):
        if pid in outside:
            group = 'outside32'
            q = queue[pid]
            name, rev, size = q['jan_title'], q['jan_rev'], q['jan_bytes']
            if pid in stable:
                event, = stable[pid]['events']
            else:
                e, = [e for e in events if e['rev'] == rev and e['entity'] == 'revision' and e['action'] == 'create']
                event = dict(e, content_hash=e['digest'])
        else:
            group = 'pending28' if pid in old else 'inside144'
            name, rev, size = c[pid]
            if pid in path:
                event = path[pid]['event']
                require(path[pid]['event_payload_matches'] and link[pid]['early_body_sha1'] ==
                        event['content_hash'] and path[pid]['title'] == name, 'early digest')
            else:
                event, = extra[pid]['events']
                x = checks[pid]
                require(x['verified'] and x['kind'] == 'no_directive' and x['title_equal'] and
                        x['digest'] == event['content_hash'], 'extra digest')
            require(r['ts'] == event['ts'] and r['parent'] == event['parent'], 'early metadata')
        require(pid != event['page_id'] == r.get('monthly_event_owner', r.get('event_page_id')) and
                r['rev'] == rev == event['rev'] and size == event['nbytes'] and event['content_hash']
                and event['ts'] < CUT, 'mismatched foreign owner')
        records.append(dict(page_id=pid, group=group, title=name, nbytes=size, rev=rev, parent=event['parent'],
                            ts=event['ts'], other=event['page_id'], event=event))
    for field in ('rev', 'title', 'other'):
        require(len({r[field] for r in records}) == len(records), field)
    return docs, records


def refs(x):
    return {x['rev'], x['parent'], x['dec_rev']} - {None, 0}


ROSTER_QUERY = """select page_id, ns, title, rev, nbytes, is_redirect, is_wikitext from read_parquet(?)
    where page_id in (select unnest(?)::bigint) or rev in (select unnest(?)::bigint)
    or (ns=0 and title in (select unnest(?)::varchar))"""
STUB_QUERY = """select page_id,rev,parent,ts::varchar as ts,nbytes,redirect,wiki from read_parquet(?)
    where page_id in (select unnest(?)::bigint) or rev in (select unnest(?)::bigint)"""
EVENT_QUERY = """select source_month,source_row,entity,action,ts::varchar as ts,page_id,ns,
    replace(title,' ','_') as title,rev,parent,nbytes,content_hash,created::varchar as created
    from read_parquet(?) where page_id in (select unnest(?)::bigint) or rev in (select unnest(?)::bigint)
    or parent in (select unnest(?)::bigint) or (ns=0 and replace(title,' ','_') in (select unnest(?)::varchar))"""


def bindings(items):
    return dict(reports=PINS, partitions=PARTITIONS, queries=digest(encode([ROSTER_QUERY, STUB_QUERY, EVENT_QUERY])),
                targets=digest(encode(items)))


def extract():
    lower_priority()
    sys.path.append(str(D.parents[1] / 'design/research/public_data_audit_20261224/.deps'))
    import duckdb
    docs, items = targets()
    sources = dict(bindings=bindings(items))
    ids = sorted({r[k] for r in items for k in ('page_id', 'other')})
    names = sorted(r['title'] for r in items)
    revs = sorted(r['rev'] for r in items)
    print('targets', len(items), flush=True)
    with duckdb.connect(config={'threads': 1, 'memory_limit': '380MB', 'temp_directory': ''}) as c:
        def select(path, signature, query, args):
            original = path.stat()
            require(sha(path) == signature, path)
            cursor = c.execute(query, [str(path), *args])
            cols = [v[0] for v in cursor.description]
            rows = [dict(zip(cols, v, strict=True)) for v in cursor.fetchall()]
            require(path.stat().st_mtime_ns == original.st_mtime_ns and path.stat().st_size == original.st_size,
                    'changed partition')
            return rows

        for period in ('dec01', 'jan23'):
            d = docs[period + '/roster_verified']
            require(d['complete'] and len(d['parts']) == 68, 'partial roster')
            folder = P / ('roster_' + period)
            folder = folder / json.loads((folder / 'verified_directory.json').read_bytes())['directory']
            result = []
            for name, h in sorted(d['parts'].items()):
                result.extend(select(folder / name, h, ROSTER_QUERY, [ids, revs, names]))
            sources[period] = sorted(result, key=lambda r: r['page_id'])
            print(period, len(result), flush=True)
        stubs = []
        for i, part in docs['snapshot_index']['parts'].items():
            path = P / 'jan_all' / f'part{int(i):02d}.parquet'
            stubs.extend(select(path, part['sha256'], STUB_QUERY, [ids, revs]))
        sources['stubs'] = sorted(stubs, key=lambda r: r['page_id'])
        print('stubs', len(stubs), flush=True)
        dec = keyed(sources['dec01'])
        links = sorted(set().union(*(refs(dict(x, dec_rev=dec[x['page_id']]['rev'])) for x in items)))
        activity = []
        for month, signature in PARTITIONS.items():
            path = P / 'events' / (month + '.parquet')
            hits = select(path, signature, EVENT_QUERY, [ids, links, links, names])
            require(all(e['ts'][:7] == month == e['source_month'] and START <= e['ts'] < STOP for e in hits),
                    'partition mismatch')
            activity.extend(hits)
            print(month, len(hits), flush=True)
        sources['activity'] = sorted(activity, key=lambda e: (e['ts'], e['source_row']))

    aliases = set(names) | {r['title'] for k in ('dec01', 'jan23') for r in sources[k] if r['ns'] == 0}
    links = set(links)
    logs = []
    path = P / 'moves27/log.jsonl.gz'
    require(sha(path) == docs['moves27']['sha256'], 'log source')
    with gzip.open(path) as f:
        for r in map(json.loads, f):
            if START <= r['at_utc'] < CUT and (r['associated'] in links or r['src'] in aliases or r['dst'] in aliases):
                logs.append(r)
    sources['logs'] = sorted(logs, key=lambda r: r['log_id'])
    written(SOURCE, gzip.compress(encode(sources), mtime=0), True)
    print('log', len(logs), sha(SOURCE), flush=True)

def ordinary(r, x):
    return bool(r and (r['ns'], r['title'], r['is_redirect'], r['is_wikitext']) ==
                (0, x['title'], False, True) and r['nbytes'] > 0 and r['page_id'] == x['page_id'])


def role(row):
    if not row:
        return 'absent'
    if row['ns'] != 0:
        return 'other_namespace'
    return 'redirect' if row['is_redirect'] else 'nonredirect'


def relevant(e, x):
    return (e['page_id'] in (x['page_id'], x['other']) or e['rev'] in refs(x)
            or e['parent'] in refs(x) or (e['ns'] == 0 and e['title'] == x['title']))


def trace(head, goal, rows, deadline):
    """Return all reachable revisions from goal down to but excluding head."""
    edges = defaultdict(list)
    for e in rows:
        if e['entity'] == 'revision' and e['action'] == 'create':
            edges[e['rev']].append(e)
    seen, path = set(), []
    while goal != head:
        if not goal or goal in seen or len(edges[goal]) != 1:
            return None
        e, = edges[goal]
        if not e['ts'] < deadline:
            return None
        seen.add(goal)
        path.append(e)
        goal, deadline = e['parent'], e['ts']
    return path[::-1]


def precheck(x, tables, events, logs):
    """Use only the two historical rosters, January stubs and pre-cutoff occurrences.

    Reconstructed event IDs do not override a dated head. Even the alternate ID is
    inspected for unaccounted activity before the result is called quiet.
    """
    pid, other, head = x['page_id'], x['other'], x['rev']
    dec, jan, stubs = (tables[k] for k in ('dec01', 'jan23', 'stubs'))
    d, j, s = dec.get(pid), jan.get(pid), stubs.get(pid)
    issues = set()
    if not ordinary(d, x) or not ordinary(j, x):
        issues.add('missing_ordinary_roster')
    if not j or j['rev'] != head or j['nbytes'] != x['nbytes'] or x['ts'] > JAN_FOOTER:
        issues.add('january_head')
    if not s or s['redirect'] or not s['wiki'] or any(s[k] != x[k] for k in ('rev','parent','ts','nbytes')):
        issues.add('january_stub')
    if d and d['rev'] == head and (d['nbytes'] != x['nbytes'] or x['ts'] > DEC_FOOTER):
        issues.add('december_head')
    for table in (dec, jan, stubs):
        if any(k != pid and (r['rev'] == head or (r.get('ns') == 0 and r['title'] == x['title']))
               for k, r in table.items()):
            issues.add('competing_roster_claim')
    dec_rev = d and d['rev']
    active = [e for e in events if START <= e['ts'] < CUT and relevant(e, dict(x, dec_rev=dec_rev))]
    aliases = {x['title']} | {t[other]['title'] for t in (dec, jan) if other in t and t[other]['ns'] == 0}
    log_ids = [r['log_id'] for r in logs if START <= r['at_utc'] < CUT and
               (r['associated'] in refs(dict(x, dec_rev=dec_rev)) or r['src'] in aliases or r['dst'] in aliases)]
    if log_ids:
        issues.add('operation_log')
    path = trace(dec_rev, head, active, CUT)
    if path is None:
        issues.add('gap_from_december')
    if START <= x['ts'] < CUT:
        exact = [e for e in active if e['rev'] == head]
        if len(exact) != 1 or any(exact[0][k] != x[k] for k in ('ts','parent','nbytes')) or (
                exact[0]['content_hash'] != x['event']['content_hash'] or exact[0]['page_id'] != other):
            issues.add('monthly_head')
    used = {e['rev'] for e in path or []}
    for e in active:
        if e['entity'] != 'revision' or e['action'] != 'create':
            issues.add('state_change')
        elif e['parent'] == head:
            issues.add('child_of_head')
        elif e['rev'] not in used:
            issues.add('unexplained_edit_or_branch')
        elif e['page_id'] != pid:
            issues.add('path_relabelled')
        elif (e['ns'], e['title']) != (0, x['title']):
            issues.add('name_or_namespace_changed')
    state = 'hold_preopening_evidence' if issues else 'dated_head_no_observed_change'
    if issues == {'path_relabelled'}:
        state = 'linked_revisions_but_owner_differs'
    alt = stubs.get(other)
    return dict(status=state, issues=sorted(issues), dec_rev=dec_rev, same_head=dec_rev == head,
                jan_stub_exact='january_stub' not in issues,
                roster_conflict='competing_roster_claim' in issues,
                alternate_dec=role(dec.get(other)), alternate_jan=role(jan.get(other)),
                alternate_stub=bool(alt), alternate_stub_older=None if not alt else alt['ts'] < x['ts'],
                alternate_same_as_own_january_head=bool(alt and jan.get(other) and alt['rev'] == jan[other]['rev']),
                activity=[[e['source_month'], e['source_row']] for e in active],
                direct_children=[e['rev'] for e in active if e['parent'] == head],
                log_ids=log_ids, branch_path=None if path is None else [e['rev'] for e in path])


def after_path(x, e, after):
    hits = [v for v in e if CUT <= v['ts'] < STOP and relevant(v, x)]
    changed = after is not None
    path = trace(x['rev'], after['after_rev'], hits, FEB_FOOTER + '.999999') if changed else []
    steps = None if path is None else [
        {k: v[k] for k in ('rev','parent','page_id','ts','source_month','source_row')} for v in path]
    return dict(february_label=after['after_state'] if changed else 'equal',
                february_head=after['after_rev'] if changed else x['rev'],
                path_to_february=steps, february_head_monthly_other=bool(path and path[-1]['page_id'] == x['other']),
                actions=sorted({v['action'] for v in hits if v['entity'] == 'page'}),
                children=[v['rev'] for v in hits if v['entity']=='revision' and v['parent']==x['rev']])


def summarize(rows):
    def count(pred):
        return sum(bool(pred(r)) for r in rows)
    return dict(n=len(rows),
        pre_only=dict(
            status=Counter(r['pre']['status'] for r in rows),
            issues=Counter(t for r in rows for t in r['pre']['issues']),
            paired_unchanged=count(lambda r:r['pre']['same_head']),
            january_stub_exact=count(lambda r:r['pre']['jan_stub_exact']),
            alternate_jan=Counter(r['pre']['alternate_jan'] for r in rows),
            alternate_dec=Counter(r['pre']['alternate_dec'] for r in rows),
            older_distinct_alternate_stub=count(lambda r:r['pre']['alternate_stub_older'] and
                                                  r['pre']['alternate_same_as_own_january_head']),
            active=count(lambda r:r['pre']['activity']),
            children=count(lambda r:r['pre']['direct_children']), logs=count(lambda r:r['pre']['log_ids'])),
        diagnostic_only=dict(
            annual=Counter(r['later']['annual'] for r in rows),
            february=Counter(r['later']['february_label'] for r in rows),
            actions=Counter(a for r in rows for a in r['later']['actions']),
            direct_child_observed=count(lambda r:r['later']['children']),
            connected_february_heads=count(lambda r:r['later']['path_to_february']),
            february_head_monthly_other=count(lambda r:r['later']['february_head_monthly_other']),
            api=Counter(r['later']['api'] for r in rows),
            known_creation_at_or_after_opening=count(lambda r:r['later']['creation_at_or_after_opening']),
            missing_creation_clock=count(lambda r:r['later']['creation_at_or_after_opening'] is None)))


def distinguish(x, pre, tables, events):
    """Separate linked changes and overlaps from unexplained activity. Never assign a new ID."""
    issues = set(pre['issues'])
    if not issues:
        return 'quiet_two_heads'
    pid, alt = x['page_id'], x['other']
    dec, jan, stubs = (tables[k] for k in ('dec01','jan23','stubs'))
    d, j = dec.get(alt), jan.get(alt)
    if issues - {'unexplained_edit_or_branch','path_relabelled'} or pre['branch_path'] is None:
        return 'requires_review'
    rows = [e for e in events if START <= e['ts'] < CUT and relevant(e, x)]
    if any(e['entity'] != 'revision' or e['action'] != 'create' or not e['rev'] for e in rows):
        return 'requires_review'
    by_rev = {e['rev']:e for e in rows}
    if len(by_rev) != len(rows):
        return 'requires_review'
    path = [by_rev[rev] for rev in pre['branch_path']]
    left = {rev:e for rev,e in by_rev.items() if rev not in pre['branch_path']}
    if not path:
        # Main label unchanged. Only a separate, dated alternate chain in another namespace can be explained.
        if d and j and d['ns'] == j['ns'] != 0 and d['rev'] == j['rev'] != x['rev'] and left:
            separate = sorted(left.values(), key=lambda e:e['ts'])
            if (all(e['page_id'] == alt and e['ns'] == j['ns'] and e['ts'] > JAN_FOOTER for e in separate)
                    and trace(j['rev'], separate[-1]['rev'], separate, CUT) == separate):
                return 'different_namespace_chain'
        return 'unanchored_alternate_activity'
    if any(e['page_id'] != alt or e['ns'] != 0 or e['title'] != x['event']['title'] for e in path):
        return 'requires_review'
    # The first roster was completed after the beginning of the first event month.
    rev = pre['dec_rev']
    limit = path[0]['ts']
    overlap = []
    while rev in left:
        e = left.pop(rev)
        if (e['ts'] > DEC_FOOTER or e['ts'] >= limit or e['page_id'] != alt or
                e['ns'] != 0 or e['title'] != x['event']['title']):
            return 'requires_review'
        overlap.append(rev)
        rev, limit = e['parent'], e['ts']
    pre['december_overlap'] = overlap[::-1]
    if not left:
        return 'foreign_chain_between_dated_heads'
    if d and j and d['ns'] == j['ns'] == 0 and d['title'] == j['title'] == x['event']['title']:
        mirrored = trace(d['rev'], j['rev'], list(left.values()), CUT)
        alt_stub = stubs.get(alt)
        if (mirrored and len(mirrored) == len(left) and alt_stub and mirrored[-1]['ts'] <= JAN_FOOTER
                and all(v['page_id'] == pid and v['title'] == x['title'] and v['ns'] == 0 for v in mirrored)
                and all(alt_stub[k] == mirrored[-1][k] for k in ('rev','ts','parent','nbytes'))
                and j['nbytes'] == alt_stub['nbytes']):
            pre['alternate_chain'] = [v['rev'] for v in mirrored]
            return 'two_chains_with_swapped_labels'
    return 'requires_review'


def run(save):
    lower_priority()
    docs, items = targets()
    data = json.loads(gzip.decompress(checked(SOURCE, '35b3cbda555c7f1e112119f25623a77c1f46a9f0aeb3ebf06adefe35140cb67e')))
    require(data['bindings'] == bindings(items), 'source bindings')
    tables = {k:keyed(data[k]) for k in ('dec01','jan23','stubs')}
    for k, footer in [('dec01', DEC_FOOTER), ('jan23', JAN_FOOTER)]:
        require(docs[k+'/roster_verified']['dump_footer'].endswith(footer), 'date of roster')
    activity = data['activity']
    require(len(activity) == len({(v['source_month'],v['source_row']) for v in activity}), 'event duplicate')
    pre_events = [r for r in activity if START <= r['ts'] < CUT]
    pre_rows = {}
    for x in items:
        pid = x['page_id']
        p = precheck(x, tables, pre_events, data['logs'])
        p['separation'] = distinguish(dict(x, dec_rev=p['dec_rev']), p, tables, pre_events)
        pre_rows[pid] = p

    # Later facts are attached only after every pre-opening test. Prior checksums, not new online queries.
    pre_hash = digest(encode(pre_rows))
    def table(name):
        return flat(name, docs[name]['details_sha256'])
    parents = table('conflict_body29_parents')
    public = flat('pending_api29/observations', docs['pending_api29']['details_sha256'])
    original = table('jan_owner_path29')
    reverse = flat('reverse_opening29', docs['reverse_opening29']['cross_page_sha256'])
    annual = keyed(obj('identity_projection29', docs['identity_projection29']['identity_projection29.json.gz']))
    feb = flat('post_only29', docs['frame_after29']['details_sha256'])
    frames = docs['frame_after29']
    require(len(feb) == frames['compared'] - frames['counts']['equal'] and frames['compared'] == 6945523
            and frames['footer'].endswith('2025-02-01  9:31:21'), 'February exception list')
    outside = table('identity_bracket29')
    rows = []
    for x in items:
        k, rev = x['page_id'], x['rev']
        p = pre_rows[k]
        if x['group'] == 'outside32':
            require(outside[k]['jan_rev'] == rev == outside[k]['later_rev'] and
                    outside[k]['later'] == 'same_revision_label_length' and k not in feb, 'outside February row')
            a = annual[k]
            label = 'same_id'
        elif k in reverse:
            a = reverse[k]
            require(a['association'] == 'other_page' and a['exported_page'] == x['other'], 'other annual ID')
            label = 'other_id'
        else:
            a, label = None, 'no_cross_page_hit'
        if a:
            require(all(a[v] == x[v] for v in ('rev','parent','ts','nbytes')) and
                    a['digest'] == x['event']['content_hash'] and a['ties'] == 1 and a['quality'] == 'ok'
                    and a['kind'] == 'no_directive', 'annual metadata')
        if k in feb:
            require(feb[k]['rev'] == rev, 'wrong head')
        later = after_path(dict(x, dec_rev=p['dec_rev']), activity, feb.get(k))
        later['annual'] = label
        clock = None
        if k in original:
            clock = original[k]['retrospective_clock']['created']
            require(original[k]['post']['feb01']['candidate']['rev'] == later['february_head'], 'February disagreement')
        elif START <= x['ts'] < CUT:
            row, = [v for v in pre_events if v['rev'] == rev]
            clock = row['created']
        later['api'] = 'not_compared'
        if k in parents:
            require(parents[k]['rev'] == rev and parents[k]['parent_role'] == 'matches_monthly_owner', 'parent')
            if clock is not None:
                require(clock == parents[k]['retrospective_creation_clock'], 'clock mismatch')
            clock = parents[k]['retrospective_creation_clock']
            info = public[k]
            require(info['rev'] == rev and info['status'] in ('visible','badrevids'), 'API status')
            if info['status'] == 'visible':
                require(info['reported_page'] == x['other'] and info['fields']['same_january_bytes'], 'public digest')
            later['api'] = info['status']
        later['creation_at_or_after_opening'] = None if clock is None else clock >= CUT
        rows.append(dict(page_id=k, rev=rev, group=x['group'], other=x['other'],
                         source_event=[x['event']['source_month'], x['event']['source_row']],
                         pre=p, later=later, membership_changed=False))
    require(pre_hash == digest(encode(pre_rows)), 'later data changed an early finding')
    groups = {}
    for g in ('pending28','inside144','outside32','all'):
        part = [r for r in rows if g == 'all' or r['group'] == g]
        groups[g] = summarize(part)
        groups[g]['pre_only'].update(
            separation=Counter(r['pre']['separation'] for r in part),
            path_steps=sum(len(r['pre']['branch_path'] or []) for r in part),
            overlapping_december_revisions=sum(len(r['pre'].get('december_overlap',[])) for r in part))
    blob = gzip.compress(b''.join(encode(x) for x in rows), mtime=0)
    report = dict(script=sha(Path(__file__)), inputs=PINS, partitions=PARTITIONS,
        source_sha256=sha(SOURCE), details_sha256=digest(blob), pre_sha256=pre_hash,
        scope=len(rows), windows=[START, CUT, STOP], pre_roster_footers=[DEC_FOOTER,JAN_FOOTER],
        later_roster_footer=FEB_FOOTER, matches={k:len(v) for k,v in data.items() if k != 'bindings'},
        pre_events=len(pre_events), groups=groups,
        nonstandard_paths=[dict(page_id=r['page_id'], rev=r['rev'], interpretation=r['pre']['separation'],
                                activity_count=len(r['pre']['activity'])) for r in rows
                           if r['pre']['separation'] not in ('quiet_two_heads','foreign_chain_between_dated_heads')],
        visibility_unconfirmed=[r['page_id'] for r in rows if r['later']['api']=='badrevids'],
        later_changed_heads=[dict(page_id=r['page_id'], rev=r['rev'], february_head=r['later']['february_head'],
                                  role=r['later']['february_label'], path=r['later']['path_to_february'])
                             for r in rows if r['later']['february_label'] != 'equal'],
        integrated=False, draw_allowed=False, sample_drawn=False, membership_changed=False,
        confirmed_dated_transfers=0, post_used_for_selection=False, history_complete=False,
        limits=[
            'Only the 204 known conflicts. No frequency estimate for the larger population.',
            'Quiet requires matching ordinary December and January heads, January main-space stub, no other roster claim and no observed change, linked edit or action in the covered window.',
            'The SQL page tables and XML projection are distinct dated observations from one provider. No independent snapshot at midnight. The opening head is conditional on coverage of public events.',
            'Only target and alternate IDs, head, head parent, December head and exact main title were queried in the event projections. No global search for branches from every intermediate revision.',
            'Title logs cover December and January for extracted public move, delete, restore, merge and import operations. Missing destinations, hidden entries and other names can evade these checks.',
            'The monthly event series is retrospective. A connected sequence of revision numbers cannot establish when labels changed. Matching dated heads cannot establish a full revision history.',
            'Status is the initial strict test. Separation traces remaining records, including overlap with the December export. A chain crossing owner labels is still flagged.',
            'The annual, February, creation time and prior API observations are diagnostics only. A dump footer is not a row observation time. No replacement payload or new API call.',
            'A failed public lookup does not establish deletion. Keep availability separate and do not publish unconfirmed content. No population or assignment change.'])
    written(DETAILS, blob, save)
    written(REPORT, encode(report), save)
    print(groups['all'], sha(REPORT), sha(DETAILS))


if __name__ == '__main__':
    if sys.argv[1:] == ['--extract']:
        extract()
    elif sys.argv[1:] in (['--save'], ['--check']):
        run(sys.argv[1:] == ['--save'])
    else:
        raise SystemExit('choose --extract, --save, or --check')


