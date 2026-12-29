"""Render without changing stored results. Run after both independent reviews."""
from pathlib import Path
from cachebench.dispatch import check, data, digest
from policies.calibrate import OUT
from policies.efficient import OUT as REVISED
from policies.review import PAIRS
from unified.generate import pin

HERE = Path(__file__).resolve().parent
TOOLS = ("rolling/edit_neighbors","growth_top","rolling/peak_overlap")
NAMES = {"lru":"LRU","gdsf":"基础 GDSF","avoided":"重算成本感知 GDSF"}
DOMAINS = {"all":"两域合计","wiki":"Wikimedia","filings":"上市公司财报"}


def rate(x, y):
    return f"{(1-y/x)*100:.2f}%"


def row_name(a):
    policy, layer = a.split("_")
    return NAMES[policy]+(" 仅整答" if layer=="final" else " 联合")


def render(base):
    m = data(base/"summary.json")
    check(m["review"]==digest(HERE/"review.py") and m["verified_outputs"]==601212, "unsigned review")
    out = []
    emit = out.append
    title = "等价哈希连接" if base==REVISED else "原始业务 SQL"
    emit(f"## {title}\n")
    emit(f"[逐日、逐工具汇总与原始分段摘要](../results/{base.name}/summary.json)\n")
    for key,domain in DOMAINS.items():
        emit(f"### {domain}\n")
        values = m["totals"][key]
        emit("| 管理算法与层次 | 调用 | 整答命中 | 工具命中 | 总时间 | CPU | 工具后端 | 仅计时 SQL | 缺 SQL 计时 |")
        emit("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
        for name in NAMES:
            for layer in ["final","joint"]:
                a = name+"_"+layer
                c = values[a]
                emit(f'| {row_name(a)} | {c["calls"]:,} | {c["answer_hits"]:,} | {c["tool_hits"]:,} | '
                     f'{c["elapsed_ns"]/1e9:.2f} | {c["cpu_ns"]/1e9:.2f} | {c["backend_ns"]/1e9:.2f} | '
                     f'{c["observed_sql_ms"]/1e3:.2f} | {c.get("untimed",0):,} |')
        emit("")
        emit("| 左组 → 右组 | 少调用 | 调用降幅 | 总时间降幅 | 正序 | 反序 | 较快天数 | 每周总时间降幅 |")
        emit("|---|---:|---:|---:|---:|---:|---:|---|")
        for left,right in PAIRS:
            c = m["pairs"][key][left+"__"+right]
            x,y = values[left],values[right]
            check(c.get("saved",0)-c.get("extra",0)==x["calls"]-y["calls"], "calls")
            weeks = [m["totals"][("" if key=="all" else key+"_")+f"week_{w}"] for w in range(1,5)]
            gains = " / ".join(rate(v[left]["elapsed_ns"],v[right]["elapsed_ns"]) for v in weeks)
            desc = NAMES[left.split("_")[0]]+" 增加工具层" if left.endswith("_final") else row_name(left)+" → "+row_name(right)
            emit(f'| {desc} | {x["calls"]-y["calls"]:,} | {rate(x["calls"],y["calls"])} | '
                 f'{rate(x["elapsed_ns"],y["elapsed_ns"])} | {rate(x["r0_ns"],y["r0_ns"])} | '
                 f'{rate(x["r1_ns"],y["r1_ns"])} | {c["quicker_days"]}/28 | {gains} |')
        emit("")
    emit("### Wikimedia 的时间差来自哪些步骤\n")
    emit("| 左组 → 右组 | 少执行步骤耗时 | 新增步骤耗时 | 共同步骤时间差 | 后端外时间差 | 累计节省 |")
    emit("|---|---:|---:|---:|---:|---:|")
    for left,right in PAIRS:
        x,y = (m["totals"]["wiki"][a] for a in (left,right))
        c = m["pairs"]["wiki"][left+"__"+right]
        terms = [c.get("saved_ns",0),c.get("extra_ns",0),c.get("common_delta_ns",0),
                 x["outside_backend_ns"]-y["outside_backend_ns"],x["elapsed_ns"]-y["elapsed_ns"]]
        check(abs(terms[0]-terms[1]+terms[2]+terms[3]-terms[4])<10, "unexplained time")
        emit(f'| {row_name(left)} → {row_name(right)} | '+" | ".join(f"{t/1e9:.3f}" for t in terms)+" |")
    emit("")
    emit("累计节省等于少执行步骤耗时减去新增步骤耗时，再加共同步骤与后端外的时间差。共同步骤仍受运行时波动影响。\n")
    emit("| 业务计算 | LRU 仅整答 | LRU 联合 | 基础仅整答 | 基础联合 | 成本感知仅整答 | 成本感知联合 |")
    emit("|---|---:|---:|---:|---:|---:|---:|")
    for tool in TOOLS:
        items = [m["tools"][tool][k+"_"+layer] for k in NAMES for layer in ("final","joint")]
        emit("| "+tool+" | "+" | ".join(f'{v["calls"]:,} 次，{v["backend_ns"]/1e9:.2f} 秒' for v in items)+" |")
    emit("")
    return out


if __name__=="__main__":
    lines = ["# 统一工作负载的缓存计时明细", "",
             "同一份 50,101 条请求按两种 SQL 写法分别全量回放。每个组合独立运行两次，顺序相反。调用按每轮计，时间按两轮平均计，单位为秒。正值表示右组减少，负值表示右组增加。较快天数按当天两轮平均总时间比较，合计先按日加总两个领域。每周依次覆盖 2 月的四个连续七日段。", "",
             "总时间为逐进程累计处理时间。CPU 为进程处理器时间。工具后端含独立结果核验。仅计时 SQL 只涵盖有独立计时器的调用，缺失条目仍计入后端、CPU 和总时间。各列存在包含关系，不可相加。不同算法执行相同调用时的计时差可观察机器波动。详见[方法与限制](README.md)。", ""]
    for base in (OUT,REVISED):
        lines += render(base)
    pin(HERE/"RESULTS.md", "\n".join(lines).encode())
