# 实验一正式证据 · 自适应安全复用

2026-12-21 完成。采用业务对象校验、更新暴露预算 1.5 和原轻量反馈门控。三条测试流上，安全复用从每百请求 50.86 次升至 57.20 次，误用从 2.4756 次降至 1.6756 次。详见[设计、试算和正式结果复核](../../../design/research/实验一_自适应安全复用里程碑_2026-12-21/README.md)。这是离散事件仿真，与真实模型端到端实验分开解读。

| 用途 | 文件 |
|---|---|
| 验证期 15 组、全局预算与软件输入 | [验证表](validation.csv) · [运行锁](lock.json) |
| 测试期 15 策略 × 3 流 | [汇总](summary.csv) · [逐流结果](test.csv) |
| 策略与场景差异 | [配对分块区间](intervals.csv) · [按域、负载分组](strata.csv) |
| 每次运行原始指标及逐请求结果 | [原始记录目录](runs/) |
| 复核 | [审计结论](audit.json) · [逐组核对](checks.csv) · [128 项文件摘要](SHA256SUMS) |

### 读数

- `v5_lightweight_feedback` 是原风险参照，`adaptive` 是本次主方案。其余五个 `v4_` 或 `v5_` 策略保留原义。`subject_only` 只改对象判定，`age60`、`age120`、`exposure_only` 只改时效性。`fixed60`、`fixed120` 同时改造对象校验与固定时效。`adaptive_60_cap`、`adaptive_120_cap` 在验证期分别按两种固定时长的误用上限选预算，测试期没有强行对齐误用次数。
- 每组包含一个配置和原始指标 JSON、一份按完成顺序记录的压缩 CSV。用流名、策略和 req_id 定位记录。source 指向原请求，miss 没有来源。unsafe 与 stale 可能同时为 1。配对计算按输入到达顺序重新排列。汇总 P95 是三流各自 P95 的均值。
- 检查代码见[时效策略](../../safe_reuse.py)、[语义先验](../../online_cluster.py)、[事件循环](../../c4_queue_and_runner.py)、[正式入口](../../run_safe_reuse.py)、[逐请求复核](../../audit_safe_reuse.py)、[边界测试](../../tests/test_safe_reuse.py)。旧入口和论文对应表仍可查阅[旧实验一](../v5_ch1/exp1_table1_1.csv)。

### 复核与复现

在 MasterGraduationProject 目录执行。第一组只读复核现有批次。复核器使用原始请求和更新事件重算安全性，核对历史与试算字段、汇总、分组、区间及文件摘要。输入和源文件使用原始字节校验，跨平台检出须留意换行转换。

```powershell
python -B -m sim.audit_safe_reuse
python -B -m unittest discover -s sim/tests -v
```

第二组在新目录独立重跑。正式入口拒绝覆盖已有目录。复现使用 Python 3.14.10、NumPy 2.5.4 和三个本地工作进程。旧批次不需要再次导出。

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$env:MKL_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
$out = Join-Path $env:TEMP ("safe_reuse_" + [guid]::NewGuid().ToString("N"))
python -B -m sim.run_safe_reuse --out $out --workers 3
python -B -m sim.audit_safe_reuse --out $out --export
python -B -m sim.audit_safe_reuse --out $out
```
