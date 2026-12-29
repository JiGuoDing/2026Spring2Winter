"""Report separate denominators and distinguish provisional reads from complete-source checks."""
from base import *
import time
def read(p):
    return json.loads(p.read_bytes()) if p.exists() else {}
def refresh():
    report=read(R/'health.json')
    p=dict(utc=now(),jobs_as_of=report.get('utc'),problems=report.get('problems'),
           tasks={k:[v['done'],v['target']] for k,v in report.get('jobs',{}).items()})
    p['page_tables']={}
    for day,local,dst,expected in [('20250123','roster_jan23',R/'jan23',2248039471),('20250201','roster',R,2244059381)]:
        home=P/local
        sourcefile=home/('enwiki-'+day+'-page.sql.gz')
        partial=home/(sourcefile.name+'.incomplete')
        pending=read(home/'progress.json')
        verified=read(dst/'roster_verified.json')
        receipt=read(dst/'roster_storage.json')
        nb=sourcefile.stat().st_size if sourcefile.exists() else partial.stat().st_size if partial.exists() else 0
        p['page_tables'][day]=dict(downloaded=nb,expected=expected,
           parsed_rows=verified.get('rows',pending.get('rows',0)),source_digest_checked=(dst/'roster_source.json').exists(),
           row_checks_complete=verified.get('complete',False),
           uploaded_groups=receipt.get('verified',0),planned_groups=receipt.get('groups'))
    second=read(R/'body_receipts.json')
    third=read(R/'more_ranges_progress.json')
    parts=read(R/'partition_transfer.json')
    v=read(R/'traffic_before_opening.json')
    p.update(archive_receipts=dict(as_of=second.get('utc'),first_36=second.get('verified'),
        first_36_errors=second.get('still_failed'),next_24=third.get('verified'),next_24_state=third.get('state'),
        next_24_errors=list(third.get('failures',{})),legacy_separate=2),
        partitions=dict(verified=parts.get('verified'),planned=parts.get('planned'),bytes=parts.get('bytes'),issues=list(parts.get('problems',{}))),
        gates=dict(traffic_checked_days=v.get('keys_checked'),traffic_required=60,
           prior_table_compared=(R/'january_bridge.json').is_file(),later_table_compared=(R/'roster_compare_015.json').is_file(),
           quiet_reconciliation=(R/'recovered_silent.json').is_file(),
           lifecycle_complete=False,full_history_complete=False,production_sample_drawn=False))
    js(R/'frame_progress.json',p);print(now(),p['gates'],flush=True)
    return p
if __name__=='__main__':
    for _ in range(1440):
        info=refresh()
        if '--follow' not in sys.argv or (info['gates']['traffic_checked_days']==60
            and info['gates']['quiet_reconciliation'] and info['gates']['later_table_compared']
            and info['archive_receipts']['next_24']==24 and all(t['planned_groups'] and
            t['uploaded_groups']==t['planned_groups'] for t in info['page_tables'].values())):break
        time.sleep(90)
