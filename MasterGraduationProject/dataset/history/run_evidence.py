"""Launch an append-only CPU audit, or read the original receipt after transport failure."""
MONITORED_ENDS={1044:1332,1332:1908,1908:2484,2484:3108}
LAST_MONITORED_BATCH=max(MONITORED_ENDS.values())
QUEUE_WAIT_SECONDS=48*3600
from land import *
def evidence_source(path,n):
    # Preserve byte-identical versions for all published receipts. Extend only the batch allowlist.
    body=path.read_bytes()
    if n>=324 and path.name=='node_reframe252.py':
        assert n in range(324,LAST_MONITORED_BATCH+1,24)
        gate=b'assert n in (252,276,300) and digest('
        assert body.count(gate)==1
        body=body.replace(gate,f'assert n in (252,276,300,{n}) and digest('.encode())
    return body
def read(p):return json.loads(p.read_bytes())
def run(kind,label,n):
    extensions=('refresh','lineage','activity','ancestry','coverage','unlinked','paircheck','timeline','superseded','adjust','pathcheck','boundaries','causes','split')
    extensions+=('bizsource','bizcheck','globalparents','bizprofile','ownercross','daymatch','bizmore','bizpairs',
                 'febversions','febdays','febreplay','febaudit','queuehistory','queueaudit','windowcalc','windowaudit','tipaudit')
    extensions+=('lifecross','relations','relationaudit','logowners','mergeaudit','routegaps','gapowners','revtransfer','gapstrict','ownerreview','gapreview')
    extensions+=('audience','ownertrace','missingtrace','gapfollow','blockaudit','gapcheck')
    assert kind in ('bands','disputes','december','heat','robust','held','scope','window72','anchor72','residual','extension','tied','reconcile','unresolved','terminal','dailyslice','guard','aligned','strata','ownership','incident','countercheck','closeout','reframe','compareframe','checkrange','adjudicate','integrate','postaudit','exposure','bridgegap','checkgap','childguard','childcheck','blindspots','guarddelta','queues','creationaudit','chainaudit','longtrace','followchain','exclusion','horizon','parentaudit','horizoncheck','spacenames','archivelinks',*extensions) and label.isalnum() and n>0
    path=D/('node_'+kind+'.py')
    if n>=204 and kind in ('ancestry','lineage'):path=D/('node_'+kind+'204.py')
    if n>=252 and kind=='reframe':path=D/'node_reframe252.py'
    if n==132 and kind in ('lineage','unlinked','paircheck','adjust'):path=D/('node_'+kind+'132.py')
    if kind=='window72' and n==15:path=D/'node_window72_first.py'
    if kind=='reconcile' and n==76:path=D/'node_reconcile76.py'
    body=evidence_source(path,n)
    args=dict(label=label,n=n,population=read(R/'openingHistory01.json')['report']['sha256'],
        events=read(R/'bridge_events.json')['sha256'],script=hashlib.sha256(body).hexdigest())
    if kind in ('revtransfer','gapstrict'):
        assert n==588
        gaps=read(R/'gapowners588.json')['report']
        args.update(gaps=gaps['sha256'],base=gaps['inputs']['base'],groups=gaps['inputs']['groups'],
            frame588=gaps['inputs']['frame588'],xml612=read(R/'mergeaudit612.json')['report']['inputs']['new'])
    if kind=='gapowners':
        assert n==588
        route=read(R/'routegaps588.json')['report']
        indices=read(R/'index_gaps588.json')
        assert indices['routegaps']==route['sha256'] and not any(x['found'] for x in indices['hosts'].values())
        source=read(R/'queuehistory564.json')['report']['inputs']
        args.update(base=source['base'],groups=source['groups'],expected=indices['expected'],
            probe_sha=indices['probes_sha256'],fixed_table=route['sha256'],
            frame588=route['inputs']['provisional'],schedule=route['inputs']['inventory'],
            route_intervals=[x[:2] for x in route['inputs']['intervals'] if x[2]=='integrated'],
            split_ids=route['inputs']['pieces'])
    if kind=='routegaps':
        assert n in range(588,LAST_MONITORED_BATCH+1,24)
        cat=read(R/f'catalog_xml{n}_months18.json')
        current=read(R/f'review_status{n}.json')
        schedule={x['file']:('legacy' if x['storage']=='sqlite+zlib' else 'integrated') for x in cat['routes']}
        end=next(stop for stop in (756,900,1044,*MONITORED_ENDS.values()) if n<=stop)
        for first in range(n+1,end+1,24):
            for x in read(R/f'ranges_{first}_{first+23}.json'):
                assert x['file'] not in schedule
                schedule[x['file']]='through612' if first==589 else f'through{end}'
        assert len(schedule)==end+2
        pieces=cat['revision_pieces_pending']
        ranges=[]
        inv=R/'annual_archive_routes.csv'
        assert sha(inv)==read(R/'route_coverage540.json')['inventory_sha256']
        for row in rows(inv):
            if row['kind']!='range':continue
            lo,hi=int(row['start_page']),int(row['end_page'])
            key=schedule.pop(row['file'],None)
            if key is None:key='overlap_piece' if any(lo<=p<=hi for p in pieces) else 'unscheduled'
            ranges.append((lo,hi,key))
        ranges.sort()
        assert not schedule and all(a[1]<b[0] for a,b in zip(ranges,ranges[1:]))
        args.update(cohort=read(R/f'lifecross{n}.json')['report']['tables']['flags'],
            provisional=current['combined_sha256'],fixed_count=current['fixed_2348']['unresolved'],
            pending_count=current['bodies']['not_covered'],inventory=sha(inv),pieces=pieces,
            intervals=[list(x) for x in ranges])
    if kind in ('ownerreview','gapreview'):
        assert n in range(588,LAST_MONITORED_BATCH+1,24)
        gs=read(R/'gapstrict588.json')['report']
        transfer=read(R/'revtransfer588.json')['report']
        args.update(audit_rows=gs['sha256'],problem=transfer['sha256'],
            comparison=transfer['inputs']['xml612'],frame=read(R/f'review_status{n}.json')['combined_sha256'],
            todo=read(R/f'review_status{n}.json')['todo_sha256'])
    if kind=='mergeaudit':
        assert n in range(612,LAST_MONITORED_BATCH+1,24)
        before,after=(read(R/f'xml{i}_months18.json') for i in (n-24,n))
        assert len(read(R/f'xml{n}_months18_storage.json'))==3
        assert before['months']==after['months']==18
        pieces=[read(P/'expansion'/f'p{i}.proof') for i in range(n-23,n+1)]
        args.update(old=before['opening_sha256'],new=after['opening_sha256'],
            frame=read(R/'prefix_018.json')['frame_sha256'],
            sizes=[before['opening_ids'],after['opening_ids'],after['counts']['opening_rows']],
            pieces=[[v['job'],v['lo'],v['hi'],v['counts']['opening_rows']] for v in pieces])
    if kind=='gapcheck':
        assert n==636
        owner=read(R/'ownertrace612.json')['report']
        follow=read(R/'gapfollow636.json')['report']
        args.update(proof=read(R/'blockaudit636.json')['report']['sha256'],
                    posts=owner['tables']['after_cutoff'],evidence=owner['tables']['evidence'],
                    anchors=read(R/'missingtrace612.json')['report']['tables']['owner_checks'],
                    latest=follow['tables'],months=follow['inputs']['months'],
                    queue=read(R/'gapreview636.json')['report']['tables']['unified'])
    if kind=='blockaudit':
        assert n==636
        proof=read(R/'janblocks612.json')
        assert proof['script']==sha(D/'trace_january_blocks.py') and proof['verified']==52
        assert proof['targets']==sha(R/'ownertrace612.json')
        trace=read(R/'ownertrace612.json')['report']
        args.update(blocks=proof['details'],evidence=trace['tables']['evidence'],
             base=trace['inputs']['base'],groups=trace['inputs']['groups'],
             ops=trace['inputs']['ops'],frame=read(R/'review_status636.json')['combined_sha256'])
    if kind=='gapfollow':
        assert n==636
        probes=read(R/'index_gaps636.json')
        assert probes['routegaps']==read(R/'routegaps636.json')['report']['sha256']
        assert probes['script']==sha(D/'inspect_index_gaps.py')
        assert probes['expected']['fixed']==916 and not any(h['found'] for h in probes['hosts'].values())
        trace=read(R/'missingtrace612.json')['report']
        args.update(root_trace=trace['tables'],ops=trace['inputs']['ops'],routed=probes['routegaps'],
            base=trace['inputs']['base'],groups=trace['inputs']['groups'],
            ledger=trace['inputs']['selected'],index_digest=sha(R/'index_gaps636.json'),
            months=read(R/'lifecross636.json')['report']['inputs']['months'])
    if kind=='missingtrace':
        assert n==612
        probes=read(R/'index_gaps612.json')
        assert probes['routegaps']==read(R/'routegaps612.json')['report']['sha256']
        assert probes['expected']['fixed']==914 and not any(h['found'] for h in probes['hosts'].values())
        assert probes['script']==sha(D/'inspect_index_gaps.py')
        q=read(R/'queuehistory564.json')['report']
        args.update(probes=sha(R/'index_gaps612.json'),routed=probes['routegaps'],expected=probes['history_fixed'],
            selected=q['tables']['selected']['sha256'],ops=read(R/'moves27.json')['sha256'],
            base=q['inputs']['base'],groups=q['inputs']['groups'],files=read(R/'snapshot_storage.json')['files'],
            earlier=read(R/'routegaps588.json')['report']['sha256'],owner52=read(R/'revtransfer588.json')['report']['sha256'])
    if kind=='ownertrace':
        assert n==612
        v=read(R/'revtransfer588.json')['report']
        args.update(problem=v['sha256'], frame588=v['inputs']['frame588'],base=v['inputs']['base'],
            groups=v['inputs']['groups'],rosters={k:sha(R/k/'roster_verified.json') for k in ('dec01','jan23')},
            feb=sha(R/'roster_verified.json'),ops=read(R/'moves27.json')['sha256'],files=read(R/'snapshot_storage.json')['files'])
    if kind in ('relations','relationaudit','audience'):
        assert n==(612 if kind=='audience' else 588)
        check=read(R/'bizcheck420.json')['report']
        args.update(facts=read(R/'bizsource420.json')['report']['tables'],
            snapshot_frame=read(R/f'review_status{n}.json')['combined_sha256'],
            cases=[v['parameters'] for v in check['cases']],
            leaders=[v['ranked_ids'] for v in check['cases']])
        if kind=='relationaudit':
            args.update(relation_rows=read(R/'relations588.json')['report']['cases'])
    if kind=='logowners':
        assert n in range(588,LAST_MONITORED_BATCH+1,24)
        lc=read(R/f'lifecross{n}.json')['report']
        args.update(tables=lc['tables'],ops=lc['inputs']['ops'],months=lc['inputs']['months'],
            matched_counts=lc['operations'])
    if kind=='lifecross':
        assert n in range(588,LAST_MONITORED_BATCH+1,24)
        cur=read(R/f'exclusion{n}.json')['report']
        prior=read(R/f'exclusion{n-24}.json')['report']
        source=read(R/'queuehistory564.json')['report']
        args.update(safe=cur['reviewed_safe_sha256'],prior_safe=prior['reviewed_safe_sha256'],
            fixed_counts=cur['fixed'],held72=cur['inputs']['held'],archive=cur['inputs']['current'],
            queue=cur['todo_safe_sha256'],previous=prior['todo_safe_sha256'],
            ledger=source['tables']['selected']['sha256'],ops=read(R/'moves27.json')['sha256'],
            months={k:source['inputs']['base'][k] for k in ('2024-12','2025-01')})
    if kind=='tipaudit':
        assert n==564
        audit=read(R/'queueaudit564.json')['report']
        args.update(classified=audit['sha256'],selected=audit['inputs']['facts564']['selected']['sha256'],
            held72=audit['inputs']['held72'],reasons=read(R/'bridgegap564.json')['report']['decisions_sha256'],
            frame564=audit['inputs']['frame564'])
    if kind in ('queuehistory','queueaudit'):
        assert n==564
        before=read(R/'exclusion540.json')['report']
        cur=read(R/'exclusion564.json')['report']
        pins=read(R/'archivelinks72.json')['report']['inputs']
        args.update(todo=cur['todo_safe_sha256'],prior_todo=before['todo_safe_sha256'],
            reviewed_safe=cur['reviewed_safe_sha256'],queue_detail=cur['inputs']['queue'],
            xml564=cur['inputs']['current'],held72=cur['inputs']['held'],
            frame564=cur['inputs']['combined'],base=pins['base'],groups=pins['groups'])
        if kind=='queueaudit':
            args.update(facts564=read(R/'queuehistory564.json')['report']['tables'])
    if kind in ('windowcalc','windowaudit'):
        assert n==564
        prev=read(R/'febreplay540.json')['report']
        args.update(facts=prev['inputs']['facts'],versions=prev['inputs']['versions'],
            outputs=prev['tables'],cases=prev['inputs']['cases'],days=prev['inputs']['days'],
            frame564=read(R/'review_status564.json')['combined_sha256'])
        if kind=='windowaudit':
            args.update(ledger=read(R/'windowcalc564.json')['report']['ledger'])
    if kind=='febaudit':
        assert n==540
        prev=read(R/'febreplay540.json')['report']
        args.update(facts=prev['inputs']['facts'],versions=prev['inputs']['versions'],
            outputs=prev['tables'],summary=prev['summary'],days=prev['inputs']['days'])
    if kind in ('febversions','febdays','febreplay'):
        assert n==540
        prior=read(R/'bizsource420.json')['report']
        args.update(frame=read(R/'review_status540.json')['combined_sha256'],facts=prior['tables'],
            feb=read(P/'logs/gpu04_events_2025-02.json')['hashes']['phase2_20261225/partitions/events/2025-02.parquet'],
            jan=prior['inputs']['january'])
        if kind=='febversions':
            args.update(shard=prior['inputs']['shard'],codec=prior['inputs']['codec'])
        if kind=='febdays':
            days={}
            for row in rows(T/'results/calendar.csv'):
                key=row['day_utc'].replace('-','')
                if not '20250117'<=key<='20250226':continue
                m=read(P/'views'/(key+'.json'))
                rec=read(P/'logs'/('gpu04_daily_'+key+'.json'))
                assert rec['host']=='gpu04' and m['ready']==row['view_assumed_release_utc'] and m['input']==row['view_file']
                assert rec['hashes']['phase2_20261225/partitions/views/'+key+'.json']==sha(P/'views'/(key+'.json'))
                days[key]=dict(ready=m['ready'],manifest=rec['manifest'],rows=m['rows'],visits=m['visits'],
                    sha256=rec['hashes']['phase2_20261225/partitions/views/'+key+'.parquet'])
            assert len(days)==41
            args.update(days=days)
        if kind=='febreplay':
            reference=read(R/'bizcheck420.json')['report']
            args.update(versions=read(R/'febversions540.json')['report']['sha256'],
                days=read(R/'febdays540.json')['report']['tables'],
                cases=[v['parameters'] for v in reference['cases']],
                initial=[v['outputs'] for v in reference['cases']],hashes=reference['query_sha256'])
    if kind=='bizsource':
        assert n==420
        ref=read(R/'review_status420.json')
        days=read(R/'prior_storage.json')['days']
        args.update(frame=ref['combined_sha256'],shard=read(P/'expansion/p325.done')['ack']['hashes'],
            january=read(R/'history289_events.json')['already_on_host']['2025-01'],
            daily={k:days[k]['manifest'] for k in [f'202501{i}' for i in range(17,31)]},
            codec=sha(D/'pack_history.py'))
    if kind in ('bizcheck','bizprofile'):
        assert n==420
        args.update(facts=read(R/'bizsource420.json')['report']['tables'])
    if kind=='bizprofile':
        args.update(frame=read(R/'review_status420.json')['combined_sha256'],
            january=read(R/'history289_events.json')['already_on_host']['2025-01'],
            cases=[v['parameters'] for v in read(R/'bizcheck420.json')['report']['cases']],
            query_hash=read(R/'bizcheck420.json')['report']['query_sha256'])
    if kind in ('daymatch','bizmore'):
        assert n==420
        src=read(R/'bizsource420.json')['report']
        args.update(facts=src['tables'],daily=src['daily'],january=src['inputs']['january'])
        if kind=='bizmore':
            args.update(grid=read(R/'daymatch420.json')['report']['sha256'],
                revised=read(R/'review_status444.json')['combined_sha256'],
                prior_leaders=[v['ranked_ids'] for v in read(R/'bizcheck420.json')['report']['cases']],
                cases=[v['parameters'] for v in read(R/'bizcheck420.json')['report']['cases']])
    if kind=='bizpairs':
        assert n==420
        src=read(R/'bizsource420.json')['report']
        args.update(shard=src['inputs']['shard'],codec=src['inputs']['codec'],
                    size=read(R/'bizmore420.json')['report']['sha256'],
                    cases=[v['parameters'] for v in read(R/'bizcheck420.json')['report']['cases']])
    if kind=='ownercross':
        args.update(lookup=read(R/'globalparents420.json')['report']['sha256'],
            link=read(R/'parentaudit324.json')['report']['sha256'])
    if kind in ('globalparents','ownercross'):
        assert n==420
        prior=read(R/'archivelinks72.json')['report']
        assert prior['complete'] and prior['months']==289
        args.update(traced=prior['traced_sha256'],base=prior['inputs']['base'],groups=prior['inputs']['groups'],
                    safe=read(R/'exclusion420.json')['report']['reviewed_safe_sha256'])
    if kind=='archivelinks':
        assert n in (3,6,12,24,36,48,60,72)
        source=read(R/'history289_events_progress.json')
        assert len(source['groups'])>=n
        args.update(groups=[g['manifest'] for g in source['groups'][:n]],base=source['already_on_host'],
            parents=read(R/'parentaudit324.json')['report']['sha256'],
            decisions=read(R/'bridgegap252.json')['report']['decisions_sha256'],
            initial=read(R/'exclusion324.json')['report']['reviewed_safe_sha256'],
            chains=read(R/'chainaudit252.json')['report']['sha256'])
    if kind=='spacenames':
        assert n==324
        args.update(queue=read(R/'exclusion324.json')['report']['reviewed_safe_sha256'],
            held=read(R/'bridgegap324.json')['report']['inputs']['held'],
            log=read(R/'bridgegap324.json')['report']['inputs']['log'],
            jan=read(R/'jan23/roster_source.json')['sha256'],dec=read(R/'dec01/roster_source.json')['sha256'])
    if kind=='horizoncheck':
        assert n==324
        v=read(R/'horizon324.json')['report']
        args.update({k:v['inputs'][k] for k in ['combined','todo','source']})
        args.update(gaps=v['missing_review_sha256'],exceptions=v['exceptions_sha256'],
            jan=sha(R/'jan23/roster_verified.json'),dec=sha(R/'dec01/roster_verified.json'),
            log=read(R/'bridgegap324.json')['report']['inputs']['log'])
    if kind in ('horizon','parentaudit'):
        assert n==324
        v=read(R/'review_status324.json')
        args.update(combined=v['combined_sha256'],todo=v['todo_sha256'],
            held=read(R/'exclusion324.json')['report']['reviewed_safe_sha256'],
            source=read(R/'xml324_months18.json')['opening_sha256'])
        if kind=='horizon':
            history=read(R/'history289_latest.json')
            assert history['complete'] and history['months']==289
            args.update(groups=[g['manifest'] for g in history['groups']],total=read(R/'latest_progress.json')['ids'],
              meta=sha(R/'latest_progress.json'),stubs=read(R/'snapshot_storage.json')['files'])
        else:
            args.update(parents=read(R/'longtrace252.json')['report']['sha256'],
              months=read(R/'parent_months252.json'),manifest=read(P/'logs/gpu04_parent_months252.json')['manifest'],
              chains=read(R/'chainaudit252.json')['report']['sha256'])
    if kind=='exclusion':
        assert n in range(276,LAST_MONITORED_BATCH+1,24)
        v=read(R/f'childguard{n}.json')['report']
        g=read(R/f'bridgegap{n}.json')['report']
        args.update(final=v['reviewed_sha256'],combined=v['combined_sha256'],fixed=g['inputs']['fixed'],
            queue=read(R/f'queues{n}.json')['report']['sha256'],held=g['inputs']['held'],
            previous=read(R/'childguard252.json')['report']['reviewed_sha256'],
            current=g['inputs']['current'],decisions=read(R/f'integrate{n}.json')['report']['decisions_sha256'])
    if kind=='followchain':
        assert n in range(276,LAST_MONITORED_BATCH+1,24)
        args.update(chain=read(R/'chainaudit252.json')['report']['sha256'],
            creation=read(R/'creationaudit252.json')['report']['sha256'],
            prior=read(R/'childguard252.json')['report']['combined_sha256'],
            before=read(R/'xml252_months18.json')['opening_sha256'],
            current=read(R/f'xml{n}_months18.json')['opening_sha256'])
    if kind=='longtrace':
        assert n==252
        base=read(R/'bridgegap252.json')['report']['inputs']
        args.update(chain=read(R/'chainaudit252.json')['report']['sha256'],
            **{k:base[k] for k in ('actions','earlier','held')})
    if kind in ('creationaudit','chainaudit'):
        assert n==252
        g=read(R/'bridgegap252.json')['report']
        args.update(queue=read(R/'childguard252.json')['report']['held_all_sha256'],decisions=g['decisions_sha256'])
        args.update({k:g['inputs'][k] for k in ('held','history','current','log','fixed')})
        if kind=='creationaudit':
            args.update(meta=sha(R/'january_create.json'),raw=read(R/'january_create.json')['sha256'],
                combined=read(R/'childguard252.json')['report']['combined_sha256'])
    if kind=='queues':
        v=read(R/f'childguard{n}.json')['report']
        args.update(queue=v['held_all_sha256'],combined=v['combined_sha256'],
            checks=read(R/f'refresh{n}.json')['report']['checks'],owners=read(R/'ownership108.json')['report']['sha256'],
            delta=read(R/f'guarddelta{n}.json')['report']['sha256'],current=read(R/f'xml{n}_months18.json')['opening_sha256'],
            fixed=read(R/'integrate228.json')['report']['reviewed_sha256'])
    if kind=='guarddelta':
        assert n in range(252,LAST_MONITORED_BATCH+1,24)
        for batch in (n-24,n):
            g=read(R/f'childguard{batch}.json')['report']
            args[str(batch)]={k:g[k+'_sha256'] for k in ('combined','held_all','reviewed')}
        args.update(fixed=read(R/'integrate228.json')['report']['reviewed_sha256'],
            current=read(R/f'xml{n}_months18.json')['opening_sha256'])
    if kind=='blindspots':
        g=read(R/f'bridgegap{n}.json')['report']
        v=read(R/f'childguard{n}.json')['report']
        args.update(queue=v['held_all_sha256'],guard=v['combined_sha256'],decisions=g['decisions_sha256'],
            reviewed=v['reviewed_sha256'],fixed=g['inputs']['fixed'],post=read(R/f'checkgap{n}.json')['report']['sha256'])
        args.update({k:g['inputs'][k] for k in ('subset','held','history')})
    if kind in ('childguard','childcheck'):
        g=read(R/f'bridgegap{n}.json')['report']
        args.update(combined=g['combined_sha256'],reviewed=g['reviewed_sha256'],
            decisions=g['decisions_sha256'],fixed=g['inputs']['fixed'],design=g['inputs']['design'])
        if kind=='childcheck':
            v=read(R/f'childguard{n}.json')['report']
            args.update(blocked=v['blocked_sha256'],final=v['combined_sha256'],
                comparison=read(R/f'checkgap{n}.json')['report']['sha256'],feb=sha(R/'roster_verified.json'))
    if kind in ('bridgegap','checkgap'):
        assert n in range(228,LAST_MONITORED_BATCH+1,24)
        if kind=='bridgegap':
            prior=read(R/f'integrate{n}.json')['report']
            score=read(R/f'exposure{n}.json')['report']
            args.update(combined=score['combined_sha256'],reviewed=prior['reviewed_sha256'],
                source=prior['decisions_sha256'],fixed=read(R/'integrate228.json')['report']['reviewed_sha256'],
                history=read(R/'incident156.json')['report']['sha256'],
                jan=sha(R/'jan23/roster_verified.json'),meta=sha(R/'jan_stubs_projection.json'),
                files=read(R/'snapshot_storage.json')['files'],flags=read(R/'ownership108.json')['report']['sha256'],
                current=read(R/f'xml{n}_months18.json')['opening_sha256'],priority=read(R/'priority_evidence.json'))
            args.update({k:prior['inputs'][k] for k in ('subset','held','log','actions','design')})
            args['earlier']=read(R/'held_extra.json')['sha256']
        else:
            obj=read(R/f'bridgegap{n}.json')['report']
            args.update(final=obj['reviewed_sha256'],verdicts=obj['decisions_sha256'],feb=sha(R/'roster_verified.json'))
    if kind in ('adjudicate','integrate','postaudit','exposure'):
        assert n in range(204,LAST_MONITORED_BATCH+1,24)
        z=read(R/f'reframe{n}.json')['report']
        args.update(reviewed=z['reviewed_sha256'],combined=z['combined_sha256'],
            fixed=read(R/'reframe180.json')['report']['detail_sha256'],
            held=z['inputs']['held'],subset=z['inputs']['subset'],design=z['inputs']['design'])
        if kind=='adjudicate':
            ties=read(R/f'ties{n}_sources.json')
            args.update(priority=z['inputs']['priority'],log=z['inputs']['log'],
                current=read(R/f'xml{n}_months18.json')['opening_sha256'],
                actions=z['inputs']['actions'],earlier=read(R/'held_extra.json')['sha256'],
                raw=ties['raw_sha256'],pin=sha(R/f'ties{n}_sources.json'),
                meta=sha(R/'jan_stubs_projection.json'),flags=read(R/'ownership108.json')['report']['sha256'])
        else:
            args.update(audit=read(R/f'adjudicate{n}.json')['report']['sha256'])
        if kind=='integrate':
            args.update(actions=z['inputs']['actions'],log=z['inputs']['log'])
        if kind=='exposure':
            obj=read(R/f'integrate{n}.json')['report']
            args.update(prelim=obj['combined_sha256'],extra=obj['additions_sha256'],
                decisions=obj['decisions_sha256'],final=obj['reviewed_sha256'])
        if kind=='postaudit':
            obj=read(R/f'integrate{n}.json')['report']
            args.update(final=obj['reviewed_sha256'],verdicts=obj['decisions_sha256'],feb=sha(R/'roster_verified.json'))
    if kind in ('incident','countercheck','closeout'):
        assert n==156
        fixed=read(R/'adjust156.json')['report']
        args.update(reviewed=fixed['reviewed_sha256'],combined=fixed['combined_sha256'],
            held=read(R/'heldIdentity72.json')['report']['sha256'])
        if kind=='incident':
            args.update(log=read(R/'moves27.json')['sha256'],events=read(R/'bridge_events.json')['sha256'],
                files=read(R/'snapshot_storage.json')['files'],
                actions=read(R/'dispute_actions.json')['sha256'],earlier=read(R/'held_extra.json')['sha256'])
        else:args['incident']=read(R/'incident156.json')['report']['sha256']
        if kind=='countercheck':
            args.update(feb=sha(R/'roster_verified.json'),closeout=read(R/'closeout156.json')['report']['sha256'])
        if kind=='closeout':
            import gzip
            from body_checkpoint import verify,home
            source=verify(166)
            with gzip.open(home/'p166.tsv.gz','rt') as f:
                tied=[s.rstrip('\n').split('\t') for s in f if s.startswith('4289456\t')]
            assert len(tied)==2
            args.update(tied=tied,tie_source=source['sha256'],tie_projection=sha(home/'p166.tsv.gz'),
                log=read(R/'moves27.json')['sha256'],aligned=read(R/'aligned108.json')['report']['sha256'],
                strata=read(R/'strata108.json')['report']['sha256'],flags=read(R/'ownership108.json')['report']['sha256'],
                xml=read(R/'xml180_months18.json')['opening_sha256'],
                subset=read(R/'deltaDaily60.json')['report']['sha256'],
                reviewed180=read(R/'adjust180.json')['report']['reviewed_sha256'],
                combined180=read(R/'adjust180.json')['report']['combined_sha256'],
                priority=read(R/'priority_evidence.json'))
    if kind=='checkrange':
        assert n==180
        s=read(R/'reframe180.json')['report']
        args.update(feb=sha(R/'roster_verified.json'),tests=s['tests_sha256'],combined=s['combined_sha256'],
            old=s['inputs']['combined'])
    if kind in ('reframe','compareframe'):
        assert n in range(180,LAST_MONITORED_BATCH+1,24)
        closed=read(R/'closeout156.json')['report']
        args.update(closeout=closed['sha256'],changes=closed['changes_sha256'],
            prior_review=closed['reviewed_sha256'],design=read(R/'sampling_design.json'))
        if kind=='reframe':
            base=read(R/f'adjust{n}.json')['report']
            if n>=252:args['current']=read(R/f'xml{n}_months18.json')['opening_sha256']
            args.update({k:closed['inputs'][k] for k in ('held','priority','strata','aligned','subset','log')})
            args.update(combined=base['combined_sha256'],reviewed=base['reviewed_sha256'],
                actions=read(R/'dispute_actions.json')['sha256'])
        else:
            frame=read(R/f'reframe{n}.json')['report']
            args.update(feb=sha(R/'roster_verified.json'),final=frame['reviewed_sha256'],detail=frame['detail_sha256'])
    if kind in extensions and kind not in ('mergeaudit','ownerreview','gapreview'):
        base=read(R/'ownership108.json')['report']
        args.update({k:base['inputs'][k] for k in ('aligned','review','xml','strata')})
        args.update(flags=base['sha256'],current=read(R/f'xml{n}_months18.json')['opening_sha256'],
            held=read(R/'heldIdentity72.json')['report']['sha256'],guard=read(R/'guard108.json')['report']['sha256'])
        if kind!='refresh':
            args['updated']=read(R/f'refresh{n}.json')['report']['sha256']
        if kind=='ancestry':args['rosters']={k:sha(R/k/'roster_verified.json') for k in ('dec01','jan23')}
        if kind=='lineage':
            portion=16 if label.endswith('Preview') else 27
            tag='jan_stubs_preview16' if portion==16 else 'jan_stubs_projection'
            assert (P/'logs'/('gpu04_'+tag+'.json')).is_file()
            args.update(stub=sha(R/(tag+'.json')),parts=portion,ancestry=read(R/f'ancestry{n}.json')['report']['sha256'],
                        revised_review=read(R/f'refresh{n}.json')['report']['review_hash'])
        if kind=='activity':args['daily']=read(R/'scopeWindow60.json')['report']['day_hashes']
        if kind=='unlinked':args['revised_review']=read(R/f'refresh{n}.json')['report']['review_hash']
        if kind in ('paircheck','timeline','superseded','adjust'):
            args.update(ancestry=read(R/f'ancestry{n}.json')['report']['sha256'],
                meta=sha(R/'jan_stubs_projection.json'),dated=read(R/f'lineage{n}.json')['report']['dated_sha256'],
                rosters={k:sha(R/k/'roster_verified.json') for k in ('dec01','jan23')},
                log=read(R/'moves27.json')['sha256'],revised_review=read(R/f'refresh{n}.json')['report']['review_hash'])
        if kind=='paircheck':
            args.update(holder=sha(P/'jan_all/holders.json'),prefix=read(R/'prefix_018.json')['frame_sha256'],
                priority=read(R/f'unlinked{n}.json')['report']['sha256'])
        if kind=='superseded':
            snap=read(R/'snapshot_storage.json')
            assert snap['verified']==27
            args.update(files=snap['files'],main=snap['main'],prefix=read(R/'prefix_018.json')['frame_sha256'],
                        older=read(R/'age_inputs.json')['sha256'],timeline=read(R/f'timeline{n}.json')['report']['moved_sha256'])
        if kind=='adjust':
            if n>=156:
                import gzip
                from body_checkpoint import verify,home
                args['ties']={}
                for i,pid in [(146,17601823),(151,43016483)]:
                    m=verify(i)
                    f=home/(m['job']+'.tsv.gz')
                    assert m['lo']<=pid<=m['hi']
                    with gzip.open(f,'rt',encoding='utf8') as stream:
                        entries=[s.rstrip('\n').split('\t') for s in stream if s.startswith(str(pid)+'\t')]
                    assert len(entries)==2
                    args['ties'][str(pid)]=dict(file=m['job'],sha256=sha(f),entries=entries)
            args.update(pair=read(R/f'paircheck{n}.json')['report']['sha256'],
                changed=read(R/f'superseded{n}.json')['report']['sha256'],timeline=read(R/f'timeline{n}.json')['report']['moved_sha256'],
                subset=read(R/'deltaDaily60.json')['report']['sha256'],files=read(R/'snapshot_storage.json')['files'],
                design=read(R/'sampling_design.json'))
        if kind in ('pathcheck','boundaries','causes'):
            args.update(combined=read(R/f'adjust{n}.json')['report']['combined_sha256'],
                changed=read(R/f'superseded{n}.json')['report']['sha256'])
        if kind=='boundaries':
            args.update(trace=read(R/f'pathcheck{n}.json')['report']['sha256'],
                jan=sha(R/'jan23/roster_verified.json'),log=read(R/'moves27.json')['sha256'])
        if kind=='causes':
            args.update(boundary=read(R/f'boundaries{n}.json')['report']['sha256'],log=read(R/'moves27.json')['sha256'])
        if kind=='split':
            args.update(combined=read(R/f'adjust{n}.json')['report']['combined_sha256'],
                causes=read(R/f'causes{n}.json')['report']['sha256'],
                slice=read(R/'deltaDaily60.json')['report']['sha256'],
                daily=read(R/'scopeWindow60.json')['report']['day_hashes'])
        if kind=='coverage':
            tag=f'lineage{n}'+('Preview' if label.endswith('Preview') else '')
            a=read(R/(tag+'.json'))['report']
            assert a['inputs']['updated']==args['updated']
            args.update(design=read(R/'sampling_design.json'),dated=a['dated_sha256'],tag=tag)
    if kind=='ownership':
        args.update(aligned=read(R/'aligned108.json')['report']['sha256'],strata=read(R/'strata108.json')['report']['sha256'],
             xml=read(R/'xml108_months18.json')['opening_sha256'],review=read(R/'aligned108.json')['report']['review_hash'])
    if kind=='strata':
        args.update(aligned=read(R/'aligned108.json')['report']['sha256'],prefix=read(R/'prefix_018.json')['frame_sha256'],
             xml=read(R/'xml108_months18.json')['opening_sha256'],older=read(R/'age_inputs.json')['sha256'],
             pins=sha(R/'age_inputs.json'),design=read(R/'sampling_design.json'))
    if kind in ('dailyslice','guard','aligned'):
        t=read(R/'terminal108.json')['report']
        args.update(held=read(R/'heldIdentity72.json')['report']['sha256'],
            scope=read(R/'scope72.json')['report']['sha256'],review=t['sha256'],delta=t['delta'],
            residual=read(R/'residual72.json')['report']['sha256'],xml=read(R/'xml108_months18.json')['opening_sha256'])
        if kind=='dailyslice':
            v=read(R/'scopeDays72.json')
            assert v['ready_for_aggregation'] and not v['pending']
            args['days']={k:r['source'] for k,r in sorted(v['days'].items())}
        if kind=='guard':
            args.update(log=read(R/'moves27.json')['sha256'],logmeta=sha(R/'moves27.json'),
                resolver=sha(D/'guard_rules.py'))
        if kind=='aligned':
            args.update(ruled=read(R/'guard108.json')['report']['sha256'],
                subset=read(R/'deltaDaily60.json')['report']['sha256'],
                previous=read(R/'scopeWindow60.json')['report']['sha256'])
    if kind=='tied':
        import gzip
        from body_checkpoint import verify,home
        args.update(held=read(R/'heldIdentity72.json')['report']['sha256'],
            extension=read(R/'extension76.json')['report']['sha256'],xml={})
        for i,pid in [(4,715545),(31,42539546),(74,17529579)]:
            m=verify(i)
            f=home/(m['job']+'.tsv.gz')
            assert m['lo']<=pid<=m['hi']
            with gzip.open(f,'rt',encoding='utf8') as stream:
                entries=[s.strip().split('\t') for s in stream if s.startswith(str(pid)+'\t')]
            assert len(entries)==2
            args['xml'][str(pid)]=dict(file=m['job'],sha256=sha(f),entries=entries)
    if kind=='terminal':
        review=read(R/f'review{n}.json')['report']
        args.update(review=review['sha256'],delta=review['delta'],held=review['inputs']['held'],
            source=read(R/f'extension{n}_input.json'),scope=review['inputs']['scope'])
    if kind=='unresolved':
        trial=read(R/'scopeDays15Trial.json')['report']
        args.update(review=read(R/'review76.json')['report']['sha256'],
            residual=read(R/'residual72.json')['report']['sha256'],
            days={k:read(R/'scopeDays72.json')['days'][k]['source'] for k in trial['days']})
    if kind=='reconcile':
        args.update(scope=read(R/'scope72.json')['report']['sha256'],
             held=read(R/'heldIdentity72.json')['report']['sha256'],
             ties=sha(R/'tied76.json'),resolved=read(R/'tied76.json')['report']['resolved'],
             extension=read(R/f'extension{n}.json')['report']['sha256'])
    if kind=='extension':
        args.update(scope=read(R/'scope72.json')['report']['sha256'],
                    held=read(R/'heldIdentity72.json')['report']['sha256'],
                    source=read(R/f'extension{n}_input.json'),
                    body=read(R/'xml72_months18.json')['opening_sha256'])
    if kind=='residual':
        args.update(scope=read(R/'scope72.json')['report']['sha256'],
                    anchor=read(R/'openingAnchor72.json')['report']['sha256'],
                    held=read(R/'heldIdentity72.json')['report']['sha256'],
                    scores=read(R/'scopeDays15Trial.json')['report']['sha256'])
    if kind in ('held','scope'):
        args.update(ledger=read(R/'openingDisputes68.json')['report']['sha256'],
            body=read(R/'xml72_months18.json')['opening_sha256'],
            matched=read(R/'bodyMatch72.json')['report']['matched_sha256'],
            projection=read(R/'held_december.json')['sha256'],
            december=sha(R/'dec01/roster_verified.json'))
    if kind=='held':
        args.update(resolver=sha(D/'held_chain.py'),earlier=read(R/'held_extra.json')['sha256'],
                    actions=read(R/'dispute_actions.json')['sha256'])
    if kind=='scope':
        args.update(held=read(R/'heldIdentity72.json')['report']['sha256'],
                    actions=read(R/'dispute_actions.json')['sha256'])
    if kind in ('window72','anchor72'):
        args.update(scope=read(R/'scope72.json')['report']['sha256'],
            december=sha(R/'dec01/roster_verified.json'),projection=read(R/'held_december.json')['sha256'])
        if kind=='anchor72':
            stored=read(R/'dec01/roster_storage.json')
            assert stored['verified']==stored['groups']
            args['held']=read(R/'heldIdentity72.json')['report']['sha256']
        elif n==60:
            stored=read(R/'dec01/roster_storage.json')
            assert stored['verified']==stored['groups'] and read(R/'scopeDays72.json')['ready_for_aggregation']
            args['anchor']=read(R/'openingAnchor72.json')['report']['sha256']
    if kind=='robust':
        args['heat']=read(R/f'revisedHeat{n:02}_checked.json')['heat_sha256']
        if n==60:args['anchor']=read(R/'decemberIdentity.json')['report']['sha256']
    if kind=='disputes':
        args.update(last=read(R/'dispute_source.json')['sha256'],actions=read(R/'dispute_actions.json')['sha256'],
            body=read(R/f'bodyMatch{n}.json')['report']['matched_sha256'])
    if kind in ('heat','december'):
        args.update(ledger=read(R/'openingDisputes68.json')['report']['sha256'],
                    body=read(R/'bodyMatch68.json')['report']['matched_sha256'])
        if n==60 or kind=='december':
            stored=read(R/'dec01/roster_storage.json')
            assert stored['groups']==stored['verified']
            args['december']=sha(R/'dec01/roster_verified.json')
    helper=(D/'held_chain.py').read_text(encoding='utf8') if kind=='held' else ''
    if kind in ('relations','audience'):
        directory=D/'business'/kind
        queries={f.stem:f.read_text(encoding='utf8') for f in sorted(directory.glob('*.sql'))}
        args['sql']={k:hashlib.sha256(v.encode()).hexdigest() for k,v in queries.items()}
        helper='queries='+repr(queries)+'\n'+(directory/'reference.py').read_text(encoding='utf8')
        args['helper_sha256']=hashlib.sha256(helper.encode()).hexdigest()
    if kind=='windowcalc':
        directory=D/'business/rolling'
        queries={f.stem:f.read_text(encoding='utf8') for f in sorted(directory.glob('*.sql'))}
        args['sql']={k:hashlib.sha256(v.encode()).hexdigest() for k,v in queries.items()}
        helper='queries='+repr(queries)+'\n'+(directory/'reference.py').read_text(encoding='utf8')
        args['helper_sha256']=hashlib.sha256(helper.encode()).hexdigest()
    if kind in ('bizsource','febversions'):
        rules=(D.parent/'wikimedia_pilot/rules.py').read_text(encoding='utf8')
        helper='import re,hashlib\n'+rules[rules.index('END=r'):rules.index("if __name__")]+(D/'business/lexical.py').read_text(encoding='utf8')
    if kind in ('bizcheck','bizprofile'):
        helper='queries='+repr({p.stem:p.read_text(encoding='utf8') for p in sorted((D/'business').glob('*.sql'))})+'\n'
        helper+=(D/'business/reference.py').read_text(encoding='utf8')
    if kind=='bizmore':
        path=D/'business/extended'
        helper='queries='+repr({p.stem:p.read_text(encoding='utf8') for p in sorted(path.glob('*.sql'))})+'\n'
        helper+=(path/'reference.py').read_text(encoding='utf8')
    if kind=='bizpairs':
        rules=(D.parent/'wikimedia_pilot/rules.py').read_text(encoding='utf8')
        helper='import re,hashlib\n'+rules[rules.index('END=r'):rules.index("if __name__")]+(D/'business/lexical.py').read_text(encoding='utf8')
        helper+='\nqueries='+repr({p.stem:p.read_text(encoding='utf8') for p in sorted((D/'business/versions').glob('*.sql'))})+'\n'
    if kind=='febreplay':
        keys=['growth_top','rank_then_check','check_then_rank','long_uncited','ref_distribution']
        queries={k:(D/'business'/(k+'.sql')).read_text(encoding='utf8') for k in keys}
        assert all(hashlib.sha256(v.encode()).hexdigest()==args['hashes'][k] for k,v in queries.items())
        helper='queries='+repr(queries)+'\n'+(D/'business/version_rules.py').read_text(encoding='utf8')
    if kind in ('bizsource','bizcheck','bizprofile','bizmore','bizpairs','febversions','febreplay'):
        args['helper_sha256']=hashlib.sha256(helper.encode()).hexdigest()
    # Large cumulative joins can exceed the original 9 GB budget. Keep the
    # historical checks and signatures. Give these two processes independent
    # memory-only temporary storage. Fail closed on insufficient memory.
    if n>=1404 and kind in ('refresh','mergeaudit'):
        args['connection']={'threads':3,'memory_limit':'24GB','temp_directory':'',
                            'preserve_insertion_order':False}
    script="""import sys,json
from pathlib import Path
sys.path[:0]=['runtime/python313','control']
from node_audit import ROOT,preflight,record,digest
import duckdb
def read(p):return json.loads(Path(p).read_bytes())
arg=%r
label=arg['label']
n=arg['n']
preflight()
assert Path.cwd()==ROOT and label.isalnum() and duckdb.__version__=='1.4.3'
out=ROOT/label
receipt=out/'audit.json'
if out.exists():
    proof,=ROOT.glob('UPLOAD_SHA256_*_'+label+'.txt')
    for line in proof.read_text().splitlines():
        h,name=line.split('  ',1)
        assert digest(ROOT.parent/name)==h
    assert read(receipt)['inputs']==arg
    print(json.dumps(dict(report=read(receipt),manifest=str(proof.relative_to(ROOT.parent)))))
    sys.exit()
c=duckdb.connect(config=arg.get('connection',{'threads':3,'memory_limit':'9GB','preserve_insertion_order':False}))
def rows(sql):return c.execute(sql).fetchall()
def one(sql):return rows(sql)[0]
def counts(sql):return dict(rows(sql))
assert digest(Path('openingHistory01/opening.parquet'))==arg['population']
c.execute("create view r as from 'openingHistory01/opening.parquet'")
def publish(obj,why,files=()):
    assert receipt==ROOT/arg['label']/'audit.json' and out==receipt.parent
    obj.update(inputs=arg,sample_drawn=False)
    if not out.exists():out.mkdir()
    with receipt.open('x') as dest:json.dump(obj,dest,indent=2)
    ack=record(label,[receipt,*files],'期初前名册、事件与已核验分区',why)
    print(json.dumps(dict(report=obj,manifest=ack['manifest'])))
"""%args
    if kind=='adjudicate':
        helper='compressed='+repr((P/'expansion'/f'ties{n}.bin').read_bytes())+'\n'
    if kind=='guard':helper=(D/'guard_rules.py').read_text(encoding='utf8')
    inp=(script+helper+'\n'+body.decode('utf8').replace('\r\n','\n')).encode()
    data=json.loads(remote('gpu04',f'cd {ROOT} && nice -n 15 /data1/jgd/software/miniconda3/bin/python -B -',input=inp,stdout=subprocess.PIPE).stdout)
    assert data['report']['inputs']==args
    dest=R/(label+'.json')
    if dest.exists():assert read(dest)['report']==data['report']
    else:js(dest,dict(utc=now(),**data))
    print(now(),data['manifest'],flush=True)
if __name__=='__main__':run(sys.argv[1],sys.argv[2],int(sys.argv[3]))
