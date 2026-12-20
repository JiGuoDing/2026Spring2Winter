<!-- handoff-v1 {"event":"2026-12-20","id":"repair-integration-20261220","kind":"live","parents":["repair-design-20261220"],"recorded":"2026-12-20T19:34:06+08:00","sources":["docs/operations/exp3_policy_20261220_113144/README.md","docs/operations/exp3_answer_20261220_1346/README.md","docs/operations/exp3_readiness_20261220_1423/README.md","docs/operations/exp3_integration_20261220_1442/README.md","docs/operations/exp3_integration_20261220_1442/RUNBOOK.md","dual_run/finance_review.py","dual_run/check_recovery.py"],"status":"工程集成通过","summary":"政策与财务证据修复从专项联调接入共用入口，补齐标定、计费、版本隔离和整块恢复。","task":"依赖感知局部修复","title":"统一执行约束与离线核验并验收恢复流程"} -->
# 统一执行约束与离线核验并验收恢复流程

**依赖感知局部修复** · 工程集成通过 · 当次 · [返回索引](../../README.md)

事件 2026-12-20　记录 2026-12-20T19:34:06+08:00

政策与财务证据修复从专项联调接入共用入口，补齐标定、计费、版本隔离和整块恢复。

前序　[冻结局部重执行的四方法比较与评价口径](2026-12-20_依赖感知局部修复_冻结局部重执行的四方法比较与评价口径_repair-design-20261220.md)

## 本次增量

退款口径及合同审计曾出现执行约束不完整，财务回答还会混淆人民币门槛和全币种原值。16 次财务回答专项核验通过后，首次正式入口检查仍发现专项修复、补查真值与正式执行路径未对齐，故暂缓。随后将政策检查、结果口径和反馈接入全部自主方法，补查计入真实请求并核验依据。

## 截至本阶段的任务状态

主测与补充负载隔离，六个基态任务单独标定。断线演练证明不签收残块，恢复后重做四方法、核对 25 条请求，再恢复新增调用 0，异版本收据被拒。工程上具备正式执行条件，仍须独立评阅经营总览。以上均为联调。main 04b22a2 未含全部入口及材料。

## 下一步与验收

保留失败与反馈记录，正式统计仅使用冻结入口的签收块。下一步核对经营总览迁移中的实际读取、缓存复用与回答说明是否一致。

## 依据

- [README.md](../../../docs/operations/exp3_policy_20261220_113144/README.md)
- [README.md](../../../docs/operations/exp3_answer_20261220_1346/README.md)
- [README.md](../../../docs/operations/exp3_readiness_20261220_1423/README.md)
- [README.md](../../../docs/operations/exp3_integration_20261220_1442/README.md)
- [RUNBOOK.md](../../../docs/operations/exp3_integration_20261220_1442/RUNBOOK.md)
- [finance_review.py](../../../dual_run/finance_review.py)
- [check_recovery.py](../../../dual_run/check_recovery.py)
