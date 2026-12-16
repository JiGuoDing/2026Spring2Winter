# gpu04 双环境查询服务

[联调结果与限制](RESULTS.md) · [审计汇总](audit_with_timings.json) · [交付文件校验清单](SHA256SUMS.txt)

2026-12-16 已部署。实验三沿用本机的编排、缓存与版本检查，按需经 SSH 调用 gpu04。大语言模型推理仍可使用 gpu02，本次没有发起大语言模型请求。轻量服务和规模化服务独立启动，切换不需要重启服务。轻量服务说明保存在本地项目的 `docs/operations/gpu04_20261216/README.md`。

## 选择后端

| 实验三入口参数 | 执行位置 | 内容 |
|---|---|---|
| 不传远程参数 | 本机 | 原本地工具 |
| `--gpu04` | gpu04 回环端口 18764 | 原轻量快照与检索 |
| `--gpu04-scale` | gpu04 回环端口 18765 | 扩容快照、混合召回、CPU 神经重排 |

在原有 `dataset/darp_eval/exp3_multiscene/run_exp3_multiscene.py` 调用中选择一个参数，使用全新输出目录。两种远程选项互斥，均不可与 `--no-onnx` 同用。远程失败会返回错误，不切回本地。规模化请求日志为 `gpu04_scale_calls.jsonl`。新结果不能再代入本地工具耗时置换公式。接口支持自主模式与短流模式，本轮只联调了受控路径。

## 从本机复核

在项目根目录打开 PowerShell。第一组命令只审计已保存的最终记录，不向模型或服务发起新业务请求。

```powershell
$e = "dataset/darp_eval/exp3_multiscene"
$delivery = "docs/operations/gpu04_scale_20261216"
python -B "$e/audit_gpu04_scale.py" "$delivery"
python -B -m unittest discover -s "$e" -p "test*.py"
python -B "$e/verify_exp3_multiscene.py"
```

需要重新联调时，确认 gpu04 有足够 CPU、内存和磁盘余量，在独立时间戳目录串行执行下方命令。要求本机可通过 `ssh gpu04` 登录。每次验证都在新的目录写日志，不能复用已有输出目录。以下操作会运行向量编码和重排，不会请求大语言模型。

```powershell
$e = "dataset/darp_eval/exp3_multiscene"
$r = Join-Path $env:TEMP ("gpu04-scale-" + (Get-Date -Format "yyyyMMdd-HHmmss"))
python -B "$e/verify_gpu04_scale.py" --out "$r/verified"
python -B "$e/bench_gpu04_tools.py" --out "$r/load" --workers 1 2 4 --repeats 2
python -B "$e/audit_gpu04_scale.py" "$r"
```

审计程序针对本次 18 事件、288 个计量请求的固定方案，按调用顺序复核，并按请求 ID 与两端最近的服务日志匹配。首次生成审计需访问 gpu04，应紧接联调执行。已有 `verified/*_server.jsonl` 时使用本地证据。并发日志读取兼容同一行连接的多个 JSON 对象。若只测单个事件，可在验证命令末尾加 `--events E01`，此时无需运行完整审计。

## 数据和代码

- **隔离**　gpu04 使用 `/data1/jgd/workplace/agent_scale_20261216`，启动脚本为 [start.sh](start.sh)。代码在 `app/darp_eval/exp3_multiscene/`，服务复用同级 `agent_tools_20261216/env` 的用户级 Python 3.13.5 环境。轻量服务进程可独立运行，规模化服务依赖该 Python 环境及原数据集文件。服务无需使用计算 GPU。
- **SQL**　`build_scaled_sql.py` 从实验三基础库复制出新库。把压测库 40 张事实和日志表的 444 万条记录移到四年前的日期，扩展日期维，增设独立主键范围，保留源规模库的 234 个索引。其他快照复用新库副本并应用各自的原业务行。9 个库各 4,490,180 行，共约 10.93 GiB，见 [逐库 SHA-256](sql_build.json)。逐表比较每个快照原始主键范围内的全部业务行，并检查历史日期映射、SQLite 外键约束与 quick_check。历史扩容是合成背景，不能据此解释历史年份或无时间范围的任意查询。
- **RAG**　`scaled_retrieval.py` 校验语料和向量文件哈希，以 `doc_id@vN::chunk_id` 对齐。100,170 个已存向量中取版本 1 的 90,910 个背景片段，叠加按实验三事件生效的现行文档。背景子主题由向量与主题描述相似度派生，区域优先取原文标记，门店主题的合成范围按文档 ID 稳定分配。这些标签用于实验检索，不能作为真实用户权限。原权限字段保持不变，按请求级别过滤。工具按实验角色执行，不提供生产级用户身份管理或 SQL 行级授权。
- **排序**　现行与背景两组分别在过滤后执行 BM25 和稠密召回，各路最多 30 个，按倒数排名融合。两组分别最多取 6 和 12 个，用 `bge-reranker-v2-m3` 量化 ONNX 交叉编码模型评分。每文档最多 2 个片段。默认前 8 个结果中，优先选至多 2 个符合条件的现行片段，其余按神经分数填充。预热与后续查找使用同一动态文档范围，另计固定背景版本标识。替换数据或模型后应开启新进程与新输出目录。
- **运行证据**　`integration/` 为首次试验，`verified/` 为最终联调，`load/` 为配对负载测试，`light_recheck/` 为轻量回归。原稿、正式实验结果和原数据目录均保留。远端 `pilot/` 保留首次试验的检索代码。

## 运维和回退

登录 gpu04 后查看状态。启动脚本检测已有 PID，重复执行不会刻意启动第二份服务。启动需等待知识库加载完成，以日志中对应新 PID 的 ready 消息为准。服务未注册为系统启动项，重启服务器后需手动启动。

```bash
cd /data1/jgd/workplace/agent_scale_20261216
bash start.sh
tail -n 5 service.log
ps -p "$(cat service.pid)" -o user,pid,etime,cmd
ss -ltn 'sport = :18765'
```

服务仅通过本机回环和 SSH 隧道访问，连接凭据保存在服务目录的 `service.auth`，不要打印或共享该文件。客户端自动创建和释放隧道。切回轻量模式只需改用 `--gpu04`，无需停止进程。如确需停服，应先确认实验已结束，再核对下列条件。停服后规模化入口将不可用。

```bash
cd /data1/jgd/workplace/agent_scale_20261216
pid=$(cat service.pid)
cmd="/data1/jgd/workplace/agent_tools_20261216/env/bin/python -B -u app/darp_eval/exp3_multiscene/gpu04_service.py --scale"
if [[ "$pid" =~ ^[0-9]+$ ]] && [ "$(id -un)" = jgd ] &&
   [ "$(readlink "/proc/$pid/cwd")" = "$PWD" ] &&
   [ "$(ps -p "$pid" -o args=)" = "$cmd" ] &&
   [ -z "$(ss -Hnt 'sport = :18765')" ]; then
  kill -TERM "$pid"
fi
```

如需复建，使用新的用户目录并预留至少两套快照所需容量。部署时在新目录的 `app/` 只读引用原数据根目录中的 db、embeddings、knowledge、costs。在 `app/darp_eval/exp3_multiscene/` 放置 build_scaled_sql.py、exp3_engine.py、gpu04_service.py 和 scaled_retrieval.py，引用原事件目录中的 docs 与 SCHEMA_CONTRACT.json。使用上述隔离环境执行 `build_scaled_sql.py <原数据根目录> <新目录>/app/darp_eval/exp3_multiscene/db`，目标 db 必须不存在。核对清单后再配置独立的服务路径、端口和客户端。不要在运行中的目录重建快照。
