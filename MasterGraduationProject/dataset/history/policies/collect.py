"""Collect only intact 12-arm day batches. No partial-day replacement or overwrites."""
from concurrent.futures import ThreadPoolExecutor
import gzip,json,time,subprocess,sys
from hashlib import sha256
from pathlib import Path
from policies.resume import (dispatch,efficient,H,LOCAL,TAG,key,recover,remote,ROOT,WHEEL,
                            pack,data,SOURCE,plans,order,name,check,digest,pin)
from unified.generate import save


def folder(runner):
    label = dict(dispatch=LOCAL[runner], mode="complete UTC days", tag=TAG,
                 worker=digest(Path(__file__).with_name("resume.py")), collector=digest(Path(__file__)))
    return runner.OUT/sha256(pack(label)).hexdigest()[:20]


def stage(runner):
    dest=folder(runner)
    dest.mkdir(exist_ok=True)
    source=runner.folder()
    check(source.name==LOCAL[runner],"different worker")
    inputs=plans()
    remote_days=[]
    for h,day in sorted(inputs):
        if h==H and recover(runner,day):
            remote_days.append(day)
            continue
        for arm in order(day):
            p=source/name(h,day,arm)
            pin(dest/p.name,p.read_bytes())
    return dest,remote_days,inputs


def collect(runner):
    dest,days,inputs=stage(runner)
    source=runner.folder()
    stamp=runner.evidence()
    cal=data(runner.CAL)["daily"]
    code=runner.program()
    env=data(SOURCE/"dual/environment.json")[H]
    receipts={}
    deadline=time.monotonic()+2300

    def collect_day(day):
        rows=inputs[H,day]
        batch=dict(rows=rows,day=day,arms=order(day),cal=cal[H+"_"+day])
        raw=code+pack(dict(environment=env,wheel=WHEEL))+b"\n"+pack(batch)+b"\n"
        k=key(runner,day)
        # Re-read the server artifacts as bytes. Verify the full program, wheel
        # metadata, input plans, order and costs before accepting any day.
        reply=remote(f"cd {k} && sha256sum input output && cat pid && gzip -c output")
        ih,oh,pid,blob=reply.split(b"\n",3)
        log=gzip.decompress(blob)
        check(sha256(raw).hexdigest()==ih.split()[0].decode() and
              sha256(log).hexdigest()==oh.split()[0].decode(),"server digest")
        hello,*blocks=map(json.loads,log.splitlines())
        check(hello==dict(ready=H,manifest=env["manifest_sha256"],pid=int(pid)),"worker")
        for arm,b in zip(order(day),blocks,strict=True):
            check((b["host"],b["day"],b["arm"])==(H,day,arm),"response order")
            b.update(input_sha256=sha256(pack(rows)).hexdigest(),build=stamp,hello=hello)
            pin(dest/name(H,day,arm),gzip.compress(pack(b),compresslevel=4,mtime=0))
        return dict(pid=int(pid),input=sha256(raw).hexdigest(),output=sha256(log).hexdigest(),path=k)

    while set(receipts)!=set(days):
        check(time.monotonic()<deadline,"unfinished dates")
        try:
            counts=remote(f"cd {TAG} && wc -l {source.name}_*/output").decode().splitlines()
            sizes={line.split()[1].split("/")[0][-10:]:int(line.split()[0]) for line in counts
                   if "/output" in line}
            check(set(sizes)==set(days) and max(sizes.values())<=13,"remote inventory")
            print(source.name,"lines",sum(sizes.values()),"/",len(days)*13,"pending",
                  {d[-2:]:v for d,v in sizes.items() if v<13},flush=True)
            for day in days:
                if sizes[day]==13 and day not in receipts:
                    receipts[day]=collect_day(day)
        except subprocess.CalledProcessError as exc:
            print("retry read",exc.returncode,flush=True)
        if len(receipts)<len(days):
            time.sleep(25)
    check(len(list(dest.glob("*.json.gz")))==672,"incomplete day matrix")
    save(runner.OUT/"recovery.json",dict(source=source.name,complete=dest.name,
         code=digest(Path(__file__)),wrapper=digest(Path(__file__).with_name("resume.py")),
         remote={d:receipts[d] for d in days},day_count=len(days),
         rule="Whole UTC day, one engine, common warm-up and all 12 positions; never append to a partial day."))
    from policies.review import summarize
    summarize(runner is efficient)


if __name__=="__main__":
    check(sys.argv[1:] in (["original"],["revised"]),"choose original or revised")
    collect(efficient if sys.argv[1]=="revised" else dispatch)
