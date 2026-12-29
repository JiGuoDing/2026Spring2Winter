"""Read only closed migration receipts, in order."""
from run_held import retry,time,read,js,R
for n in (3,6,12,24,36,48,60,72):
    for _ in range(4320):
        if len(read(R/'history289_events_progress.json')['groups'])>=n:break
        time.sleep(30)
    else:raise TimeoutError(n)
    label=f'archivelinks{n:02}'
    if not (R/(label+'.json')).is_file():retry('archivelinks',label,n)
    obj=read(R/(label+'.json'))['report']
    assert obj['months']==min(289,3+n*4) and sum(obj['terminal'].values())==58 and obj['isolated'][0]==604
    status={k:obj[k] for k in ('months','earliest','complete','terminal','steps','isolated','draw_allowed')}
    status['source']=label+'.json'
    current=R/'archive_links_progress.json'
    if not current.exists() or read(current)['months']<status['months']:js(current,status)
    print(status,flush=True)
