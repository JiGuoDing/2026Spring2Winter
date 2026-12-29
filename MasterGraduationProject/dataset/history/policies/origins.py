"""Decompose net calls. Only a tool hit on a final-only miss saves an extra call."""
from collections import Counter,defaultdict
from cachebench.dispatch import SOURCE, name, check, digest, read, data
from policies.collect import folder,dispatch,efficient
from policies.report import NAMES, DOMAINS, HERE
from scale.replay import stream
from unified.generate import pin

def group(runner):
    root=folder(runner)
    audit=data(runner.OUT/"summary.json")
    info={}
    def events(host,day,a):
        p=root/name(host,day,"r0_"+a)
        check(digest(p)==audit["blocks"][p.relative_to(runner.OUT).as_posix()],"unverified day")
        return read(p)["events"]
    for r,b in zip(stream(SOURCE/"requests.jsonl.gz"),stream(SOURCE/"bindings.jsonl.gz"),strict=True):
        check(r["id"]==b["id"],"metadata order")
        m=dict(r,**{k:v for k,v in b.items() if k!="id"})
        info[r["id"]]={k:m[k] for k in ("intent","user","action","scope")}
    out=[]
    for host,domain in [("gpu04","wiki"),("gpu05","filings")]:
        for policy,label in NAMES.items():
            c=Counter()
            for d in range(1,29):
                day=f"2025-02-{d:02}"
                final,joint=(events(host,day,policy+"_"+kind) for kind in ("final","joint"))
                for x,y in zip(final,joint,strict=True):
                    check(x["id"]==y["id"] and x["sha"]==y["sha"],"different answer")
                    uid=x["id"]
                    q=info[uid]
                    check(q["scope"]==domain and not any(x["tools"]),"wrong domain or layer")
                    c["net"]+=x["tools"].count(None)-y["tools"].count(None)
                    if y["final"] and not x["final"]:
                        c["new_answer"]+=len(x["tools"])
                    if x["final"] and not y["final"]:
                        c["extra"]+=y["tools"].count(None)
                    for src in y["tools"]:
                        if src is None:
                            continue
                        c["gross"]+=1
                        if x["final"]:
                            c["recovered"]+=1
                            continue
                        old=info[src]
                        c["useful"]+=1
                        if q["intent"]!=old["intent"]:
                            c["cross"]+=1
                            if q["user"]!=old["user"] and q["action"]==old["action"]=="independent":
                                c["independent"]+=1
            check(c["gross"]==c["useful"]+c["recovered"],"tool accounting")
            check(c["net"]==c["useful"]+c["new_answer"]-c["extra"],"net accounting")
            m=audit["totals"][domain]
            check(c["gross"]==m[policy+"_joint"]["tool_hits"] and
                  c["net"]==m[policy+"_final"]["calls"]-m[policy+"_joint"]["calls"],"audit mismatch")
            out.append("| "+DOMAINS[domain]+" | "+label+" | "+" | ".join(f"{c[k]:,}" for k in
                       ("gross","recovered","useful","cross","independent","new_answer","extra","net"))+" |")
    return out


if __name__=="__main__":
    text=["# 多少工具命中带来了额外的调用节省", "",
          "同一管理算法内比较两种缓存。每条请求的每个实际业务步骤只记一次。工具命中若只补回原有整答命中，不会产生额外节省。净少调用数等于工具额外省下的步骤，加上新增整答命中所省的步骤，减去失去整答后仍要重新执行的步骤。", "",
          "跨意图和跨用户两列依次是前一列的子集。最后一层还要求来源和目标均为独立提问。按实际写入工具缓存的来源统计，不使用更早出现过的其他可能来源。两轮决策一致，每轮分别适用。", ""]
    for runner in (dispatch,efficient):
        text.extend(["## "+("原始业务 SQL" if runner is dispatch else "等价哈希连接"),"",
            "| 领域 | 管理策略 | 工具命中 | 补回整答 | 额外节省 | 其中跨意图 | 其中跨用户独立提问 | 新整答省下 | 多执行 | 净少调用 |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",*group(runner),""])
    pin(HERE/"ORIGINS.md","\n".join(text).encode())
