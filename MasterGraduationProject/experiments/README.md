# 第一章补充实验

本目录记录对第一章回答复用判定的补充研究。对照[第六版实验设计](../design/research/第一章第六版_导师意见修订_2026-12-22/实验设计.md)阅读，各项试验沿用各自的冻结条件。后续的[双领域开发负载](../dataset/history/linked30/README.md)另有数据来源和执行条件。

| 研究问题 | 记录与方法 | 阅读时须区分的条件 |
|---|---|---|
| 历史反馈带来多少增量 | [关闭反馈写入](feedback_ablation_20261224/README.md) | 其余参数保持原值。分开看标准表达和多样表达的安全复用、误用与模拟时延。 |
| 能否用文档更新历史缩短复用期限 | [按依赖调整时效](freshness_feedback_20261224/README.md) | 同时考察误用和重新执行的代价。 |
| 在线信号能否区分过期风险 | [原日程](staleness_predictability_20261224/README.md) · [打乱日程](shuffled_schedule_20261224/README.md) · [随机化方法](shuffled_schedule_20261224/METHODS.md) | 风险分组只针对已放行的回答，不能据此推断调整策略后的收益。 |
| 正常重新执行能提供哪些证据 | [业务等价性筛查](vcache_screen_20261224/README.md) | 固定轨迹上的候选机会，未部署在线学习。 |
| 静态规则能否替代历史反馈 | [重新标定](static_recalibration_20261224/README.md) | 区分同一套规则的逐流结果与查看测试结果后追加的保守方案。 |
| 公开数据上的验证边界 | [BIRD 评估程序](public_ext_val/bird/eval_bird.py) · [轨迹探针](public_ext_val/traces/probe_traces.py) | 按第六版交付说明区分正文证据和未采用的探针。 |

## 按什么顺序恢复

先读[服务器与数据恢复说明](../docs/operations/数据恢复.md)。反馈消融需要历史请求流、嵌入和[修正查询标识后的回放](../sim/rekey/README.md)。静态标定的两组测试另依赖反馈消融批次的清单和原始协议。保留结果目录旁的代码以及上游 `sim/pilots/`、`sim/tool_costs/`、`dataset/common/` 和 `dataset/costs/` 中的模块。

恢复后在项目根目录执行只读检查。检查期间不要设置 `PYTHONOPTIMIZE`，也不要运行生成结果的主程序。

```powershell
$env:PYTHONHASHSEED = '0'
$env:REKEY_BATCH = 'result_key_v2_20261221'
python -B -X utf8 -m experiments.feedback_ablation_20261224.verify batch
python -B -X utf8 -c "from experiments.static_recalibration_20261224 import evaluate as e; assert __debug__; assert e.r.read(e.HIST/'protocol.json')['reference_protocol']==e.r.digest(e.r.OUT/'protocol.json'); assert all(e.check_sources(e.HERE/t)['params']==e.r.read(e.HERE/t/'test/frozen.json')['params'] and e.r.digest(e.HIST/'SHA256SUMS')==e.r.read(e.HERE/t/'test/frozen.json')['history_manifest'] for t in ('batch','margin20'))"
```
