"""Version 15, same request stream. Verify receipts by default, or publish with --publish."""
from continuation.catalog import release_index
from unified.distribute import send,HOSTS
from unified.generate import RESULTS,canon
from deliver_longscan import _check_receipts
from jan_ranges import sha,read,save,encoded,digest
import sys

OUT=RESULTS/'continuation_distribution.json'
PIN='6bac2e5606cffcd5299d53456f5691fd2f66b5061f293dd891d7ecb4466ee54b'

def deliver(allow=False):
    if not __debug__:raise RuntimeError('assertions required')
    assert sha(RESULTS/'continuation_catalog.json')=='ddee4e7627c5db929cd7645eeb09251b12d6041058eee9b628e137b22b2f44cf'
    index=release_index()
    content=canon(index)
    assert digest(content.encode())==PIN and index['version']==15
    prior=read(RESULTS/'duties_distribution.json')
    _check_receipts(prior['index'],prior['receipts'])
    for host in HOSTS:
        assert send(host,canon(prior['index']),True)==next(r for r in prior['receipts'] if r['host']==host)
    if not OUT.exists():
        if not allow:raise FileNotFoundError(OUT)
        for host in HOSTS:send(host,content,False)
    checks=[send(host,content,True) for host in HOSTS]
    _check_receipts(index,checks)
    assert index==release_index()
    d=dict(index=index,receipts=checks)
    if OUT.exists():assert read(OUT)==d
    else:save(OUT,encoded(d))
    print(checks,sha(OUT))
if __name__=='__main__':deliver(sys.argv[1:]==['--publish'])
