"""Check actual marker chains separately from process liveness; never restart duplicate writers."""
from base import *
import psutil,time
def workers():
    live={}
    for p in psutil.process_iter(['name']):
        if not (p.info.get('name') or '').lower().startswith('python'):continue
        try:
            if Path(p.cwd())!=D:continue
            key=next((Path(x).stem for x in p.cmdline()[1:] if x.endswith('.py')),None)
            if not key:continue
            io=p.io_counters()
            live.setdefault(key,[]).append(dict(pid=p.pid,start=p.create_time(),read=io.read_bytes,written=io.write_bytes))
        except (psutil.Error,OSError):continue
    return live
def status():
    live=workers()
    issues=[]
    def records(folder,suffix='.parquet'):
        found={}
        for f in (P/folder).glob('*.json'):
            rec=json.loads(f.read_bytes())
            out=f.with_suffix(suffix)
            if suffix and (not out.exists() or out.stat().st_size!=rec.get('bytes',out.stat().st_size)):
                issues.append('file '+folder+'/'+out.name)
                continue
            found[f.stem]=rec
        return found
    # Downstream first so a new publication between steps cannot look like a missing input.
    joint=records('joint')
    keys=records('view_keys','')
    views=records('views')
    latest=records('latest')
    frame=records('frame')
    earlier=records('earlier')
    events=records('events')
    calendar=rows(T/'results/calendar.csv')
    days={d['day_utc'].replace('-',''):d for d in calendar}
    downloaded={day for day,item in days.items() if source(item['view_file']).is_file()}
    if not set(joint)<=set(keys)<=set(views)<=downloaded<=set(days):issues.append('daily inputs')
    if not set(latest)<=set(frame)<=set(earlier)|set(events):issues.append('monthly inputs')
    prior=0
    for i,key in enumerate(sorted(latest,reverse=True)):
        year,month=divmod(2025*12-i,12)
        x=latest[key]
        if key!=f'{year:04}-{month+1:02}' or x['newer_ids']!=prior or x['source']!=frame.get(key,{}).get('sha256') or sum(x['classification'].values())!=x['added_ids']:
            issues.append('month chain '+key)
        prior+=x['added_ids']
        if x['total_ids']!=prior:issues.append('id total '+key)
    for key,x in keys.items():
        v=views.get(key,{})
        if x['input_sha256']!=v.get('sha256') or x['rows']!=v.get('rows') or x['repeated_keys']:issues.append('key audit '+key)
    for key,x in joint.items():
        month=x['day'][:7]
        if x['traffic_hash']!=views.get(key,{}).get('sha256') or x['event_hash']!=events.get(month,{}).get('sha256') or x['ready']!=days[key]['view_assumed_release_utc'] or x['total_visits']!=x['no_id_visits']+x['no_same_day_revision_visits']+x['shared_visits'] or x['total_visits']!=views[key]['visits']:issues.append('join '+key)
    units={'fetch':(len(downloaded),97),'importer':(len(views),97),'check_keys':(len(keys),97),'cross':(len(joint),97),
           'backfill':(len(earlier),287),'frame':(len(frame),289),'latest':(len(latest),289),
           'watch':(int((R/'full_days_verified.json').exists()),1)}
    jobs={}
    for job,(count,goal) in units.items():
        active=live.get(job,[])
        if len(active)>1:issues.append('duplicate '+job)
        if not active and count<goal:issues.append('stopped '+job)
        jobs[job]=dict(done=count,target=goal,pids=[x['pid'] for x in active])
    return dict(utc=now(),problems=issues,jobs=jobs,last_observation_ids=prior,
        checked_rows=sum(x['rows'] for x in keys.values()),loaded_rows=sum(x['rows'] for x in views.values()),
        loaded_visits=sum(x['visits'] for x in views.values()),free_GB=round(shutil.disk_usage(P).free/1e9,2),
        backup_pids=[x['pid'] for x in live.get('bodies',[])])
def run():
    while True:
        state=status()
        if '--follow' not in sys.argv:
            print(json.dumps(state,indent=2));return
        js(R/'health.json',state)
        print(state['utc'],state['problems'],flush=True)
        if all(job['done']==job['target'] or not job['pids'] for job in state['jobs'].values()):return
        time.sleep(90)
if __name__=='__main__':run()
