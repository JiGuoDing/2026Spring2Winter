<!-- handoff-v1 {"event":"2026-12-16","id":"gpu04-light","kind":"backfill","parents":["gpu04-copy"],"recorded":"2026-12-16T20:10:22+08:00","sources":["docs/operations/gpu04_20261216/README.md","docs/operations/gpu04_20261216/verified/report.json","dataset/darp_eval/exp3_multiscene/check_gpu04.py"],"status":"联调完成","summary":"本机经 SSH 调用 gpu04，51 个请求均匹配服务器日志。","task":"远程数据与查询服务","title":"接入轻量 SQL 和知识库服务"} -->
# 接入轻量 SQL 和知识库服务

**远程数据与查询服务** · 联调完成 · 补录 · [返回索引](../../README.md)

事件 2026-12-16　记录 2026-12-16T20:10:22+08:00

本机经 SSH 调用 gpu04，51 个请求均匹配服务器日志。

前序　[保留备用原件并完成数据迁移](2026-12-16_远程数据与查询服务_保留备用原件并完成数据迁移_gpu04-copy.md)

## 本次增量

保留本地编排与缓存，经回环端口 18764 使用只读 SQL 快照和检索服务。联调覆盖预热、命中、更新后重查和拒绝非法语句。

## 截至本阶段的任务状态

实验三运行参数 --gpu04 对应轻量模式，不传参数默认本地。早期固定请求与后续配对负载样本不同。

## 下一步与验收

重新接入前核实别名与服务状态，使用新输出目录。不要将远程实测再做本地组件置换。

## 依据

- [README.md](../../../docs/operations/gpu04_20261216/README.md)
- [report.json](../../../docs/operations/gpu04_20261216/verified/report.json)
- [check_gpu04.py](../../../dataset/darp_eval/exp3_multiscene/check_gpu04.py)
