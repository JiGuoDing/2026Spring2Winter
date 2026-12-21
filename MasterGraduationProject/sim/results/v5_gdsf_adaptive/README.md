# 实验二正式批次 · 2026-12-21

[研究问题、完整对照和复核报告](../../../design/research/实验二_自适应安全复用与容量管理正式复核_2026-12-21/README.md)　[实验一门控](../v5_safe_reuse/README.md)　[旧实验二](../v5_gdsf/summary.csv)

在自适应门控与 1,082,860 B 总容量下，统一池相对同算法固定分区降低平均前台时延 15.77%，误用多 18 次。同池改进 GDSF 相对覆盖包降低 2.82%，合并 P95 持平。原绝对容量下两项降幅分别为 16.24% 和 2.73%。固定原容量换门控使改进统一池误用减少 62.97%，但平均时延增加 7.29%。上述结果来自长流仿真。

| 用途 | 证据 |
|---|---|
| 输入、容量与时间 | [锁定配置](lock.json) · [完成记录](completion.json) · [旧门控标定](validation_legacy.json) · [新门控标定](validation_adaptive.json) |
| 两套正式原始输出 | [重标定主结果](recalibrated/) · [原绝对容量补充结果](original_bytes/) |
| 统计 | [逐流和合并](summary.csv) · [各参照差值](comparisons.csv) · [配对区间](intervals.csv) · [按域及负载](groups.csv) |
| 复核 | [审计结果](audit.json) · [95 项文件校验](SHA256SUMS) · [容量与工具构成](../../../design/research/实验二_自适应安全复用与容量管理正式复核_2026-12-21/capacity_tool_mix.json) · [旧门控逐流校验](../../../design/research/实验二_自适应安全复用与容量管理正式复核_2026-12-21/history.jsonl) |

## 字段约定

- 每组同名 JSON 和 csv.gz 按测试流、缓存策略区分。逐请求表按到达顺序排列，source 是复用来源请求，miss 为空。unsafe 含静默过期，stale 不重复相加。plan、rag、act 是是否真正发起调用，回答生成由 miss 判断。各阶段 ms 含本阶段等待，等待字段不重复累加。整答命中只产生 fg_ms。
- summary.csv 的 all 行合并 45,000 个请求计算均值和分位，汇总计数直接求和。mgmt_ms 是主机调度测时，独立于仿真前台。final_*_mean 是各流结束时的平均驻留量。comparisons.csv 使用目标减参照，saved_pct 为相对参照的节省率。intervals.csv 采用参照减目标，误用正差代表目标误用更少。
- fixed_gdsf_avoided 和 unified_gdsf_avoided 使用相同的成本改进。cover 为覆盖包，global 和 group 分别只改工具成本为全局和分组均值，residual 只改回答成本。unified_lru_v5 为统一池最近最少使用策略。

## 复核和复现

在 MasterGraduationProject 目录运行。第一组只读，不启动远程服务。[引擎](../../unified_byte_scheduler.py)复用实验一锁定的门控。[正式入口](../../run_adaptive_gdsf.py)与[独立复核](../../audit_adaptive_gdsf.py)分别落盘和核验。另有[旧门控复现](../../check_adaptive_gdsf_history.py)、[驻留峰值和工具分组](../../check_adaptive_capacity.py)与[集成测试](../../tests/test_adaptive_gdsf.py)。

```powershell
$env:PYTHONHASHSEED='0'
$env:OPENBLAS_NUM_THREADS='1'
$env:OMP_NUM_THREADS='1'
$env:MKL_NUM_THREADS='1'
python -B -m sim.audit_adaptive_gdsf
python -B -m sim.check_adaptive_gdsf_history
python -B -m sim.check_adaptive_capacity
```

独立复现实验请保留上述环境变量，使用新目录。三条流各用一个工作进程。两个额外交叉核对入口默认读取本正式目录。校验按原始字节，换行转换也会改变摘要。主机计时、时间戳和压缩头不作为跨批逐字节一致的要求。

```powershell
$out = Join-Path $env:TEMP ('adaptive_gdsf_' + [guid]::NewGuid().ToString('N'))
python -B -m sim.run_adaptive_gdsf --out $out --workers 3
python -B -m sim.audit_adaptive_gdsf --out $out --export
python -B -m sim.audit_adaptive_gdsf --out $out
python -B -m unittest discover -s sim/tests -v
```
