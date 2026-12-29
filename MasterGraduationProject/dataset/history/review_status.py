"""Publish consistent review counts after every batch. Keep raw and cautious scopes explicit."""
from run_held import retry,time,sys
from audit_identity import get,sha,R,js
def publish(n):
    for k in ('exclusion','followchain'):
        if not (R/f'{k}{n}.json').exists():retry(k,f'{k}{n}',n)
    raw=get('guarded_status')
    assert raw['continuous']==n
    def checked(k):
        obj=get(f'{k}{n}')['report']
        assert obj['inputs']['n']==n and obj['inputs']['script']==sha(R.parent/f'node_{k}.py')
        return obj
    q,x,g=map(checked,['queues','exclusion','guarddelta'])
    assert q['sha256']==x['inputs']['queue'] and raw['combined_sha256']==x['inputs']['combined']
    assert g['unchanged_survivors'] and raw['rows']==g['rows']==sum(raw['bodies'].values())
    assert not x['changed_candidates'] and x['pre_cutoff_only']
    assert sum(x['fixed'].values())==2348 and sum(x['original_1909'].values())==1909
    assert x['fixed']['unresolved']==sum(r[2] for r in x['transitions'] if r[1]=='unresolved')
    assert x['fixed']['unresolved']>=raw['fixed']['unresolved']
    assert q['total']<=x['queue']<=q['total']+x['reopened']
    assert not raw['draw_allowed'] and not raw['sample_drawn']
    result={k:raw[k] for k in ('continuous','rows','bodies','quality','groups','quota_sum','heat_unassigned_preview',
        'expected_checked_if_uniform','full_history','draw_allowed','sample_drawn','combined_sha256','preview_csv')}
    result.update(fixed_2348=x['fixed'],original_1909=x['original_1909'],raw_unresolved=raw['fixed']['unresolved'],
        reopened_all=x['reopened'],all_queues=x['queue'],todo_sha256=x['todo_safe_sha256'],
        post_comparison_only=checked('postaudit')['conflicts'],preliminary=True)
    if not (R/f'review_status{n}.json').exists():js(R/f'review_status{n}.json',result)
    assert get(f'review_status{n}')==result
    js(R/'review_status.json',result)
    print(n,result['fixed_2348'],result['all_queues'],flush=True)
if __name__=='__main__':
    for n in (276,300,324):
        if get('guarded_status')['continuous']>n:continue
        if '--follow' not in sys.argv and get('guarded_status')['continuous']!=n:break
        for _ in range(1800):
            if (R/f'blindspots{n}.json').exists() and (R/f'queues{n}.json').exists() and get('guarded_status')['continuous']==n:break
            time.sleep(30)
        else:raise TimeoutError(n)
        publish(n)
