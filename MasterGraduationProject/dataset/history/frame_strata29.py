"""Audit, never sample, the fixed pre-draw frame after the 403 January batches.

Compares the recorded all-cell preview with the small-cell rule in SAMPLING.md.
Expected counts use the old frame, not a released or reclassified population.
No page ID list, seed, new quota file or replacement candidate is produced.
"""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime
from fractions import Fraction
import gzip
import hashlib
import io
import json
from pathlib import Path

from sample_design import bucket, quotas

HERE = Path(__file__).resolve().parent
REPORT = HERE / 'results/frame_strata29.json'
TABLE = REPORT.with_suffix('.csv')
SOURCE = 'private/tail3108/'
PINS = {
    'sample_design.py': '568f68ad4bd7291072579471fc3642eda173a3fb6f9d547ae113b89e6a3aa960',
    'node_childguard.py': '3c590a4a0861e08a472c48a14368c2bb6912cc301c50c5274ea30e3336b623d7',
    'results/childguard3108_preview.csv': '88feb309588bd8131d6b814698ee4835e228bccf6a790fc30dc38fcab28a118e',
    'results/childguard3108.json': 'c88b1672cfbeb6adcdebca0a0894cf249ebe66b2716ed83b7d1bf9eb3453d9c8',
    'results/sampling_design.json': 'cff351fce5dd8418b50b6475f3443fddf5dc3cb7779035178844b9bd05b847b6',
    'results/review_status3108.json': '2bf2f4b03e383736bfd15ec5e3a31ecf2c64d02571435da727afb9db81fd5973',
    'results/jan_event_link29.json': '0ca2363a0b2e5bc9dbdbed6737353a765f6e13c16e00031192d5c8261dd07d77',
    'results/jan_reconcile29.json': 'd1f85bbc1b1be7d4621800198f05a9b71535c1df09b4a163608fd59fcfe6fdae',
    'results/jan_joint29_storage.json': '6680c1c1a7a50d5c8bf3a84c2efbc5903689c49ba4df1031854b43c8d5a4f002',
    'results/tail_frame29.json': '2c175f7a8dc528ec820230abf9f31c8acf83407bf3ea6edd71287431ff394b36',
    'results/candidate_inputs29.json': 'c422de259d9abd7e507f93c29f9b68a37a357f95b9373d88ff387aa924c08435',
}
AGES = ('01_le1','02_1to7','03_7to30','04_30to90','05_gt90')
OK = 'same_revision_owner_metadata_and_digest'
FLAGS = ('body_unchecked','event_review','both','union')
CAUSES = ('different_revision','january_version_not_substitutable','length_mismatch',
          'no_january_record','no_opening_record','redirect','review_mismatch','time_tie')
EVENTS = ('owner_differs','check_name_or_namespace_change','event_incomplete')


def require(valid, reason):
    if not valid:
        raise ValueError(reason)


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def read(name):
    return json.loads((HERE/'results'/(name+'.json')).read_bytes())


def historical_preview(counts, n):
    """Reconstruct the archived preview with one reserved seat per occupied cell."""
    total = sum(counts.values())
    left = n - len(counts)
    require(0 <= left and n <= total and all(x > 0 for x in counts.values()), 'preview capacity')
    seats = {k:1 + left*v//total for k,v in counts.items()}
    for k in sorted(counts, key=lambda k: (-(left*counts[k] % total), k)):
        if sum(seats.values()) == n:
            break
        if seats[k] < counts[k]:
            seats[k] += 1
    require(sum(seats.values()) == n and all(1 <= seats[k] <= counts[k] for k in seats),
            'preview apportionment')
    return seats


def design_preview(counts, n):
    """Check the project rule by computing exact rational shares independently."""
    project = quotas(counts, n)
    pool = dict(counts)
    check = {}
    left = n
    while pool:
        total = sum(pool.values())
        share = {k:Fraction(left*v, total) for k,v in pool.items()}
        tiny = [k for k,s in share.items() if s < 1]
        if not tiny:
            seats = {k:int(s) for k,s in share.items()}
            order = sorted(pool, key=lambda k:(seats[k]-share[k],k))
            for k in order[:left-sum(seats.values())]:
                seats[k] += 1
            check.update(seats)
            break
        for k in tiny:
            del pool[k]
            check[k] = 1
        left -= len(tiny)
    require(project == check and sum(project.values()) == n, 'independent apportionment mismatch')
    return project


def stream(name):
    with gzip.open(HERE / SOURCE / name, 'rb') as f:
        yield from map(json.loads, f)


def unique(rows):
    result = {}
    for r in rows:
        require(r['page_id'] > 0 and r['page_id'] not in result, 'duplicate page')
        result[r['page_id']] = r
    return result


def joined(row, decisions, events):
    """Consume each January page exactly once, matching on revision and batch too."""
    pid = row['page_id']
    if row['assessment'] != 'pending_january':
        require(pid not in decisions and pid not in events, 'unexpected January supplement')
        return row['assessment'], None
    require(pid in decisions and pid in events, 'missing January supplement')
    a, e = decisions.pop(pid), events.pop(pid)
    require(a['rev'] == row['rev'] == e['rev'] and a['batch'] == e['batch'], 'version or batch drift')
    require(e['prior'] == a['assessment'] and a['verified'] and a['source_reason'] == 'ok',
            'unverified source or assessment drift')
    require(e['event_check'] in (OK,*EVENTS), 'new event finding')
    return a['assessment'], e['event_check']


def tick(cell, body, event):
    require(body in ('text_checked',*CAUSES), 'unexpected opening state')
    incomplete = body != 'text_checked'
    flagged = event is not None and event != OK
    cell['previous_gap'] += 1
    cell['event_examined'] += int(event is not None)
    cell['body_unchecked'] += int(incomplete)
    cell['event_review'] += int(flagged)
    cell['both'] += int(incomplete and flagged)
    cell['union'] += int(incomplete or flagged)
    cell['body_'+body] += 1
    if event is not None:
        cell['event_'+event] += 1


def classify(p, r, spec):
    require((p['page_id'],p['rev'],p['cohort'],p['heat_band'],p['evidence'],p['visits'],p['same_title']) ==
            (r['page_id'],r['rev'],r['cohort'],r['heat_band'],r['heat_evidence'],r['visits'],r['same_title']),
            'opening key or traffic changed')
    unknown = p['heat_band'] is None
    require(unknown == (p['evidence'] not in ('robust','sensitive')), 'heat classification')
    stamp = p['event_ts'] or p['review_ts']
    require(p['nbytes'] > 0 and p['visits'] >= 0, 'invalid size or traffic')
    size = sum(p['nbytes']>=t for t in spec['bytes'])
    heat = -1 if unknown else sum(p['visits']>=t for t in spec['views'])
    if stamp:
        age, size, heat = bucket(datetime.fromisoformat(stamp), p['nbytes'], None if unknown else p['visits'], spec)
        require(AGES[age] == p['recency'], 'age differs')
    require(size+1 == p['size_bin'] and heat == (-1 if unknown else p['heat_band']), 'size or heat differs')
    return p['recency'],size+1,heat


def collect(spec, checks):
    raw = json.loads(gzip.decompress((HERE / SOURCE / 'candidate_inputs29.json.gz').read_bytes()))
    require(raw['columns'] == checks['columns'] and raw['pins'] == checks['pins'], 'snapshot drift')
    dec = unique(stream('jan_reconcile29.jsonl.gz'))
    ev = unique(stream('recovery29/jan_event_link29.jsonl.gz'))
    require(len(dec) == len(ev) == 30997 and dec.keys() == ev.keys(), 'January page coverage')
    cells = defaultdict(Counter)
    prev, times = 0, 0
    revs = set()
    for line, r in zip(raw['rows'], stream('tail_frame29.jsonl.gz'), strict=True):
        p = dict(zip(raw['columns'],line,strict=True))
        require(p['page_id'] > prev and p['rev'] > 0 and p['rev'] not in revs, 'duplicate opening key')
        prev = p['page_id']
        revs.add(p['rev'])
        times += int(bool(p['event_ts'] or p['review_ts']))
        k = classify(p,r,spec)
        tick(cells[k],*joined(r,dec,ev))
    require(not dec and not ev and len(revs) == checks['count'] == 195312, 'unmatched rows')
    return cells,times


def expected(group, cells, counts, seats, metric):
    return round(float(sum(Fraction(seats[k]*cells[k][metric],counts[k]) for k in group)),6)


def audit():
    inputs = dict(PINS)
    for path,h in inputs.items():
        require(sha(HERE/path) == h, path)
    spec = read('sampling_design')
    baseline = read('childguard3108')['report']
    status = read('review_status3108')
    january = read('jan_reconcile29')
    event = read('jan_event_link29')
    frame = read('tail_frame29')
    joint = read('jan_joint29_storage')['joined']
    checks = read('candidate_inputs29')
    require(baseline['combined_sha256'] == status['combined_sha256'] ==
            checks['pins']['childguard3108/combined.parquet'], 'combined signature')
    require(january['frame_sha256'] == inputs['results/tail_frame29.json'] and
            event['reconciliation_sha256'] == inputs['results/jan_reconcile29.json'] and
            january['closed'] and event['closed'] and not status['draw_allowed'], 'version boundary')
    for name,h in [('candidate_inputs29.json.gz', checks['data_sha256']),
                   ('tail_frame29.jsonl.gz', frame['overlay_sha256']),
                   ('jan_reconcile29.jsonl.gz', january['details_sha256']),
                   ('recovery29/jan_event_link29.jsonl.gz', event['details_sha256'])]:
        require(sha(HERE/SOURCE/name) == h, name)
        inputs[SOURCE+name] = h
    with (HERE/'results'/status['preview_csv']).open(encoding='utf-8-sig',newline='') as f:
        rr = list(csv.reader(f))
    require(rr[0] == baseline['columns'] and [[v[0],*map(int,v[1:])] for v in rr[1:]] ==
            baseline['preview'], 'archived margins differ')
    margins = {tuple(x[:3]):x[3:] for x in baseline['preview']}
    counts = {k:v[0] for k,v in margins.items()}
    n = spec['target']
    require(len(margins) == len(rr)-1 == 75 and n == 1000000 and
            sum(counts.values()) == status['rows'] == joint['fixed_denominator'], 'denominator')
    old = historical_preview(counts,n)
    design = design_preview(counts,n)
    require(old == {k:v[-1] for k,v in margins.items()}, 'preview did not reproduce')
    cells,times = collect(spec, checks)
    require(cells.keys() <= margins.keys(), 'unknown cell')
    total = Counter()
    details = []
    for k in sorted(margins):
        population,checked,sensitive,visits,_ = margins[k]
        c = cells[k]
        require(checked + c['previous_gap'] == population and
                c['union'] == c['body_unchecked'] + c['event_review'] - c['both'], 'cell reconciliation')
        total.update(c)
        data = dict(recency=k[0],size_bin=k[1],heat_or_minus_one=k[2],pages=population,
                    prior_text_checked=checked,prior_gap=c['previous_gap'],text_checked=population-c['body_unchecked'],
                    coverage_pct=round(100*(population-c['body_unchecked'])/population,6),
                    event_examined=c['event_examined'],**{v:c[v] for v in FLAGS},
                    union_pct=round(100*c['union']/population,6),archived_preview=old[k],
                    design_minus_archived_illustration=design[k]-old[k],
                    **{'expected_'+v:expected([k],cells,counts,design,v) for v in FLAGS},
                    **{'body_'+v:c['body_'+v] for v in CAUSES},
                    **{v:c['event_'+v] for v in EVENTS})
        details.append(data)
    require({k:total['body_'+k] for k in ('text_checked',*CAUSES)} == joint['assessment'] and
            {k:total['event_'+k] for k in (OK,*EVENTS)} == event['findings'], 'aggregate mismatch')
    require(total['previous_gap'] == status['bodies']['not_covered'] == joint['joined'] and
            status['bodies']['text_checked']+total['body_text_checked'] == joint['checked_same_frame'] and
            total['both'] == event['by_prior']['review_mismatch']['owner_differs'], 'overlap mismatch')

    def summary(keys):
        return dict(pages=sum(counts[k] for k in keys),
                    text_checked=sum(counts[k]-cells[k]['body_unchecked'] for k in keys),
                    event_examined=sum(cells[k]['event_examined'] for k in keys),
                    **{v:sum(cells[k][v] for k in keys) for v in FLAGS},
                    expected_design={v:expected(keys,cells,counts,design,v) for v in FLAGS},
                    expected_archived={v:expected(keys,cells,counts,old,v) for v in FLAGS})
    unknown = [k for k in counts if k[2] == -1]
    require(sum(old[k] for k in unknown)==status['heat_unassigned_preview'], 'unknown-heat margin')
    info = dict(
        inputs=inputs,script=sha(Path(__file__)),sample_drawn=False,draw_allowed=False,
        new_quota_published=False,eligibility_changed=False,scope='fixed 3108 candidate frame after 403 January batches',
        target=n,groups=len(counts),overall=summary(list(counts)),unknown_heat=summary(unknown),
        zero_heat=summary([k for k in counts if k[2]==0]),
        body_unchecked_by_reason={v:total['body_'+v] for v in CAUSES},
        event_review_by_reason={v:total['event_'+v] for v in EVENTS},
        by_age={age:summary([k for k in counts if k[0]==age]) for age in AGES},
        by_heat={str(h):summary([k for k in counts if k[2]==h]) for h in sorted({k[2] for k in counts})},
        age_rechecked_with_direct_time=times,prior_gaps=total['previous_gap'],
        outside_candidate_review_queue=status['all_queues'],
        preview_comparison=dict(archived='one to every occupied stratum before proportional allocation',
            design='one only for proportional shares below one, then recalculate the remaining shares',
            min_population=min(counts.values()),initial_shares_below_one=sum(n*v<status['rows'] for v in counts.values()),
            changed_strata=sum(old[k]!=design[k] for k in counts),
            seats_moved=sum(max(0,design[k]-old[k]) for k in counts),
            unknown_archived=sum(old[k] for k in unknown),unknown_design_illustration=sum(design[k] for k in unknown)),
        largest_union_rate=max(details,key=lambda x:Fraction(x['union'],x['pages'])),
        limitations=[
            'Only the 195312 former gaps were rejoined. Prior verified populations are archived stratum margins.',
            'Body unchecked includes redirect and version conflicts, not just missing files. Event review covers only the January supplement.',
            'Unknown traffic is kept separate from zero. Age labels without an explicit candidate event or review timestamp are inherited.',
            'Expected values sum per-stratum seats times affected fraction before drawing. They are not observed draws.',
            'Opening coverage, retrospective event agreement, full history and eligibility are distinct. No successor evidence or outside queue is included.'])
    return info,details


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--check',action='store_true')
    args = parser.parse_args()
    info,details = audit()
    out = io.StringIO(newline='')
    writer = csv.DictWriter(out,fieldnames=details[0].keys(),lineterminator='\n')
    writer.writeheader()
    writer.writerows(details)
    raw = out.getvalue().encode()
    info['csv_sha256'] = hashlib.sha256(raw).hexdigest()
    report = (json.dumps(info,indent=2,sort_keys=True)+'\n').encode()
    if not args.check:
        require(not TABLE.exists() and not REPORT.exists(), 'outputs exist; use --check')
        for path,data in ((TABLE,raw),(REPORT,report)):
            with path.open('xb') as f:
                f.write(data)
    require(TABLE.read_bytes()==raw and REPORT.read_bytes()==report, 'output drift')
    print(info['overall'],info['preview_comparison'],sha(REPORT))


if __name__=='__main__':
    main()
