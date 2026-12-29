"""Produce only a recovery queue for the signed January 23 source.

From dataset/history run python -B tail_recovery.py [--check].
Selection uses neither post-opening event columns nor workload or traffic.
"""
import argparse
from collections import Counter
import csv
import gzip
import hashlib
import io
import json
from pathlib import Path

from tail_january import D, R, P, WORK, pin, read, require, duckdb

OUTPUT = R / 'tail_recovery3108.json'
TARGETS = WORK / 'january_targets.csv.gz'
FIELDS = ('page_id','rev','jan_ts','jan_parent','jan_bytes','jan_part','title','title_source',
          'cohort','legacy_status','route','finding','archive','title_check')
LEGACY = 'private/tail3108/legacy_opening.tsv.gz'
FRAME = 'private/tail3108/legacy_frame.json.gz'


def legacy_records(inputs):
    summary = read(R/'tail_legacy3108.json',inputs,
                   '85e80a49b314fa65377049d98885a610c55f69f75f88eb0392c2c0f8c3275288')
    def path(name):
        return pin(D/name, inputs, summary['pins'][name])
    with gzip.open(path(FRAME),'rt',encoding='utf8') as f:
        frame = json.load(f)
    require(len(frame)==len({r[0] for r in frame})==summary['pending']==5796, 'legacy frame')
    by_page = {pid:(rev,n) for pid,rev,n,body in frame if body=='not_covered'}
    require(len(by_page)==5796,'pending records')
    source = {}
    with gzip.open(path(LEGACY),'rt',encoding='utf8',newline='') as f:
        for i,row in enumerate(csv.reader(f,delimiter='\t'),1):
            page,rev,ts,parent,size,status,digest,kind = row
            pid = int(page)
            if pid not in by_page:
                continue
            expect,expected_size = by_page[pid]
            require(pid not in source and int(rev)==expect and ts<'2025-02-01','ambiguous legacy identity')
            if status=='ok':
                require(digest and int(size)==expected_size,'body evidence')
                require(kind in ('direct','qualified','no_directive'),'unclassified directive')
                state = 'plain_found' if kind=='no_directive' else 'redirect'
            else:
                require(status==kind=='missing','unexpected legacy outcome')
                state = 'missing_body'
            source[pid] = state
    require(i==summary['opening_rows'],'legacy row count')
    result = {pid:(rev,source.get(pid,'absent')) for pid,(rev,n) in by_page.items()}
    require(Counter(s for _,s in result.values())==
            {'plain_found':5732,'redirect':19,'missing_body':1,'absent':44},'legacy classes')
    return result


def queue(inputs):
    january = read(R/'tail_january3108.json',inputs,
                   '2340594740997581097c99fd35c80893fdc80f8a0ff61dd0b6b4b587fc24f472')
    legacy = legacy_records(inputs)
    groups, statuses, chosen, processed = {}, {}, [], set()
    for cohort in ('ordinary','legacy','unrouted'):
        path = WORK / ('january_'+cohort+'.csv.gz')
        pin(path,inputs,january['files'][path.relative_to(D).as_posix()])
        groups[cohort] = Counter()
        with gzip.open(path,'rt',encoding='utf8',newline='') as f:
            for row in csv.DictReader(f):
                pid,rev = int(row['page_id']),int(row['rev'])
                require(row['cohort']==cohort and pid not in processed,'duplicate January page')
                processed.add(pid)
                if cohort=='legacy':
                    expect,legacy_status = legacy[pid]
                    require(expect==rev,'legacy reference')
                else:
                    require(pid not in legacy,'legacy overlap')
                    legacy_status = 'not_legacy'
                state = row['january_status']
                require(state in ('absent','different_revision','same_revision_plain'),'January classification')
                statuses.setdefault(legacy_status,Counter())[state] += 1
                if cohort=='unrouted':
                    exc = january['exception']
                    require((pid,rev)==(exc['page_id'],exc['rev']) and state=='same_revision_plain',
                            'isolated body mismatch')
                    outcome = 'separate_snapshot_found'
                elif legacy_status=='plain_found':
                    outcome = 'legacy_body_found'
                elif legacy_status=='redirect':
                    outcome = 'legacy_redirect_for_review'
                elif state=='absent':
                    require(not row['jan_rev'],'unexpected January version')
                    outcome = 'no_january_record'
                elif state=='different_revision':
                    require(int(row['jan_rev'])!=rev,'unexpected matching revision')
                    outcome = 'january_version_not_substitutable'
                else:
                    require(rev==int(row['jan_rev']) and row['jan_redirect']=='False' and row['jan_wiki']=='True'
                            and row['jan_ts']<'2025-02-01' and int(row['jan_bytes'])>0
                            and 1<=int(row['jan_part'])<=27, 'invalid recovery evidence')
                    # Explicit allowlist. Never propagate post-opening diagnostics into this queue.
                    item = {k:row[k] for k in FIELDS if k in row}
                    item['legacy_status'] = legacy_status
                    chosen.append(item)
                    outcome = 'match_to_locate'
                groups[cohort][outcome] += 1
    require(len(processed)==39243 and set(legacy)<=processed, 'source coverage')
    totals = sum(groups.values(),Counter())
    require(totals=={'legacy_body_found':5732,'separate_snapshot_found':1,'legacy_redirect_for_review':19,
                     'no_january_record':507,'january_version_not_substitutable':1987,'match_to_locate':30997},
            'unexpected partition')
    return sorted(chosen,key=lambda x:int(x['page_id'])),groups,statuses,totals


def titles(chosen,inputs):
    # Independently verified page table from the same dump date. It is a title hint only.
    rosters = read(R/'jan23/roster_verified.json', inputs,
                   '26468c6be4695f5ca06e946d476e372b704309b36a5e2e874f07df75f32a2c95')
    require(rosters['complete'] and len(rosters['parts'])==68,'January roster')
    base = P/'roster_jan23'
    folder = read(base/'verified_directory.json',inputs)['directory']
    require(folder=='stage_36688','roster folder')
    parts = [pin(base/folder/f,inputs,sig).as_posix() for f,sig in sorted(rosters['parts'].items())]
    with duckdb.connect(config={'threads':1,'memory_limit':'320MB','temp_directory':''}) as db:
        ids = [int(r['page_id']) for r in chosen]
        rows = db.execute("""with wanted as (select unnest(?)::bigint as page_id)
            select r.page_id,r.rev,r.title,r.ns,r.is_redirect,r.is_wikitext,r.nbytes
            from read_parquet(?) r join wanted w using(page_id)""",[ids,parts]).fetchall()
    names = {pid:(rev,title,ns,redir,wiki,size) for pid,rev,title,ns,redir,wiki,size in rows}
    require(len(rows)==len(names),'roster duplicated ID')
    for item in chosen:
        page = names.get(int(item['page_id']))
        item['title'] = item['title_source'] = ''
        if page is None:
            status = 'not_found'
        else:
            rev,title,ns,redir,wiki,size = page
            if rev!=int(item['rev']):
                status = 'other_revision'
            elif ns!=0 or redir is not False or wiki is not True or not title:
                status = 'incompatible_page'
            elif size!=int(item['jan_bytes']):
                status = 'length_mismatch'
            else:
                status = 'matched'
                item.update(title=title,title_source='enwiki-20250123-page')
        item['title_check'] = status


def build():
    inputs = {}
    for path in (Path(__file__).resolve(),D/'tail_january.py'):
        pin(path,inputs)
    chosen,groups,statuses,totals = queue(inputs)
    titles(chosen,inputs)
    require(len(chosen)==len({r['page_id'] for r in chosen})==30997,'queue uniqueness')
    buf = io.StringIO(newline='')
    writer = csv.DictWriter(buf,fieldnames=FIELDS,lineterminator='\n')
    writer.writeheader()
    writer.writerows(chosen)
    payload = gzip.compress(buf.getvalue().encode('utf8'),compresslevel=6,mtime=0)
    report = dict(checkpoint=3108, snapshot='2025-01-23',opening_utc='2025-02-01T00:00:00Z',
                  assessed=sum(totals.values()), partition=totals, by_cohort=groups,
                  january_by_legacy_status=statuses, targets=len(chosen),
                  target_source=Counter(r['legacy_status'] for r in chosen),
                  title_status=Counter(r['title_check'] for r in chosen),
                  target_by_stub_part=Counter(r['jan_part'] for r in chosen),
                  target_bytes_if_matched=sum(int(r['jan_bytes']) for r in chosen),
                  inputs=inputs, files={TARGETS.relative_to(D).as_posix():hashlib.sha256(payload).hexdigest()},
                  fields=FIELDS, sample_drawn=False, draw_allowed=False, integrated=False,
                  post_opening_events_used_for_selection=False, full_history=False,
                  limits=[
                      'The January main-page stub is metadata only. This queue does not certify a body.',
                      'No substitutes for different revisions or absent pages. Legacy redirects stay in review.',
                      'jan_part is a stub shard hint, not evidence that a multistream chunk contains the page.',
                      'Title is a January page-table hint in database notation. A blank title retains the page.',
                      'Check index ID and title, XML revision, timestamp, parent, namespace, type, bytes and digest.',
                      'The separate unrouted snapshot and readable legacy bodies are outside this queue.',
                      'The signed opening population is unchanged. This is not sample selection.'])
    return report,{TARGETS:payload,OUTPUT:(json.dumps(report,sort_keys=True,indent=2)+'\n').encode()}


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument('--check',action='store_true')
    check = cli.parse_args().check
    report,files = build()
    for path,data in files.items():
        if check or path.exists():
            require(path.read_bytes()==data,str(path))
    for path,data in files.items():
        if not check and not path.exists():
            with path.open('xb') as f:
                f.write(data)
        require(path.read_bytes()==data,str(path))
    print(report['partition'], report['title_status'],report['files'])


if __name__=='__main__':
    main()
