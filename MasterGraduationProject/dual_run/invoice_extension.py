"""A single, capped extrapolation when even 40 million rows take under 5 s."""
from pathlib import Path
import json
import runpy
import shutil
import sys


def check(root):
    summaries=[json.loads((root/f'test-{m}/summary.json').read_bytes())for m in ('pilot','backup')]
    data={k:v for s in summaries for k,v in s.items()}
    validate(data)
    return data


def validate(data):
    assert set(data)=={'normal','16','24','32','40'}
    assert all(v['queries']==20 and v['errors']==0 and v['database_ms']['median']<5000 for v in data.values())


def activate():
    from invoice_data import HERE,PLAN,LIMIT,sha
    rules=json.loads((HERE/'extension.json').read_bytes())
    assert rules['original']==sha(HERE/'policy_plan.json')
    validate(rules['tested'])
    assert rules['last']==56 and PLAN['backup']==40
    assert shutil.disk_usage(HERE).free>LIMIT
    # Only widen the generator input validation in this process.
    # The original protocol on disk and all preceding measurements remain immutable.
    PLAN['tiers']=[*PLAN['tiers'],PLAN['backup']]
    PLAN['backup']=rules['last']


if __name__=='__main__':
    activate()
    if sys.argv[1]=='serve':
        sys.argv[1]='backup'
        runpy.run_module('invoice_service',run_name='__main__')
    else:
        from invoice_data import pilot
        assert sys.argv[1]=='build'
        pilot(56)
