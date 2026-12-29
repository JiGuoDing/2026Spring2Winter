"""Explain title differences in the fixed 3108 recovery queue. No retrieval or inclusion changes.

From dataset/history run python -B tail_title_events.py [--check].
"""
import argparse
from collections import Counter
import csv
from datetime import datetime
import gzip
from hashlib import sha256
import json
from pathlib import Path
from xml.sax.saxutils import unescape

from tail_january import D, P, R, WORK, duckdb, pin, read, require

OUT = R/'tail_title_events3108.json'


def decode(title):
    # Decode XML once. A literal ampersand in a database title is not input markup.
    return unescape(title, {'&quot;':'"', '&apos;':chr(39)}).replace(' ','_')


def by_page(path):
    with gzip.open(path,'rt',encoding='utf8',newline='') as f:
        rows = list(csv.DictReader(f))
    by_id = {int(row['page_id']):row for row in rows}
    require(len(by_id)==len(rows)==30997,'duplicate or incomplete recovery list')
    return by_id


def build():
    inputs = {}
    for path in (Path(__file__).resolve(),D/'tail_january.py'):
        pin(path,inputs)
    recovery = read(R/'tail_recovery3108.json',inputs,
                    '2d5b80fa9769ee5b1cbefa446f17226a9ac565319922ebbb6df2db757b58fba2')
    index = read(R/'tail_index3108.json',inputs,
                 'c2102a68f92a8510d5a76f498316f104d50e558f1b6a7263fb6f2d9617271f7c')
    roster = read(R/'jan23/roster_verified.json',inputs,
                  '26468c6be4695f5ca06e946d476e372b704309b36a5e2e874f07df75f32a2c95')
    meta = read(P/'events/2025-01.json',inputs,
                '31496feb5828c35e76239d04d3a2c73a8acd23cf1295ee3c1d900f3b8a98f131')
    events = pin(P/'events/2025-01.parquet',inputs,
                 '60222498cdd78d41425d27ae40522770a76f8f162d1a70cb2c181fa0185650b6')
    require(meta['bytes']==events.stat().st_size,'events size')
    footer = roster['dump_footer'].split('completed on ')[1]
    require(index['targets_sha256']==recovery['files']['private/tail3108/january_targets.csv.gz'],
            'index and queue do not match')
    targets = by_page(pin(WORK/'january_targets.csv.gz',inputs,index['targets_sha256']))
    offsets = by_page(pin(WORK/'january_offsets.csv.gz',inputs,index['offsets_sha256']))
    require(targets.keys()==offsets.keys(),'index page set')
    raw,changes,missing = Counter(),Counter(),{}
    for pid,t in targets.items():
        offset = offsets[pid]
        require(t['rev']==offset['rev'],'wrong target revision')
        title, indexed = t['title'].replace(' ','_'), offset['title']
        reason = 'unknown' if not title else ('matched' if title==indexed else 'different')
        require(offset['title_status']==reason,'index comparison drift')
        raw[reason] += 1
        require((t['jan_ts']>footer)==(not title),'observed snapshot timing differs')
        if not title:
            missing[pid] = t
            continue
        require(decode(indexed)==title,'title mismatch after single XML decode')
        if reason=='different':
            changes['ampersand' if indexed.replace('&amp;','&')==title else 'double_quote'] += 1
            require(indexed.replace('&amp;','&')==title or indexed.replace('&quot;','"')==title,
                    'unclassified escape')
    require(raw==index['title_status'] and changes=={'ampersand':181,'double_quote':11},'index counts')
    require(len(missing)==425,'unexpected unresolved count')
    with duckdb.connect(config={'threads':1,'memory_limit':'320MB','temp_directory':''}) as db:
        rows = db.execute("""with wanted as (select unnest(?)::bigint as rev)
          select page_id,rev,parent,ts,nbytes,content_hash,ns,title,source_row
          from read_parquet(?) e join wanted using(rev)
          where e.entity='revision' and e.action='create' order by page_id,rev""",
          [[int(t['rev']) for t in missing.values()],str(events)]).fetchall()
        require(len(rows)==len(missing) and {r[0] for r in rows}==missing.keys(),'ambiguous revision ownership')
        proof,exceptions = [],[]
        for pid,rev,parent,stamp,n,digest,ns,title,source_row in rows:
            target = missing[pid]
            require((str(rev),str(parent),str(stamp),str(n))==
                    tuple(target[k] for k in ['rev','jan_parent','jan_ts','jan_bytes'])
                    and ns==0 and title and digest and stamp<datetime(2025,2,1),'revision coordinates')
            indexed = decode(offsets[pid]['title'])
            direct = title.replace(' ','_')==indexed
            evidence = dict(page_id=pid,rev=rev,parent=parent,ts=str(stamp),nbytes=n,content_hash=digest,
                            revision_title=title,indexed_title=indexed,source_row=source_row,direct=direct)
            proof.append(evidence)
            if not direct:
                later = db.execute("""select ts,ns,title,action,source_row from read_parquet(?)
                    where page_id=? and ts>? and ts<'2025-02-01' and entity='page'
                    order by ts,source_row""",[str(events),pid,stamp]).fetchall()
                require(len(later)==1,'no unique intervening page event')
                moment,namespace,new_name,action,source = later[0]
                require(action=='move' and namespace==0 and indexed==new_name.replace(' ','_'),
                        'unexplained change')
                evidence.update(move_ts=str(moment),move_source_row=source,move_title=new_name,
                                seconds_after_revision=int((moment-stamp).total_seconds()))
                exceptions.append(evidence)
    require(len(exceptions)==1 and exceptions[0]['page_id']==61044317
            and exceptions[0]['seconds_after_revision']==1,'unexpected move evidence')
    serialized = json.dumps(proof,sort_keys=True,separators=(',',':')).encode()
    return dict(checkpoint=3108,inputs=inputs,targets=len(targets),raw_title_status=raw,decoded_differences=changes,
                matched_roster_after_decode=len(targets)-len(missing),
                no_title_by_reason=Counter(t['title_check'] for t in missing.values()),
                page_table_footer=roster['dump_footer'],missing_title_revision_range=[
                    min(t['jan_ts'] for t in missing.values()),max(t['jan_ts'] for t in missing.values())],
                revision_coordinates_confirmed=len(proof),direct_revision_title=sum(r['direct'] for r in proof),
                matched_after_move=len(exceptions),moves=exceptions,
                evidence_rows_sha256=sha256(serialized).hexdigest(),source=meta['input'],
                chronology='Timestamps compared as recorded. The dump label does not establish an atomic snapshot.',
                limits='The index supplies page IDs and titles, not revision identity or text. '
                       'Revision evidence is from the January event extract. Check each XML body independently. '
                       'The observed move explains a name difference without establishing a complete title history.',
                bodies_verified_here=0,integrated=False,sample_drawn=False,draw_allowed=False)


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument('--check',action='store_true')
    check = cli.parse_args().check
    report = build()
    data = (json.dumps(report,sort_keys=True,indent=2)+'\n').encode()
    if not check and not OUT.exists():
        with OUT.open('xb') as dst:
            dst.write(data)
    require(OUT.read_bytes()==data,'existing or regenerated receipt differs')
    print(report['raw_title_status'],report['direct_revision_title'],report['matched_after_move'],
          sha256(data).hexdigest())


if __name__=='__main__':
    main()
