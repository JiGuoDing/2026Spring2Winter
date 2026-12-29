"""Present post-tie evidence separately from the running fixed-list denominator."""
from run_held import *
def status():
    n=108 if (R/'terminal108.json').exists() else 84
    body=read(R/f'terminal{n}.json')['report']
    raw=read(R/f'review{n}.json')['report']
    assert body['inputs']['review']==raw['sha256'] and body['inputs']['delta']==raw['delta']
    assert sum(body['review'].values())==4994
    assert body['review']['text_checked']+body['review']['not_covered']==body['review_candidates']
    assert body['total_checked_text']==body['checked_in_fixed_list']+body['checked_beyond_fixed_list']
    orig=read(R/'scope72.json')['report']
    assert body['inputs']['scope']==orig['sha256']
    diag=read(R/'phase72_progress.json')
    daily=read(R/'scopeDays72.json')
    assert daily['scope']==orig['sha256'] and daily['verified']+len(daily['pending'])==60
    progress=diag['prior_days'].copy()
    for k,path in [('uploaded','prior_storage'),('strict','priorHistory01'),('reported_id','idViews01')]:
        progress[k]=read(R/(path+'.json'))['verified']
    progress.update(adjusted=daily['verified'])
    out=dict(utc=now(),archive_checkpoint=n,disputes=body['review'],admitted_for_body=body['review_candidates'],
        opening_text_verified=body['total_checked_text'],of_which_new_to_daily_list=body['checked_beyond_fixed_list'],
        extension_within_fixed_list=body['extension_within_fixed_list'],fixed_daily_list=orig['rows'],
        daily=progress,local_as_of=diag['prior_receipt'],adjusted_as_of=daily['utc'],missing=daily['pending'],
        active_or_complete=daily['alive'] or daily['ready_for_aggregation'],coverage=diag['coverage'],
        requires_final_alignment=True,full_history_confirmed=False,sample_drawn=False)
    if n==108 and (R/'aligned108.json').exists():
        aligned=read(R/'aligned108.json')['report']
        assert aligned['inputs']['review']==body['sha256'] and sum(aligned['counts'].values())==4994
        assert aligned['days']==daily['verified']==60
        out.update(disputes=aligned['counts'],admitted_for_body=sum(aligned['counts'][x] for x in ('text_checked','not_covered')),
            opening_text_verified=aligned['bodies']['text_checked'],of_which_new_to_daily_list=aligned['bodies']['text_checked']-body['checked_in_fixed_list'],
            base_daily_list=orig['rows'],aligned_daily_list=aligned['rows'],coverage=aligned['exposure'],
            quality=aligned['quality'],aligned_checkpoint='aligned108',guard_review='guard108')
        out.pop('fixed_daily_list')
        if (R/'strata108.json').exists():
            p=read(R/'strata108.json')['report']
            assert p['inputs']['aligned']==aligned['sha256'] and p['rows']==aligned['rows']
            out['preview']={k:p[k] for k in ('groups','no_date_preview','heat_unassigned_preview','quota_sum','preliminary')}
    for key in ('061_084','085_108','109_132','133_156'):
        f=R/f'ranges_{key}_progress.json'
        if f.exists():
            d=read(f)
            out[key]={k:d[k] for k in ('verified','planned','remaining','failures','utc')}
    for i in (84,108,132,156):
        f=R/f'xml{i}_months18_storage.json'
        if f.exists():
            acks=read(f)
            assert len(acks)==3 and sorted(x['host'] for x in acks)==['gpu04','gpu04','gpu05']
            out['stored_catalog']=i
    for i in (132,156):
        path=R/f'refresh{i}.json'
        if not path.exists():continue
        fresh=read(path)['report']
        assert fresh['inputs']['aligned']==aligned['sha256'] and fresh['days']==60
        assert i<=out['stored_catalog'] and sum(fresh['review'].values())==4994
        assert fresh['rows']==sum(fresh['quality'].values())==sum(fresh['bodies'].values())
        if i==132:
            out['baseline108']={k:out.pop(k) for k in
                ('coverage','preview','of_which_new_to_daily_list','extension_within_fixed_list')}
        out.update(archive_checkpoint=i,aligned_checkpoint='refresh'+str(i),aligned_daily_list=fresh['rows'],
            disputes=fresh['review'],admitted_for_body=sum(fresh['review'][x] for x in ('text_checked','not_covered')),
            opening_text_verified=fresh['bodies']['text_checked'],owner_flags=fresh['flags'][0],
            unflagged_checked=fresh['bodies']['text_checked']-fresh['flags'][1],quality=fresh['quality'])
    for key,fields in [('jan_stubs_ready',['verified']),('jan_stubs_progress',['parsed','selected']),
                       ('jan_stubs_storage',['verified']),('health',['problems','jobs'])]:
        if (R/(key+'.json')).exists():
            rec=read(R/(key+'.json'))
            out[key]={k:rec[k] for k in ['utc',*fields]}
    for i in (132,156):
        for suffix in ['Preview','']:
            tag=str(i)+suffix
            if not (R/('coverage'+tag+'.json')).exists():continue
            evidence=read(R/('lineage'+tag+'.json'))['report']
            trial=read(R/('coverage'+tag+'.json'))['report']
            assert trial['inputs']['dated']==evidence['dated_sha256']
            out['preview']=dict(archive_checkpoint=i,metadata_parts=evidence['source_parts'],
                 unknown=evidence['still_unknown'],**{k:trial[k] for k in
                 ('groups','no_date_preview','heat_unassigned_preview','quota_sum','preliminary','expected_checked_if_uniform')})
    js(R/'phase2_status.json',out)
    print(now(),out['archive_checkpoint'],out['disputes'],progress,flush=True)
    return out
if __name__=='__main__':
    for _ in range(1920):
        data=status()
        if '--follow' not in sys.argv:break
        if data['archive_checkpoint']==84 and (R/'review108.json').exists():
            retry('terminal','terminal108',108)
            continue
        if data['archive_checkpoint']>=156 and data.get('preview',{}).get('metadata_parts')==27:break
        time.sleep(90)
