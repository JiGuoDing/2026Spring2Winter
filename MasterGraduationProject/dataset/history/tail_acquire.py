"""Acquire only the checked 3108 complement. Two HTTP lanes shared across all archives."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json, sys, threading, time
from base import R, P, rows, inventory, source, ensure_space, valid, sha, now, js
import fetch

PINS = {
    'annual_archive_routes.csv':'d8ca3c4a42a33bbf6415a0b260c4b3a6b3459bf506a4b262c8b0fc5bfe2ca2d9',
    'history_checkpoint3108.json':'eeb88065433b73e04ca3a53897f3148d8fbb02819b4e7fdbb84e15cbb0ccaa98',
    'catalog_xml3108_months18.json':'b250970ba47845d29d4ec6ac8688439a3fc4c8303037035723e8f87be3861486',
    'independent_after3108.json':'200ba9599ad6a70f613800a047bf241f02b1e996164a0f379b9c3920588d823d'
}

def pending():
    if not __debug__: raise RuntimeError("requires assertions")
    for f, h in PINS.items():
        if sha(R/f)!=h: raise ValueError(f)
    annual = rows(R/'annual_archive_routes.csv')
    done = json.loads((R/'catalog_xml3108_months18.json').read_bytes())['routes']
    independent = json.loads((R/'independent_after3108.json').read_bytes())['independent']
    files = {r['file']:r for r in annual}
    assert len(files)==len(annual)==3449 and len({r['file'] for r in done})==len(done)==3110
    for r in done:
        assert files.pop(r['file'])['sha256']==r['source_sha256']
    for r in independent: assert files[r['file']]['sha256']==r['sha256']
    ids = {r['file'] for r in independent}
    assert len(ids)==25
    candidates = [r for r in inventory() if r.get('kind')=='text' and r['file'] in files]
    assert len({r['file'] for r in candidates})==len(candidates)==339
    assert sum(int(r['bytes']) for r in candidates)==7421785035
    for r in candidates:
        f = files[r['file']]
        assert r['official_sha256']==f['sha256'] and r['bytes']==f['source_bytes']
        assert r['url']=='https://dumps.wikimedia.org/other/mediawiki_content_history/enwiki/2026-12-01/xml/7z/'+r['file']
    def priority(r):
        f=files[r['file']]
        return (0 if f['start_page']=='4848272' else 1 if r['file'] in ids else 2,
                int(f['start_page']),r['file'])
    return sorted(candidates,key=priority)

def run():
    import msvcrt
    with (P/'logs'/'tail_acquire.lock').open('a+b') as guard:
        guard.seek(0)
        msvcrt.locking(guard.fileno(),msvcrt.LK_NBLCK,1)
        work=pending()
        ensure_space(238)
        stop=threading.Event()
        lock=threading.Lock()
        seq=iter(work)
        completed={}
        def lane():
            while not stop.is_set():
                with lock: r=next(seq,None)
                if r is None: return
                try:
                    for i in range(7):
                        try:
                            ensure_space(230)
                            fetch.get_one(r,stop=stop)
                            break
                        except fetch.requests.RequestException as e:
                            print(now(),r['file'],str(e)[:180],flush=True)
                            if i==6 or stop.is_set(): raise
                            stop.wait(min(120,5*2**i))
                    if stop.is_set(): return
                    if not valid(source(r['file']),r): raise ValueError(r['file'])
                    with lock:
                        completed[r['file']]=r['official_sha256']
                        js(R/'tail_acquisition_progress.json',dict(utc=now(),verified=len(completed),
                           planned=len(work),pins=PINS,hashes=completed,integrated=False))
                except Exception:
                    stop.set()
                    raise
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs=[pool.submit(lane) for _ in range(2)]
            for j in jobs:j.result()
        assert len(completed)==339
        print(now(),'verified',len(completed))
if __name__=='__main__':
    if sys.argv[1:]==['--run']:run()
    else:print(len(pending()))
