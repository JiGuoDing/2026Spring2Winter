"""Inspect the completed, single-file parent lookup without reopening any source parquet.

Default prints a read-only summary. --save adds a new local proof and per-page table.
--check verifies these two derived files. Missing input always returns pending.
This code never invokes the long extraction, never touches an SSH host, and never samples.
"""
import argparse
from collections import Counter,defaultdict
import gzip,hashlib,json
from pathlib import Path

from stable_identity29 import (D,R,WORK,EXTRACT,OUT,DETAILS,OPEN,START,CATALOG,EXTRA,inputs,
                               encoded,digest,require,write_once,checked_rows)
MASTER='a8ced2d4c74d8a92ec8457c6da4c8615179771f9aa11acdc83b0338581a87707'
PROGRAM='e9d114fdae79693b45d254656beae1ef0f68a97dff5903f6f023a50a74eeb68f'
REPORT=R/'stable_identity29_parents.json'
ROWS=WORK/'stable_identity29_parents.jsonl.gz'

def sources():
    require(digest(OUT)==MASTER and digest(D/'stable_identity29.py')==PROGRAM,'different main result')
    x,pins,_=inputs()
    previous=checked_rows(DETAILS,{},json.loads(OUT.read_bytes())['details_sha256'],1329)
    require(x.keys()==previous.keys(),'different stable IDs')
    require(digest(R/'earlier_months.csv')==CATALOG,'earlier reference changed')
    pins['results/earlier_months.csv']=CATALOG
    for month,h in EXTRA.items():pins['private/events/'+month+'.parquet']=h
    return x,pins,previous

def parent_role(target,parents):
    """Do not reinterpret a link to a predecessor as an ownership transfer."""
    if not parents:return 'not_found'
    if len(parents)!=1:return 'multiple_parent_revisions'
    parent=parents[0];stub=target['stub'];owner=target['events'][0]['page_id']
    require(parent['rev']==stub['parent'],'not requested parent')
    if parent['ts']>stub['ts']:return 'parent_later_than_target'
    if parent['page_id'] is None or parent['page_id']<=0:return 'parent_has_no_owner'
    if parent['page_id']==target['page_id']:
        return 'same_owner' if owner==target['page_id'] else 'parent_matches_roster_only'
    if parent['page_id']==owner:return 'parent_matches_event_only'
    return 'other_parent_owner'

def check_row(target,previous,by_rev,by_parent):
    ev=target['events'][0];stub=target['stub'];pid=target['page_id'];rev=target['rev']
    require((pid,rev)==(previous['page_id'],previous['rev']),'target identity')
    observed=by_rev.get(rev,[])
    expected=[r for r in observed if (r['source_month'],r['source_row'])==(ev['source_month'],ev['source_row'])]
    require(len(expected)==1,'target row not present exactly once')
    m=expected[0]
    require(all(m[k]==ev[k] for k in ('rev','page_id','ts','parent','ns','nbytes','title')) and
            m['digest']==ev['content_hash'],'head-event fields changed')
    parents=by_rev.get(stub['parent'],[])
    children=by_parent.get(rev,[])
    require(all(r['parent']==rev and r['ts']<OPEN for r in children),'invalid child')
    other=target['alternate_rev']
    alt=by_rev.get(other,[]) if other and other!=rev else []
    return dict(page_id=pid,rev=rev,prior=previous['evidence'],annual_head=other,annual_event_rows=alt,
                duplicate_head=len(observed)>1,head_rows=observed,parent=stub['parent'],
                parent_role=parent_role(target,parents),parent_rows=parents,child_rows=children,
                direct_child_before_december=sum(r['ts']<START for r in children),
                different_child_id=sum(r['page_id']!=pid for r in children),
                earlier_child_clock=sum(r['ts']<stub['ts'] for r in children))

def derive(x,previous,rows):
    wanted={k for v in x.values() for k in (v['rev'],v['stub']['parent'],v['alternate_rev']) if k}
    heads={v['rev'] for v in x.values()};owners=set(x)|{v['events'][0]['page_id'] for v in x.values()}
    first=min(v['stub']['ts'][:7] for v in x.values())
    by_rev=defaultdict(list);by_parent=defaultdict(list)
    last=None
    for e in rows:
        key=(e['source_month'],e['source_row'])
        require(last is None or key>last,'repeated or out-of-order source row')
        last=key
        require('2001-01'<=e['ts']<OPEN and e['ts'][:7]==key[0],'event beyond source period')
        require(e['rev'] in wanted or (key[0]>=first and e['parent'] in heads)
                or (key[0]>=START[:7] and e['page_id'] in owners),'unexpected event')
        if e['entity']=='revision' and e['action']=='create':
            by_rev[e['rev']].append(e);by_parent[e['parent']].append(e)
    return [check_row(x[k],previous[k],by_rev,by_parent) for k in sorted(x)]

def metrics(rows):
    return dict(targets=len(rows),parent_role=Counter(v['parent_role'] for v in rows),
                multiple_head_events=sum(v['duplicate_head'] for v in rows),
                any_direct_child=sum(bool(v['child_rows']) for v in rows),
                pre_december_child=sum(bool(v['direct_child_before_december']) for v in rows),
                other_id_child=sum(bool(v['different_child_id']) for v in rows),
                early_clock=sum(bool(v['earlier_child_clock']) for v in rows),
                different_annual_head_with_observed_event=sum(bool(v['annual_event_rows']) for v in rows))

def main():
    cli=argparse.ArgumentParser(description=__doc__)
    mode=cli.add_mutually_exclusive_group()
    mode.add_argument('--save',action='store_true')
    mode.add_argument('--check',action='store_true')
    cli.add_argument('--validate-inputs',action='store_true',help='verify compact source metadata, never open event tables')
    args=cli.parse_args()
    if not EXTRACT.exists() and not args.validate_inputs:
        print('pending',EXTRACT,'No scan started.');return
    x,pins,previous=sources()
    if not EXTRACT.exists():
        print('pending',EXTRACT,'Main report and all',len(x),'reference rows verified. No scan started.');return
    raw=EXTRACT.read_bytes()
    data=json.loads(gzip.decompress(raw))
    require(data['inputs']==pins,'source metadata changed')
    rows=derive(x,previous,data['rows'])
    require(len(rows)==1329,'population size')
    content=gzip.compress(b''.join(encoded(r) for r in rows),mtime=0)
    result=dict(summary=metrics(rows),by_prior={k:metrics([r for r in rows if r['prior']==k]) for k in sorted({r['prior'] for r in rows})},
        original_report=MASTER,script=digest(Path(__file__)),source_sha256=hashlib.sha256(raw).hexdigest(),
        source=EXTRACT.relative_to(D).as_posix(),source_rows=len(data['rows']),details=ROWS.relative_to(D).as_posix(),
        details_sha256=hashlib.sha256(content).hexdigest(),draw_allowed=False,eligibility_changed=False,integrated=False,
        scope='Only observed creator rows in the saved 289-month extract. Parent agreement or difference is not a dated transfer. Earlier partitions were size/time checked against the existing inventory, not rehashed.')
    if args.save or args.check:
        write_once(ROWS,content,args.check)
        write_once(REPORT,encoded(result),args.check)
    print(json.dumps(result,indent=2))
if __name__=='__main__':main()
