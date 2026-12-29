"""A Markdown reading view of the checked catalog. Does not modify the release."""
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parent
CAT = ROOT / "business/catalog/catalog.json"
DEST = ROOT / "business/SQL目录.md"


def build():
    doc=json.loads(CAT.read_bytes())
    items=doc["entries"]
    sections={"revision":"按请求到达时刻核验的 Wikimedia 业务","filings":"上市公司财报分析",
              "daily":"明确查询日初快照的 Wikimedia 业务","opening":"明确查询期初快照的 Wikimedia 业务"}
    assert len(items)==doc["sql_count"]==65
    assert set(sections)=={e["time_profile"] for e in items.values()}
    text=["# 双领域业务计算与输入输出目录","",
          "共 65 份预写脚本。前两组的 13 份已用于[统一负载回放](../unified/README.md)。"
          "每项可独立执行。可选接续关系描述两项业务之间的联系，不能据此认定当前实现已共用中间结果。","",
          "以下列出 SQL 实际绑定字段和对外返回的有序列名。调用者只提供业务参数。租户、时钟、具体日期边界由执行端绑定。"
          "Wikimedia 脚本依赖执行器先鉴权。访问统计不补缺日，显式引注未知与零分开，财报金额使用原精度美元。"
          "字段类型、原始列名、业务含义和样例见[契约说明](catalog/README.md)与[机器可读目录](catalog/catalog.json)。",""]
    for profile,name in sections.items():
        selected={k:v for k,v in items.items() if v["time_profile"]==profile}
        text.extend([f"## {name}（{len(selected)} 份）","",doc["time_profiles"][profile],""])
        for key,e in selected.items():
            title=e["grain"]
            fields="、".join(f"`{k}` ({v['type']})" for k,v in e["inputs"].items())
            cols="、".join(f"`{v['name']}` ({v['type']})" for v in e["outputs"])
            text.extend([f"### {title} · [{key}]({e['sql_file']})","",e["intent"],"",
                         "- 绑定字段　"+(fields or "无需额外参数"),"- 返回列　"+cols,
                         "- 排序　"+("`"+e["order_by"]+"`" if e["order_by"] else "单行汇总")])
            follow=e["optional_followup"]
            if follow:
                text.append(f"- 可接续 [{follow['parent']}]({follow['parent']}.sql)　"+follow["reason"])
            text.append("")
    return "\n".join(text).encode()


if __name__=="__main__":
    data=build()
    if not DEST.exists():
        with DEST.open("xb") as f:
            f.write(data)
    if DEST.read_bytes()!=data:
        raise ValueError("catalog view drift")
    print(DEST)
