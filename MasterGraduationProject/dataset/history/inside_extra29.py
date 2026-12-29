"""Read only the targeted roster row groups and the 20 routed opening summaries.

Never use absence in a later archive as proof of absence at the opening date.
"""
import argparse
import gzip
import io
import json
import sys
from collections import Counter
from pathlib import Path

from inside_review29 import D, HOME, R, END, PINS, encoded, flat, index, read, sha, validate

OUT = R / 'inside_extra29.json'
DETAILS = HOME / 'inside_extra29.jsonl.gz'
SOURCES = {
    'inside_review29': '113d90313834f250eea230ca3808352c7765de880db834fbe360481eff11e107',
    'catalog_xml3108_months18': 'b250970ba47845d29d4ec6ac8688439a3fc4c8303037035723e8f87be3861486',
    'dec01/roster_verified': 'b28330f8b668317f6799117708e043a97c215432ea0f90cf84b93eeb2c0c7b5f',
    'jan23/roster_verified': '26468c6be4695f5ca06e946d476e372b704309b36a5e2e874f07df75f32a2c95',
    'candidate_inputs29': PINS['candidate_inputs29'],
}
RECEIPTS = '854f84e49e4faad8de2f3ba480fabfd5ff723d9e16cf45d38db54db36551f4f9'


def roster(conn, label, stage, meta, ids):
    validate(meta['complete'] and len(meta['parts']) == 68, label)
    root = D / 'private' / ('roster_' + label) / stage
    paths = [str(root / filename) for filename in meta['parts']]
    # Read footers, then bound each query to a single non-overlapping page-id interval.
    info = conn.execute("""select file_name, row_group_id,
        min(try_cast(stats_min_value as bigint)) filter(path_in_schema='page_id'),
        max(try_cast(stats_max_value as bigint)) filter(path_in_schema='page_id'),
        sum(total_compressed_size) from parquet_metadata(?) group by all""", [paths]).fetchall()
    validate({x[0] for x in info} == set(paths), label)
    result = {}
    selected = set()
    count = size = 0
    last = -1
    for path, group_id, lo, hi, nbytes in sorted(info, key=lambda r: r[2]):
        validate(last < lo <= hi, 'overlapping roster row groups')
        last = hi
        targets = {pid for pid in ids if lo <= pid <= hi}
        if not targets:
            continue
        count += 1
        size += nbytes
        selected.add(path)
        cursor = conn.execute("""select page_id,ns,title,rev,nbytes,is_redirect,is_wikitext
            from read_parquet(?) where page_id between ? and ?""", [path, min(targets), max(targets)])
        names = [c[0] for c in cursor.description]
        found = index((dict(zip(names, t, strict=True)) for t in cursor.fetchall()), targets)
        validate(found.keys() == targets and not result.keys() & targets, 'incomplete roster lookup')
        for pid, row in found.items():
            result[pid] = dict(row, part=Path(path).name, row_group=group_id)
    validate(result.keys() == ids, label)
    return result, dict(targets=len(result), part_count=len(selected), row_groups=count, compressed_bytes=size,
                        original_footer=meta['dump_footer'], rows_sha256=sha(encoded(result)))


def check_annual(catalog, missing):
    location = {}
    for pid in missing:
        route, = [x for x in catalog['routes'] if x['lo'] <= pid <= x['hi']]
        validate(route['storage'] == 'sqlite+zstd' and pid not in catalog['revision_pieces_pending'], pid)
        location[pid] = route['directory'].rsplit('/', 1)[1]
    parts = {}
    root = D / 'private/expansion'
    for job in sorted(set(location.values())):
        parts[job] = [(root / (job + ext)).read_bytes() for ext in ('.done', '.proof')]
    sums = {job: [sha(x) for x in pair] for job, pair in parts.items()}
    validate(sha(encoded(sums).rstrip(b'\n')) == RECEIPTS, 'opening receipts')
    lookups = {}
    revs = {v['rev'] for v in missing.values()}
    files = {}
    for job, pair in parts.items():
        done, proof = map(json.loads, pair)
        ack = done['ack']
        route, = [r for r in catalog['routes'] if r['directory'].endswith('/' + job)]
        validate(proof['job'] == job and proof['counts'] == done['summary']
                 and proof['sha256'] == route['source_sha256']
                 and all(proof[f] == route[f] for f in ('file', 'lo', 'hi', 'host'))
                 and ack['host'] == proof['host'] and ack['manifest'] in route['manifests']
                 and ack['manifest'].endswith('/' + proof['receipt']), job)
        digest = ack['hashes']['phase2_20261225/shards/' + job + '/opening.tsv.gz']
        data = read(root / (job + '.tsv.gz'), digest)
        targets = {k for k, j in location.items() if j == job}
        before, after = {}, {}
        n = 0
        with gzip.GzipFile(fileobj=io.BytesIO(data), mode='rb') as fh:
            for line in fh:
                page, rev, stamp, _ = line.split(b'\t', 3)
                pid = int(page)
                n += 1
                validate(route['lo'] <= pid <= route['hi'] and stamp < END.encode(), job)
                validate(pid not in missing and int(rev) not in revs, 'annual hit requires review')
                for k in targets:
                    if pid < k:
                        before[k] = max(pid, before.get(k, -1))
                    if pid > k:
                        after[k] = min(pid, after.get(k, pid))
        validate(n == proof['counts']['opening_rows'] and before.keys() == after.keys() == targets, job)
        files[job] = dict(rows=n, compressed_bytes=len(data), sha256=digest, host=proof['host'])
        for k in targets:
            lookups[k] = dict(job=job, predecessor_id=before[k], successor_id=after[k])
    return lookups, files


def relation(dec, jan, record):
    validate(dec['page_id'] == jan['page_id'] == record['page_id']
             and dec['title'] == jan['title'] and jan['rev'] == record['rev'], 'identity')
    validate(all(x['ns'] == 0 and x['is_wikitext'] and not x['is_redirect'] and x['nbytes'] > 0
                 for x in (dec, jan)), 'ordinary anchors')
    if dec['rev'] == jan['rev']:
        validate(dec['nbytes'] == jan['nbytes'] and record['ts'] < '2024-12-01', 'unexpected overlap')
        return 'unchanged'
    validate('2024-12-03 16:12:45' < record['ts'] < '2025-01-23 13:51:21', 'ambiguous change')
    return 'direct_parent' if record['parent'] == dec['rev'] else 'intermediate_revisions_unchecked'


def audit():
    meta = {k: json.loads(read(R / (k + '.json'), h)) for k, h in SOURCES.items()}
    validate(meta['inside_review29']['script'] == sha((D / 'inside_review29.py').read_bytes()), 'helper changed')
    previous = flat('inside_review29', meta['inside_review29']['details_sha256'])
    targets = {k: r for k, r in previous.items() if r['event'] == 'event_incomplete'}
    missing = {k: r for k, r in targets.items() if r['annual_identity'] == 'not_targeted'}
    validate(len(targets) == 67 and len(missing) == 21, 'scope')
    raw = json.loads(gzip.decompress(read(HOME / 'candidate_inputs29.json.gz', meta['candidate_inputs29']['data_sha256'])))
    candidates = index(dict(zip(raw['columns'], row, strict=True)) for row in raw['rows'] if row[0] in targets)
    del raw
    sys.path.append(str(D.parents[1] / 'design/research/public_data_audit_20261224/.deps'))
    import duckdb
    with duckdb.connect(config={'threads': 1, 'memory_limit': '200MB', 'temp_directory': ''}) as conn:
        dec, dmeta = roster(conn, 'dec01', 'stage_62544', meta['dec01/roster_verified'], targets.keys())
        jan, jmeta = roster(conn, 'jan23', 'stage_36688', meta['jan23/roster_verified'], targets.keys())
    lookup, files = check_annual(meta['catalog_xml3108_months18'], missing)
    rows = []
    for pid, r in sorted(targets.items()):
        validate(all(candidates[pid][k] == jan[pid][k] for k in ('title', 'nbytes', 'rev')), pid)
        status = relation(dec[pid], jan[pid], r)
        annual = 'no_row_in_routed_opening_summary' if pid in lookup else r['annual_identity']
        body = 'no_candidate_to_check' if pid in lookup else r['annual_body']
        rows.append(dict(page_id=pid, rev=r['rev'], ts=r['ts'], parent=r['parent'], dec=dec[pid], jan=jan[pid],
                         relationship=status, annual_identity=annual, annual_body=body, january_body=r['january_body'],
                         annual_lookup=lookup.get(pid), decision='pending_path_and_ownership_verification'))
    categories = Counter(v['annual_identity'] for v in rows)
    by_group = {g: Counter(v['relationship'] for v in rows if v['annual_identity'] == g) for g in categories}
    counts = Counter(v['relationship'] for v in rows)
    validate(counts == {'unchanged': 53, 'direct_parent': 8, 'intermediate_revisions_unchecked': 6}, 'anchor evidence')
    report = dict(scope=len(rows), inputs=SOURCES, opening_receipts_sha256=RECEIPTS, script=sha(Path(__file__).read_bytes()),
                  opening_exclusive_utc=END, scoped_rosters=dict(december=dmeta, january=jmeta), anchors=counts,
                  annual_identity=categories, annual_by_anchors=by_group, annual_body=Counter(v['annual_body'] for v in rows),
                  annual_opening_shards=files, opening_rows_read=sum(v['rows'] for v in files.values()),
                  opening_bytes_read=sum(v['compressed_bytes'] for v in files.values()),
                  draw_allowed=False, membership_changed=False, integrated=False, post_used_for_selection=False,
                  approved_changes=0, limits=[
                      'Only 67 original ordinary rows with missing monthly length and digest. Roster labels are not atomic snapshot times.',
                      'Rosters use the original verified part manifests, Parquet footer ranges and newly checked target rows. Full roster files were not rehashed.',
                      'All 20 routed opening summaries were rehashed and checked against their receipts. Revision searches here cover these summaries only.',
                      'No annual candidate is distinct from an identified annual revision whose body is missing. Neither implies historic absence.',
                      'An unchanged or directly linked pair of anchors does not exclude other branches, conflicting ownership or intervening lifecycle events.',
                      'No event scan, no archive decode, no assumption that a page must survive until the later export.'])
    return report, rows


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
    print(report['annual_by_anchors'], sha(encoded(report)))


if __name__ == '__main__':
    main()
