# 按原榜单追踪对象

**两项新查询回答同一个问题。原先上榜的对象，在下一次可比观察中处于什么位置？** 两次都在原业务范围内对全部可比对象排名。后续表按原名单顺序返回。出榜、缺测和样本中暂时没有可读年报分别保留。

| 业务需求 | 首步依据 | 续查如何约束 | 从既有请求核验的上下文 |
|---|---|---|---|
| [百科访问增量榜滚动一天](wiki/README.md) | 前一日 UTC 零点已发布的页面访问量 | 当前零点重排，在原页号上分解移出、跨越两个窗口和新纳入的三天对访问增量的影响 | 11 位定期用户的 297 对相邻日请求 |
| [财报营运资本榜跨年跟踪](finance/README.md) | 原公司范围内可读的 2023 年末申报 | 在同一请求时点用可读的 2024 年末申报重排，保留原公司编号与原申报号 | 1,137 个适用上下文，51 次拒绝，1,086 次获权续查 |

[统一入口](workflows.py)只接受业务参数、业务对象、身份和时间。两项查询都需要明确提出续查。拒绝访问时，统一入口在执行前抛出权限异常。首步空榜就结束。仅要求查询榜单时仍走原入口。后续输出包含两步使用的快照，百科保留两个不同日期，财报使用同一到达快照。

在 `dataset/history` 下使用项目 Python。

```python
from continuation import workflows as w
args = (w.wiki.TOOL, "bot", {"width_days": 3, "k": 20}, "2025-02-02T08:10:14Z", "beta")
public, binding = w.request(*args, "zh")
result = w.execute(*args)
```

用 `python -B -m unittest continuation.test_workflows continuation.wiki.test_wiki continuation.finance.test_finance` 检查业务约束。用 `python -B -m continuation.catalog` 核对原请求、父步骤和两组证据的对应关系。调用 `continuation.catalog.release_index()` 只生成本机文件清单。

[业务目录](../results/continuation_catalog.json)共 111 份业务 SQL，含 32 条可选续查路径。原 50,101 条请求实际调用 74 份 SQL，其余 37 份为后续扩充。上述相邻日期与年报记录用于核验计算，不能据此推算用户追问频率或缓存收益。
