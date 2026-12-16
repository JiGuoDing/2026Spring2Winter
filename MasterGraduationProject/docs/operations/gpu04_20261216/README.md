# gpu04 数据集与远程工具使用说明

2026-12-16 在 gpu04 部署并从本机验证。原始数据保留在 gpu3090。日常使用远程工具只需要连接 gpu04，需要模型推理时再使用 gpu02。

## 从本机复验

在项目根目录 `MasterGraduationProject` 打开 PowerShell，使用已配置的 `gpu04` SSH 别名。脚本会建立临时本机回环端口、通过 SSH 获取访问凭据并复用 HTTP 连接，退出时关闭隧道。无需配置共享跳板机免密，也无需另开端口。联调需要本机 Python 已安装 numpy、tokenizers 和 onnxruntime，并保留本地实验三数据和编码模型作为对照。

```powershell
$dir = "dataset/darp_eval/exp3_multiscene"
$out = Join-Path $env:TEMP ("gpu04-check-" + (Get-Date -Format "yyyyMMdd-HHmmss"))
python -B "$dir/check_gpu04.py" --out "$out"
Get-Content "$out/report.json" -Raw
```

[联调脚本](../../../dataset/darp_eval/exp3_multiscene/check_gpu04.py) 只验证两条受控事件和固定查询，不请求大语言模型。首次接入时 SSH 建连、模型加载和连接预热均可能较慢。网络超时时先用 `ssh -o BatchMode=yes gpu04 hostname` 核对可达性。如果复验目录已存在，请用新时间戳，脚本禁止覆盖旧结果。

## 实验接入方式

[实验三入口](../../../dataset/darp_eval/exp3_multiscene/run_exp3_multiscene.py) 的本地模式保持默认。将来需要远程工具时，在原命令上加 `--gpu04`，并把 `--out` 指向全新目录。远程模式要求 ONNX，不能同时指定 `--no-onnx`。恢复运行时使用同一后端。已通过本机联调验证两类工具和缓存路径，尚未用远程后端跑完整模型实验。

- 本机保留事件编排、版本元数据、权限、缓存与计时。有效命中直接复用。SQL 请求只发送快照标识、权限和语句。知识库请求只发送目录版本摘要、权限、过滤条件、查询文本及返回数量。未找到匹配版本时返回错误，不回退到本地工具。
- gpu04 只提供只读服务。9 个版本快照包含基础库和 8 个事件库。现有知识库支持 15 种文档版本组合，按实验三原有 BM25、ONNX 向量与排序融合逻辑处理。规模化数据库、语料、向量和重排权重已迁移，当前服务不加载规模化后端。
- 远程运行的明细日志 `gpu04_calls.jsonl` 记录请求 ID、类型、客户端调用耗时和服务端处理耗时。自主运行及短流明细通过 `tool_backend=gpu04` 标记，工具耗时使用 `remote_rag_ms`、`remote_sql_ms`，短流另带角色前缀。不要再用原来的生产组件折算脚本处理远程实测。实验一、二仍按原仿真逻辑执行。

## 交付联调结果

[最终报告](verified/report.json) · [客户端记录](verified/gpu04_calls.jsonl) · [服务端匹配记录](verified/server.jsonl) · [迁移审计](AUDIT_LOG.md) · [SHA-256 清单](UPLOAD_SHA256_20261216_gpu3090.txt)

| 固定热请求 | 本地中位数 | 远程中位数 | 远程 P95 | 服务端处理中位数 |
|---|---:|---:|---:|---:|
| SQL 查询 | 0.927 ms | 3.907 ms | 4.185 ms | 1.119 ms |
| 知识库检索 | 0.082 ms | 2.902 ms | 3.190 ms | 0.191 ms |

每类重复 12 次。两端使用同一查询，返回结果逐次一致。P95 取最近秩，小样本下等于本轮最大值。检索包含已预热的编码缓存。热连接健康请求中位数 3.710 ms。客户端外层计时包含序列化、SSH 转发、响应解析和记录开销，与服务端处理时间的差值不能直接当作纯网络时延。校内链路的结果不代表生产网络，也不证明正式实验的加速幅度。

| 受控样例 | 缓存预热后实际请求 | 命中复用 |
|---|---|---|
| 知识库更新 E01 | 1 次检索 | 1 次检索、3 次 SQL |
| 数据库更新 E02 | 1 次 SQL | 2 次检索、2 次 SQL |

两个事件各使用 5 次调用建立初始缓存。更新后合计只发出 2 次查询，8 次命中未访问工具后端。51 条匹配记录包括 20 条 SQL 请求（含禁止语句检查）、17 条检索、13 条健康检查和 1 条表结构请求。联调不使用模型生成回答。

[早期诊断记录](check1/report.json) 保留了 HTTP 响应分段写入时出现的额外等待。交付版本启用响应缓冲和 TCP_NODELAY，避免将该等待当作部署环境固有成本。两轮记录分别保存。

## gpu04 运维

数据目录为 `/data1/jgd/workplace/agent_trace_dataset/`。服务目录为 `/data1/jgd/workplace/agent_tools_20261216/`。活动代码在服务目录的 `app/darp_eval/exp3_multiscene/`，通过链接只读使用数据集。服务使用专属 Python 3.13 环境 `env/`、CPU ONNX 和 2 个推理线程。离线依赖在 `wheels/`。服务仅监听 `127.0.0.1:18764`，凭据文件 `service.auth` 权限为 0600，请勿输出其内容。服务不依赖本机 SSH 会话，服务器重启后需手动启动。

以下命令在登录 `ssh gpu04` 后执行。查看状态或启动时使用[启动脚本](start.sh)，脚本会检查当前进程。

```bash
cd /data1/jgd/workplace/agent_tools_20261216
bash start.sh
tail -n 3 service.log
ps -p "$(cat service.pid)" -o user,pid,etime,cmd
ss -ltn 'sport = :18764'
```

需要停服时，先确认没有实验在使用，并核对实际账号、工作目录、进程命令和连接状态。以下命令仅用于计划内停服，会使新请求暂时不可用。

```bash
cd /data1/jgd/workplace/agent_tools_20261216
pid=$(cat service.pid)
if [[ "$pid" =~ ^[0-9]+$ ]] && [ "$(id -un)" = jgd ] &&
   [ "$(readlink "/proc/$pid/cwd")" = "$PWD" ] &&
   [ "$(ps -p "$pid" -o cmd=)" = "env/bin/python -B -u app/darp_eval/exp3_multiscene/gpu04_service.py" ] &&
   [ -z "$(ss -Hnt 'sport = :18764')" ]; then
  kill -TERM "$pid"
fi
```

复核本次迁移数据时，进入目标数据目录运行以下命令。无错误且退出码为 0 表示清单内文件全部匹配。

```bash
cd /data1/jgd/workplace/agent_trace_dataset
sha256sum --quiet -c ../agent_tools_20261216/UPLOAD_SHA256_20261216_gpu3090.txt
```

本次部署未改动源数据或原实验结果。恢复本地查询时去掉 `--gpu04` 并使用新的输出目录。日后若更换文档或数据库版本，需先确保两端数据与版本标识一致，重新加载服务，再做联调。
