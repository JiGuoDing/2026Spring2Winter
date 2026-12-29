"""Fixed evidence comparison, not a reconstruction of unavailable page contents.

Read only recorded identifiers, labels, archive receipts and already published checksums.
No page content, generated redirect text, API call, digest guessing or reassignment.
"""
from pathlib import Path
from collections import Counter,defaultdict
import gzip,hashlib,json,sys

D=Path(__file__).resolve().parent
R=D/'results'
HOME=D/'private/tail3108'
DETAIL=HOME/'missing_directive29.jsonl.gz'
OUT=R/'missing_directive29.json'
START='2025-02-01 00:00:00'
REPORTS={'missing_follow29':'0716525768d92d0717ee913728c3a825e2f6a53d82d007c6f46ccc7eda495d6b',
    'missing_feb29':'074c24f43738b40ba0ff65b68c521c58d6809b5db57ebc3c8bc874de9f09203d',
    'feb_targets29':'b3bf0aab87ae83b1344c2f4e4d4261ac1353822abc55d82ca32be254dc92e14d',
    'opening_late29_060':'6427ad097634deebe4fec5f5c7c3fa5909a0cf2fca869fc4d833e31a40e00721'}
INVENTORY={'anchor_restore29/checks.jsonl.gz':'48a876acace1a6398c683a2e571f182593b826b1112359731a45eeca587ec712',
   'extra29/checks.jsonl.gz':'2b138756af5dfbf4484080e19befe184b335804f4b2ed767af6ab16d13dbb9e4',
   'feb29/checks.jsonl.gz':'412f8b043e04d168618274c986213a9233c6d864e64236512bc4aca2306a0679',
   'bridge_read29/checked.jsonl.gz':'3c4f7c4fb80307b8d67cd1d8adf7813a5f35a2f70afe3dea9c5f0187eb0b78bf',
   'queue_jan29/checked.jsonl.gz':'1ffecac73e553fdc7671d940971258786d7eaba73dbbe1dd7aa7c88bfa39a8f9',
   'recovery29/jan_event_link29.jsonl.gz':'cfa5b1f783d08213eec5c149d35aafc7e898d48f88773c764678f328c4620284',
   'legacy_opening.tsv.gz':'e64be14cb26479c8f2fb323639b5412c43ce8f147935f1a37bbf89af00cc4fe2'}

def encode(x):return (json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(',',':'))+'\n').encode()
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def bound(p,h):
    if sha(p)!=h:raise ValueError('source digest changed '+p.name)
    return p
def records(name,h):
    with gzip.open(bound(HOME/name,h),'rb') as f:return list(map(json.loads,f))
def readgz(name,h):return json.loads(gzip.decompress(bound(HOME/name,h).read_bytes()))
def write_once(p,b,save):
    if save and not p.exists():
        with p.open('xb') as f:f.write(b)
    if p.read_bytes()!=b:raise ValueError('recheck failed '+p.name)

def inventory_rows(name,h):
    """A missing checksum is not a negative match."""
    with gzip.open(bound(HOME/name,h),'rt',encoding='utf8') as f:
        for line in f:
            if name.endswith('tsv.gz'):
                pid,rev,stamp,parent,length,quality,token,kind=line.rstrip('\r\n').split('\t')
                if quality=='ok' and token and token not in ('None','NULL'):
                    yield int(pid),int(rev),token
            else:
                r=json.loads(line)
                token=r.get('early_body_sha1') if name.startswith('recovery29/') else r.get('digest') if r.get('verified') else None
                if token:yield r['page_id'],r['rev'],token

def overlap(items,inventory):
    by_version=defaultdict(set);by_digest=defaultdict(set)
    for k,x in items.items():
        if x['page_id']!=k or not x['expected_digest'] or x['ts']>=START:raise ValueError('invalid target')
        by_version[x['rev']].add(k);by_digest[x['expected_digest']].add(k)
    hits=defaultdict(list);counts={}
    for source,rows in inventory.items():
        counts[source]=0
        for pid,rev,d in rows:
            if not d:continue
            counts[source]+=1
            for k in by_version.get(rev,set())|by_digest.get(d,set()):
                hits[k].append(dict(source=source,owner=pid==k,revision=items[k]['rev']==rev,
                                    checksum=items[k]['expected_digest']==d))
    return counts,hits

def movement(pre,target,first,log):
    if not (target['page_id']==pre['page_id']==first['page_id'] and target['rev']==pre['rev'] and
          first['rev']==pre['root_or_first_child'] and first['parent']==0 and first['ts']<START and
          first['entity']=='revision' and first['action']=='create' and first['ns']==0 and
          log['kind']=='move' and log['src'] and log['dst'] and log['src']!=log['dst'] and
          log['op'] in ('move','move_redir') and log['no_redirect']==0 and log['src']==first['title'] and
          log['at_utc']==first['ts'] and first['ts']<=target['ts'] and log['log_id'] in pre['root_move_logs']):
        raise ValueError('invalid movement pairing')
    return dict(root_is_head=first['rev']==target['rev'],log_id=log['log_id'],
       association_present=log['associated'] is not None,associated_with_root=log['associated']==first['rev'],
       associated_with_head=log['associated']==target['rev'],source_name_equals_opening=log['src']==target['title'])

def delete_support(target,post,events,logs):
    """Only count a corroborated later redirect-specific deletion, never infer the earlier body."""
    if post['page_id']!=target['page_id'] or post['rev']!=target['rev']:raise ValueError('unrelated page')
    if len(post['delete_steps'])!=1:return None
    step=post['delete_steps'][0];event=step['event']
    if not (event['page_id']==target['page_id'] and event['entity']=='page' and event['action']=='delete'
            and event['ns']==0 and event['ts']>=START and event['title']==target['title']):return None
    interval=[e for e in events if START<=e['ts']<=event['ts'] and (e['page_id']==target['page_id'] or
       (e['entity']=='revision' and e['parent']==target['rev']) or
       (e['entity']=='page' and e['ns']==0 and e['title']==target['title']))]
    own=[e for e in interval if e['page_id']==target['page_id'] or (e['entity']=='revision' and e['parent']==target['rev'])]
    if own!=[event]:return None
    selected=[l for l in logs if l['ts']==event['ts'] and l['src']==target['title'] and l['kind']=='delete']
    if len(selected)!=1 or selected!=step['matched'] or selected[0]['op']!='delete_redir':return None
    return selected[0]['log_id']

def group(rows):
    return dict(pages=len(rows),earlier_version_lookup_hits=sum(bool(r['candidates']) for r in rows),
       same_role_recorded=sum(r['same_revision_redirect'] for r in rows),
       corroborated_redirect_deletion=sum(r['delete_log_id'] is not None for r in rows),
       both_later_signals=sum(r['same_revision_redirect'] and r['delete_log_id'] is not None for r in rows),
       either_later_signal=sum(r['same_revision_redirect'] or r['delete_log_id'] is not None for r in rows),
       same_revision_ordinary=sum(r['same_revision_ordinary'] for r in rows),
       movement_root_is_end=sum(bool(r['movement'] and r['movement']['root_is_head']) for r in rows),
       association_present=sum(bool(r['movement'] and r['movement']['association_present']) for r in rows),
       association_to_root=sum(bool(r['movement'] and r['movement']['associated_with_root']) for r in rows),
       association_to_head=sum(bool(r['movement'] and r['movement']['associated_with_head']) for r in rows))

def run(write):
    docs={k:json.loads(bound(R/(k+'.json'),h).read_bytes()) for k,h in REPORTS.items()}
    early=docs['missing_follow29'];later=docs['missing_feb29']
    prior=records('missing_follow29.jsonl.gz',early['details_sha256'])
    jan=readgz('missing_follow29_source.json.gz',early['source_sha256'])
    feb=readgz('missing_feb29_events.json.gz',later['extracts']['missing_feb29_events.json.gz'])['rows']
    feb_logs=readgz('missing_feb29_log.json.gz',later['extracts']['missing_feb29_log.json.gz'])['rows']
    post={r['page_id']:r for r in records('missing_feb29.jsonl.gz',later['details_sha256']) if r['prior']=='no_index_entry'}
    targets={r['page_id']:r for r in readgz('feb29/targets.json.gz',docs['feb_targets29']['target_sha256']) if r['page_id'] in post}
    snap=records('supplement29/opening_late29_060.jsonl.gz',docs['opening_late29_060']['ledger_sha256'])
    checkpoint={r['previous']['page_id']:r for r in snap if r['previous']['page_id'] in post}
    if len(prior)!=132 or len(targets)!=132 or {r['page_id'] for r in prior}!=post.keys() or checkpoint.keys()!=post.keys():raise ValueError('coverage')
    counts,hits=overlap(targets,{k:inventory_rows(k,h) for k,h in INVENTORY.items()})
    rows=[]
    for pre in prior:
        k=pre['page_id'];t=targets[k];q=post[k];s=checkpoint[k]
        if s['previous']['rev']!=t['rev'] or t['rev']!=pre['rev'] or t['title']!=q['title']:raise ValueError('identity')
        head,=[e for e in jan['events'] if e['rev']==t['rev'] and e['entity']=='revision']
        if head['content_hash']!=t['expected_digest'] or any(head[n]!=t[n] for n in ('page_id','ts','parent','title','nbytes')):raise ValueError('version')
        move=None
        if pre['pre_status']=='same_second_move_source':
            first,=[e for e in jan['events'] if e['rev']==pre['root_or_first_child'] and e['entity']=='revision']
            m,=[r for r in jan['logs'] if r['log_id'] in pre['root_move_logs']]
            move=movement(pre,t,first,m)
        table=q['early_table']
        same=table['page_id']==k and table['after_rev']==t['rev']
        redirect=bool(same and table['after_state']=='redirect' and table['alt']==k and table['alt_ns']==0
                         and table['alt_title']==t['title'] and table['alt_redirect'] is True)
        ordinary=bool(same and table['after_state']=='equal')
        did=delete_support(t,q,feb,feb_logs)
        rows.append(dict(page_id=k,rev=t['rev'],movement=move,pre_status=pre['pre_status'],
           same_revision_redirect=redirect,same_revision_ordinary=ordinary,delete_log_id=did,
           historical_lookup=s['finding'],candidates=hits.get(k,[]),body_inferred=False,eligibility_changed=False))
    focused=[r for r in rows if r['movement']]
    if len(focused)!=22:raise ValueError('wrong move cohort')
    payload=gzip.compress(b''.join(map(encode,rows)),mtime=0)
    result=dict(inputs=REPORTS,lookup_inventories=INVENTORY,lookup_valid_entries=counts,script=sha(Path(__file__)),
       details_sha256=hashlib.sha256(payload).hexdigest(),all_pages=group(rows),moves=group(focused),
       other_pages=group([r for r in rows if not r['movement']]),
       matches_by_source=Counter(c['source'] for r in rows for c in r['candidates']),
       fixed_volume_60=Counter(r['historical_lookup'] for r in rows),
       redirect_deletion_only=[r['page_id'] for r in rows if r['delete_log_id'] and not r['same_revision_redirect']],
       draw_allowed=False,integrated=False,used_for_selection=False,eligibility_changed=False,body_inferred=False,
       limits=['Scope restricted to seven local metadata inventories. They overlap and cannot establish global absence.',
               'Comparisons use only already recorded checksum values or revision IDs. No contents were synthesized or fetched.',
               'Movement records describe names and operation times, not the bytes of created redirects.',
               'Later same-version page roles and deletion logs are independent fields in this comparison, not independent data sources.',
               'No observed intervening edit in the scoped monthly actions does not establish a complete history.'])
    write_once(DETAIL,payload,write);write_once(OUT,encode(result),write)
    print(sha(OUT),sha(DETAIL),result['all_pages'],result['moves'],result['redirect_deletion_only'])
if __name__=='__main__':
    if sys.argv[1:] not in (['--save'],['--check']):raise ValueError('expected --save or --check')
    run(sys.argv[1:]==['--save'])
