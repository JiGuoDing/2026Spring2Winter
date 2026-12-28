<!-- handoff-v1 {"artifacts":[{"mutability":"mutable","path":"design/research/public_data_audit_20261224/README.md","role":"report","sha256":"d49a28ce35aebf29f5e3cbaae9d13df288ac484e6ea31e7577950c9628f4ec7d","size":14903},{"mutability":"mutable","path":"design/research/public_data_audit_20261224/WINDOWS.md","role":"report","sha256":"553b4cc1b927d90744613169b944a9de52f49bab13cfe2d58836d5ee87e6c697","size":7978}],"event":"2026-12-24","id":"public-demand-audit-20261224","kind":"backfill","open_items":[{"blocking":false,"id":"demand-origin","status":"open","summary":"区分公开事实、真实分析意图、可读时刻假设、生成用户与请求。发布前核实覆盖、授权与偏差。"},{"blocking":true,"id":"common-clock","status":"open","summary":"核实两个领域能否共享到达时点和版本证据。"}],"parents":["motivation-evidence-20261222"],"recorded":"2026-12-28T21:56:01+08:00","resolved_items":[],"roles":{"executor":"Codex","verification":"本轮按原始清单及本机回执只读对照，验收范围见任务状态"},"session":"2026 年 12 月双领域统一数据集建设会话","sources":["session:作者明确保留 Wikimedia，允许按业务逻辑人为构造关联请求，两个领域共用一个数据集。","handoffs/records/2026-12/2026-12-24_第一章研究路线_对照静态联合判定并暂缓反馈方案取舍_ch1-static-pause-20261224.md"],"status":"已选定双领域，原始到达规律仍未知","summary":"保留 Wikimedia 和上市公司财报。业务数据、分析意图、时间与重复行为分别注明来源。","task":"数据集与动机实验","title":"公开来源审计与构造需求的真实性边界"} -->
# 公开来源审计与构造需求的真实性边界

**数据集与动机实验** · 已选定双领域，原始到达规律仍未知 · 补录 · [返回索引](../../README.md)

事件 2026-12-24　记录 2026-12-28T21:56:01+08:00

保留 Wikimedia 和上市公司财报。业务数据、分析意图、时间与重复行为分别注明来源。

前序　[复核回答未命中后的复用机会并完成受控补验](2026-12-22_数据集与动机实验_复核回答未命中后的复用机会并完成受控补验_motivation-evidence-20261222.md)

来源　2026 年 12 月双领域统一数据集建设会话

角色　executor: Codex · verification: 本轮按原始清单及本机回执只读对照，验收范围见任务状态

## 本次增量

核对 Quarry 两个 UTC 日的 232 条已公开运行，其中 51 条面向英文站。剔除结构探查后，跨编号同库同 SQL 的 11 个相邻对仅 2 对结果相同，且来自同一条派生关系。不能据此证明独立用户普遍重复提问，也不能按公开 SQL 的提交时间恢复完整生产负载。

## 截至本阶段的任务状态

三部分共用以数据分析智能体为对象的数据集。用户接受公开业务资料与需求的改造、按真实模式构造请求和到达，并保留 Wikimedia 主体及财报领域。优先采用真实意图，缺失的允许用业务规则生成。长期主题叠加短期事件，重点考虑多用户围绕共同热点工作。此前两组各 45,000 请求只保留为旧版动机证据。第六版论文和反馈取舍维持暂停。 本轮材料留在本地工作树，未提交。

## 下一步与验收

分别核查资料、需求、用户行为和可读时点。实测和构造假设需可追溯，不能把合成重复率写成生产事实。按一个统一数据集服务三个研究问题。

## 依据

- 会话证据　作者明确保留 Wikimedia，允许按业务逻辑人为构造关联请求，两个领域共用一个数据集。
- [2026-12-24_第一章研究路线_对照静态联合判定并暂缓反馈方案取舍_ch1-static-pause-20261224.md](2026-12-24_第一章研究路线_对照静态联合判定并暂缓反馈方案取舍_ch1-static-pause-20261224.md)

## 产出与快照

| 路径 | 角色 | 可变性 | 大小 | SHA256 |
|---|---|---|---|---|
| [README.md](../../../design/research/public_data_audit_20261224/README.md) | report | mutable | 14903 | d49a28ce35ae |
| [WINDOWS.md](../../../design/research/public_data_audit_20261224/WINDOWS.md) | report | mutable | 7978 | 553b4cc1b927 |

## 未决与已关闭事项

### 未决事项

- `demand-origin` [open · 非阻塞] 区分公开事实、真实分析意图、可读时刻假设、生成用户与请求。发布前核实覆盖、授权与偏差。
- `common-clock` [open · 阻塞] 核实两个领域能否共享到达时点和版本证据。
