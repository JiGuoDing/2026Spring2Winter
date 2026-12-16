<!-- handoff-v1 {"event":"2026-12-16T15:39+08:00","id":"audit-conflict","kind":"backfill","parents":[],"recorded":"2026-12-16T20:10:22+08:00","sources":["SESSION_HANDOFF.md","sim/audit_v5_ch1_consistency.py","sim/audit_v5_gdsf.py","sim/results/v5_gdsf/SHA256SUMS","design/archive/第五版路径估值基线_2026-12-15/SHA256SUMS"],"status":"既有冲突","summary":"两份运行源码已演进，统一审计的跨版本字节检查仍失败。","task":"研究材料一致性审计","title":"区分归档源码与远程接入后的工作区"} -->
# 区分归档源码与远程接入后的工作区

**研究材料一致性审计** · 既有冲突 · 补录 · [返回索引](../../README.md)

事件 2026-12-16T15:39+08:00　记录 2026-12-16T20:10:22+08:00

两份运行源码已演进，统一审计的跨版本字节检查仍失败。

## 本次增量

旧 43 项与现行 135 项清单单独核验通过。旧快照逐项对照仅实验三引擎和运行器不同，根交接已记录现行文件哈希。

## 截至本阶段的任务状态

旧版和全量统一审计均先通过前四层，再因 exp3_engine.py 与历史源码不同而停止。第 7 节有复查说明。基线提交 d49c07f 与未提交成果应分开识别。

## 下一步与验收

如获准调整，分别校验历史运行源码和当前源码，保留所有结果字节核对及篡改检测。不能为变绿回滚远程功能或改历史清单。

## 依据

- [SESSION_HANDOFF.md](../../../SESSION_HANDOFF.md)
- [audit_v5_ch1_consistency.py](../../../sim/audit_v5_ch1_consistency.py)
- [audit_v5_gdsf.py](../../../sim/audit_v5_gdsf.py)
- [SHA256SUMS](../../../sim/results/v5_gdsf/SHA256SUMS)
- [SHA256SUMS](../../../design/archive/第五版路径估值基线_2026-12-15/SHA256SUMS)
