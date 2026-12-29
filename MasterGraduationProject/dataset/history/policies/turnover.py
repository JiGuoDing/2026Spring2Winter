"""Diagnose admission churn without changing simulation decisions or input."""
from collections import Counter,defaultdict
from pathlib import Path
from unittest.mock import patch
from policies import run
from policies.pool import Priority
from policies.calibrate import OUT
from policies.efficient import OUT as REVISED
from cachebench.dispatch import check,data
from cachebench.shadow import version_events,Recorded,by_day,decisions
from unified.generate import pin

class Observe(Priority):
    def __init__(self,*args):
        super().__init__(*args)
        self.scored_zero = {}

    def push(self,k,score):
        self.scored_zero[k] = self.cost(self.path[k]) == 0
        super().push(k,score)

    def drop(self,k,cause):
        zero=self.scored_zero.pop(k)
        if cause=="evicted":
            counter["evictions"]+=1
            counter["answer_evictions"]+=not isinstance(self.path[k],str)
            counter["zero_evictions"]+=zero
        super().drop(k,cause)

    def put(self,k,blob,src,arrival,path):
        is_answer=not isinstance(path,str)
        fresh=k not in self.data
        if is_answer:
            counter["attempts"]+=1
            counter["zero"]+=self.cost(path)==0
        super().put(k,blob,src,arrival,path)
        if is_answer and fresh and k in self.data:
            counter["admitted"]+=1
            counter["admitted_zero"]+=self.scored_zero[k]

def audit():
    global counter
    events=version_events()
    cache={base:(data(base/"shadow.json"),data(base/"calibration.json")) for base in [OUT,REVISED]}
    results=defaultdict(Counter)
    with patch.object(run,"Priority",Observe):
        for host,day,rows,ref in by_day():
            if host!="gpu04":
                continue
            backend=Recorded(ref,events)
            for base,(shadow,cal) in cache.items():
                for p in ["gdsf","avoided"]:
                    counter=results[base,p]
                    label=p+"_joint"
                    b=run.measure(rows,backend,"r0_"+label,cal["daily"][host+"_"+day])
                    check(shadow["checks"][host+"_"+day+"_"+label]==dict(decisions=decisions(b),pools=b["pools"]),"changed behavior")
    return results

if __name__=="__main__":
    lines=["# Wikimedia 联合缓存中的整答写入与淘汰", "",
           "按原始顺序重建所有请求，记录计分时所需工具是否均已驻留。核验 112 个领域日与方法组合的命中位置、来源、输出、容量和淘汰统计，均与相同标定下的独立复算一致。这里没有新增计时。","",
           "| SQL | 管理方法 | 整答尝试写入 | 其中估值为零 | 整答新入池 | 其中估值为零 | 容量淘汰 | 淘汰整答 | 淘汰前末次估值为零 |",
           "|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for (base,p),c in audit().items():
        lines.append("| "+("原始" if base==OUT else "等价改写")+" | "+("基础 GDSF" if p=="gdsf" else "重算成本感知 GDSF")+" | "+
                     " | ".join(f"{c[k]:,}" for k in ["attempts","zero","admitted","admitted_zero","evictions","answer_evictions","zero_evictions"])+" |")
    lines+=["","工具先于整答写入。若整答所需工具均在池内，且命中与组装估值均为零，重算成本感知算法会把整答的增量成本估为零。此时分数等于当时的老化值。容量有余或与受害者同分时仍可写入。淘汰看末次计分，后续工具被淘汰不会立即给所有相关整答重新计分。估值为零不代表整答的真实命中价值为零。以上计数不含因过期移除的条目。",""]
    pin(Path(__file__).with_name("TURNOVER.md"),"\n".join(lines).encode())
