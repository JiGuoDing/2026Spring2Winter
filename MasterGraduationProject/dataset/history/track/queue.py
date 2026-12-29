"""Append and independently verify each complete chronological release once its evidence exists."""
from datetime import datetime,timezone
from pathlib import Path
import argparse,json,time,sys
BASE=Path(__file__).resolve().parents[1]/"private/track29"

def wait(p,seconds=14400):
    start=time.monotonic()
    while not p.is_file():
        if time.monotonic()-start>seconds:raise TimeoutError(p)
        time.sleep(8)

def main(last):
    # Purely local. One writer: only start once track.build has signed the
    # inherited SQL and track.waves --run is writing the complete cohorts.
    import msvcrt
    with (BASE/'release.lock').open('a+b') as guard:
        guard.seek(0)
        msvcrt.locking(guard.fileno(),msvcrt.LK_NBLCK,1)
        wait(BASE/'inherited_reviews.json')
        from track import release
        from unified.generate import digest,pin
        for n in range(10,last+1):
            if n>10:wait(BASE/'waves'/str(n)/'summary.json')
            target=release.folder(n)
            print(datetime.now(timezone.utc).isoformat(),"checking",target.name,flush=True)
            marker=BASE/(target.name+"_verified.json")
            if marker.exists():
                prior=release.build.read(marker)
                if (prior["summary_sha256"]!=digest(target/'summary.json')
                        or prior["files"]!={k:digest(target/k) for k in prior["files"]}):
                    raise ValueError("existing release changed")
                continue
            summary=release.release(n,True)
            result=release.release(n,False)
            if release.build.encode(summary)!=release.build.encode(result):raise ValueError("readback mismatch")
            doc=dict(summary_sha256=digest(target/'summary.json'),files=result['files'],
                     scheduled=result['counts']['tracking']['requests'],combined=result['counts']['combined']['requests'],
                     original_lines=True,checked=True)
            pin(marker,release.build.encode(doc))
            print(datetime.now(timezone.utc).isoformat(),target.name,doc["scheduled"],doc["combined"],doc["summary_sha256"],flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--through",choices=(10,11,12),type=int,required=True)
    main(p.parse_args().through)
