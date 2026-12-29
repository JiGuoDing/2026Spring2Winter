"""Diagnose the eight pending opening ties/revision mismatches on signed local files.

Run python -B tail_ties29.py [--check] in dataset/history. No population edits.
"""
import argparse
import gzip
import json
from pathlib import Path
from xml.etree import ElementTree as ET

from tail_january import D, P, R, WORK, duckdb, pin, read, require

OUT = R/'tail_ties29.json'
FRAME = '2c175f7a8dc528ec820230abf9f31c8acf83407bf3ea6edd71287431ff394b36'
JOINT = '6680c1c1a7a50d5c8bf3a84c2efbc5903689c49ba4df1031854b43c8d5a4f002'
JAN = '60222498cdd78d41425d27ae40522770a76f8f162d1a70cb2c181fa0185650b6'
LATE = '2025-01-22'
OPENING = '2025-02-01'
DUMPS = {'dec01':'b28330f8b668317f6799117708e043a97c215432ea0f90cf84b93eeb2c0c7b5f',
         'jan23':'26468c6be4695f5ca06e946d476e372b704309b36a5e2e874f07df75f32a2c95'}
MONTHS = {'2009-07':'4633635d7efcc4f919dd824cdad3383516fd49c2104890283f65d016f59647dc',
          '2024-09':'af65141626e5bcdbc06fe9c5fc031926a335a525b154e8fa420f939fdcc78c49'}
EVENT_COLS = 'page_id,rev,ts::varchar as ts,parent,nbytes,content_hash as digest,title,ns,entity,action'
FIELDS = ('rev','ts','parent','nbytes','digest')


def query(c,sql,params):
    cur = c.execute(sql,params)
    cols = [v[0] for v in cur.description]
    return [dict(zip(cols,row,strict=True)) for row in cur.fetchall()]


def key(r):
    return tuple(r[k] for k in FIELDS)


def only(rows,context):
    require(len(rows)==1,context)
    return rows[0]


def normal(row):
    require(row['quality']=='ok' and row['kind']=='no_directive' and row['digest']
            and row['nbytes']>0 and row['ts']<OPENING,'invalid opening text')


def order_pair(rows):
    """Only the observed two-revision case. Never break a tie by row or rev order."""
    require(len(rows)==2 and all(x['ties']==2 for x in rows),'incomplete tied pair')
    a,b=rows
    require(a['page_id']==b['page_id'] and a['ts']==b['ts'] and a['rev']!=b['rev'],'not a distinct pair')
    for x in rows:normal(x)
    ids={a['rev'],b['rev']}
    last=only([r for r in rows if r['parent'] in ids],'no unique child')
    first=only([r for r in rows if r['rev']==last['parent']],'missing parent')
    require(last!=first and first['parent'] not in ids and first['parent'] is not None,'cyclic or unlinked pair')
    return first,last


def check_tie(cand,rows,events):
    first,last=order_pair(rows)
    require(LATE<=last['ts']<OPENING and cand['page_id']==last['page_id'] and
            cand['route']=='candidate_anchor_chain' and cand['cohort']=='reviewed','route or page')
    require((cand['rev'],cand['event_ts'],cand['event_parent'],cand['event_bytes'],cand['event_hash'])
            ==key(last)==(cand['review_rev'],cand['review_ts'],cand['review_parent'],cand['nbytes'],
                           cand['review_hash']),'terminal candidate not corroborated')
    ids={r['rev'] for r in rows}
    observed=[e for e in events if e['rev'] in ids or (e['ts']>=first['ts'] and
               (e['page_id']==cand['page_id'] or (e['ns']==0 and e['title']==cand['title'])))]
    require(len(observed)==2 and {key(e) for e in observed}=={key(first),key(last)},'missing, later or duplicate event')
    require(all((e['page_id'],e['title'],e['ns'],e['entity'],e['action'])==
                (cand['page_id'],cand['title'],0,'revision','create') for e in observed),'event attribution')
    return first,last,sorted(observed,key=lambda e:e['rev']!=first['rev'])


def candidates(pins):
    joint=read(R/'jan_joint29_storage.json',pins,JOINT)['joined']
    frame=read(R/'tail_frame29.json',pins,FRAME)
    require(joint['joined']==195312 and joint['conflicts']==0,'baseline mismatch')
    for k,n in [('time_tie',7),('different_revision',1)]:
        require(joint['assessment'][k]==frame['assessment'][k]==n,'source set changed')
    with gzip.open(pin(WORK/'tail_frame29.jsonl.gz',pins,frame['overlay_sha256'])) as src:
        scope=[r for r in map(json.loads,src) if r['assessment'] in ('time_tie','different_revision')]
    ids={r['page_id'] for r in scope}
    require(len(ids)==len(scope)==8,'duplicate selected page')
    src=read(R/'candidate_inputs29.json',pins,frame['inputs']['candidate_inputs29'])
    with gzip.open(pin(WORK/'candidate_inputs29.json.gz',pins,src['data_sha256'])) as f:
        data=json.load(f)
    require(data['columns'][0]=='page_id' and data['pins']==src['pins'],'wrong snapshot')
    selected=[dict(zip(data['columns'],r,strict=True)) for r in data['rows'] if r[0] in ids]
    require(len(selected)==8,'wrong selection count')
    lookup={r['page_id']:r for r in selected}
    require({r['page_id']:r['rev'] for r in scope}=={k:v['rev'] for k,v in lookup.items()},'revision selection')
    proj=read(R/'tail_projection3108.json',pins,frame['inputs']['tail_projection3108'])['files']['opening']
    path=pin(D/proj['path'],pins,proj['sha256'])
    return scope,lookup,path


def january_stub(pins,pid):
    """Read only the page envelope and revision facts. Do not retain contributor data."""
    ready=read(R/'jan_stubs_ready.json',pins,'e53090d95308917606e38ef81ef92d22a245a1c34f29fc5de0c74bda064b2cd2')
    name='enwiki-20250123-stub-articles14.xml.gz'
    path=pin(P/'jan_stubs'/name,pins,ready['hashes'][name])
    needle=f'<id>{pid}</id>'.encode()
    rows=[]
    with gzip.open(path) as f:
        buf=b''
        while chunk:=f.read(1<<20):
            buf+=chunk
            pages=buf.split(b'</page>')
            buf=pages.pop()
            for page in pages:
                if needle not in page:continue
                start=page.index(b'<page>')
                root=ET.fromstring(page[start:]+b'</page>')
                if int(root.findtext('id'))!=pid:continue
                rev=only(root.findall('revision'),'ambiguous stub')
                body=only(rev.findall('text'),'stub text')
                stamp=rev.findtext('timestamp')
                require(stamp.endswith('Z') and root.find('redirect') is None and
                        rev.findtext('model')=='wikitext' and rev.findtext('format')=='text/x-wiki'
                        and rev.findtext('sha1')==body.get('sha1') and body.get('sha1'),'stub content fields')
                rows.append(dict(page_id=pid,title=root.findtext('title').replace(' ','_'),ns=int(root.findtext('ns')),
                    rev=int(rev.findtext('id')),ts=stamp[:-1].replace('T',' '),parent=int(rev.findtext('parentid')),
                    nbytes=int(body.get('bytes')),digest=body.get('sha1'),source=name))
    return only(rows,'January stub selection')


def match_snapshot(cand,stub,rosters,prior,probe):
    normal(prior)
    require((stub['page_id'],stub['title'],stub['ns'],stub['rev'],stub['nbytes'])==
            (cand['page_id'],cand['title'],0,cand['rev'],cand['nbytes']),'candidate binding')
    require(set(rosters)==set(DUMPS),'both rosters required')
    for r in rosters.values():
        require((r['page_id'],r['title'],r['ns'],r['rev'],r['nbytes'],r['is_redirect'],r['is_wikitext'])==
                (cand['page_id'],cand['title'],0,cand['rev'],cand['nbytes'],False,True),'roster mismatch')
    require(prior['page_id']!=cand['page_id'] and key(stub)==key(prior),'wrong archived payload')
    require((probe['page'],probe['rev'],probe['ts'],probe['bytes'],probe['digest'])==
            (prior['page_id'],prior['rev'],prior['ts'],prior['nbytes'],prior['digest']),'probe mismatch')


def cross_page(c,pins,cand,opening,jan):
    pid=cand['page_id']
    physical=only(opening,'unexpected opening rows')
    normal(physical)
    require(pid==12899072 and physical['rev']!=cand['rev'] and physical['ties']==1,'different revision')
    rosters={}
    for cohort,h in DUMPS.items():
        root=P/('roster_'+cohort)
        folder=read(root/'verified_directory.json',pins)['directory']
        manifest=read(R/cohort/'roster_verified.json',pins,h)
        require(manifest['complete'],'incomplete roster')
        part='pages_009.parquet'
        file=pin(root/folder/part,pins,manifest['parts'][part])
        rosters[cohort]=only(query(c,'select * from read_parquet(?) where page_id=?',[str(file),pid]),cohort)
    stub=january_stub(pins,pid)
    observations=[]
    for version in (physical,stub):
        month=version['ts'][:7]
        meta=read(P/'earlier'/(month+'.json'),pins,MONTHS[month])
        file=pin(P/'earlier'/(month+'.parquet'),pins,meta['parquet_sha256'])
        event=only(query(c,f'''select {EVENT_COLS},source_month,source_row from read_parquet(?)
              where rev=? and entity='revision' and action='create' ''',[str(file),version['rev']]),month)
        require(key(version)==key(event) and event['source_month']==month,'event fields')
        observations.append(event)
    owner=observations[1]['page_id']
    require(observations[0]['page_id']==owner and owner!=pid,'event attribution changed')
    proof=read(P/'expansion/p342.proof',pins,'6e6ee9d58c2e0df2793192d1b2eb3059f58bfdb68aa1db14907ede2c4467cd0f')
    archive=pin(P/'expansion/p342.tsv.gz',pins,'887eb28fce98d09920aae228595a8eb7a1bf8758fcb93581cd7113fa8438f87a')
    with gzip.open(archive,'rt',encoding='utf8') as f:rows=[line.strip().split('\t') for line in f]
    require(len(rows)==proof['counts']['opening_rows'] and proof['lo']<=owner<=proof['hi'],'archive')
    a=only([r for r in rows if int(r[0])==owner or int(r[1])==stub['rev']],'archived candidate')
    prior=dict(page_id=int(a[0]),rev=int(a[1]),ts=a[2],parent=int(a[3]),nbytes=int(a[4]),quality=a[5],
               digest=a[6],kind=a[7],host=proof['host'],source_job=proof['job'])
    require(prior['page_id']==owner,'archived page')
    match_snapshot(cand,stub,rosters,prior,proof['probe'])
    require(not [e for e in jan if e['ts']>=LATE and (e['page_id'] in (pid,owner) or
                e['rev']==cand['rev'] or (e['ns']==0 and e['title']==cand['title']))],'January changes')
    return dict(result='exact_payload_elsewhere_owner_review',rosters=rosters,january_stub=stub,
                retrospective_events=observations,archive_match=prior,archive_probe=proof['probe'],
                ordered_head=None,owner_review=True,body_evidence=True,
                note='The January snapshot ties the target revision to the original page. A later archive stores the payload under another ID. Neither the transition nor its date is established.')


def diagnose(c):
    pins={}
    pin(Path(__file__).resolve(),pins)
    pin(D/'tail_january.py',pins,'bf47d74fb32217ba68194d9b982894bb400523eb651bfaacf0686851b9e6ae61')
    scope,cand,file=candidates(pins)
    ids=sorted(cand)
    rows=query(c,'''select page_id,rev,ts::varchar as ts,parent,nbytes,quality,digest,kind,ties,
            source_job,host,is_representative from read_parquet(?) where page_id in ? order by page_id,rev''',
            [str(file),ids])
    eventfile=pin(P/'events/2025-01.parquet',pins,JAN)
    titles=[v['title'] for v in cand.values()]
    revs=[v['rev'] for v in rows]+[r['rev'] for r in cand.values()]
    jan=query(c,f'''select {EVENT_COLS},source_row from read_parquet(?)
        where page_id in ? or rev in ? or (ns=0 and title in ?)''',[str(eventfile),ids+[80023338],revs,titles])
    moves=pin(P/'moves27/log.jsonl.gz',pins,'8bb7382be1e34d842e345a607ba3a386623f0b2d2794b9119283c62a3c466b64')
    with gzip.open(moves) as records:
        changes=[r for r in map(json.loads,records) if LATE<=r['at_utc']<OPENING and
                 (r['src'] in titles or r['dst'] in titles)]
    require(not changes,'recheck title movements')
    report=[]
    for x in sorted(scope,key=lambda r:r['page_id']):
        pid=x['page_id']
        group=[r for r in rows if r['page_id']==pid]
        require(only([r for r in group if r['is_representative']],'representative')['source_job']==x['source_job'],'source mismatch')
        original=cand[pid]
        if x['assessment']=='time_tie':
            a,b,observed=check_tie(original,group,jan)
            result=dict(result='unique_terminal_matches_candidate',ordered_head=b['rev'],
                        parent_order=[a['rev'],b['rev']],monthly_events=observed,body_evidence=True,
                        physical_order_reversed=observed[0]['source_row']>observed[1]['source_row'],owner_review=False)
        else:result=cross_page(c,pins,original,group,jan)
        report.append(dict(page_id=pid,rev=original['rev'],assessment=x['assessment'],candidate=original,
                           opening=group,**result))
    return dict(inputs=pins,rows=report,opening_exclusive_utc=OPENING,jan22_to_opening_title_log_matches=len(changes),
                summary=dict(tie_heads=sum(x['ordered_head'] is not None for x in report),
                             reverse_source_order=sum(x.get('physical_order_reversed',False) for x in report),
                             archive_owner_review=sum(x['owner_review'] for x in report)),
                limitations=['Parent edges and the exact event set identify the same-second terminal. Event row positions do not order revisions.',
                    'The archive probe is an existing signed readback. No remote body was re-read in this check.',
                    'A revision hash match does not transfer page identity or certify complete history. No alternate page is substituted.'],
                integrated=False,draw_allowed=False,sample_drawn=False,full_history=False)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--check',action='store_true')
    args=parser.parse_args()
    with duckdb.connect(config={'threads':1,'memory_limit':'450MB','temp_directory':''}) as c:
        report=diagnose(c)
    raw=(json.dumps(report,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode('utf8')
    if args.check:require(OUT.read_bytes()==raw,'evidence changed')
    else:
        with OUT.open('xb') as f:f.write(raw)
    print(report['summary'])

if __name__=='__main__':main()
