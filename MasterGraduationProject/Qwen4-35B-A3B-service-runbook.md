# Qwen4-35B-A3B 单卡推理服务启动与运维手册（gpu02）

> 交接文档 · 最后实测更新：2026-12-29 · 适用主机：实验室共享服务器 gpu02
> 目的：让另一个 Agent 或运维人员用与当前完全一致的方式启动并验证该服务。
> 推荐做法：直接调用 gpu02 上已备好的启动脚本 `~/qwen4/start_qwen4.sh`（第三节给出其默认参数，第四节给出不依赖脚本的等价原始命令）。

---

## 一、文档生成时的服务快照（仅供参考，PID/卡号会变化）

| 项目 | 值 |
|---|---|
| 服务地址 | `127.0.0.1:8012`（仅本机回环，不对外监听） |
| 模型名（OpenAI API 的 `model`） | `qwen4-35b-a3b` |
| 模型权重 | `/data1/models/Qwen4-35B-A3B-FP8`（公共只读目录） |
| 实际使用 GPU | GPU 0（启动脚本自动选了当时完全空闲的卡；实测占用约 46.8 GiB） |
| 进程 | API 主进程 PID 1918723，EngineCore PID 1918908；pidfile `~/qwen4/run/qwen4_8012.pid` |
| 服务日志 | `~/qwen4/logs/qwen4_8012_20261229_121336.log` |
| 后端 | vLLM `0.36.0`；venv `~/venvs/vllm-qwen4` |
| 上下文/输出 | `max_model_len=65536`；服务端输出上限 16,384 tokens（`GEN_MAX=16384`） |
| 并发配置 | `max_num_seqs=8`；`gpu_memory_utilization=0.98`；KV 可用 6.88 GiB = 212,571 tokens |
| 加速特性 | MTP 投机解码 1 token；非 eager（启用 CUDA graph）；无 `--enforce-eager` |
| 此刻状态 | `/health` 返回 200；GPU 1/2/3 均空闲（各约 1 MiB） |

> 重要：**当前已经有一个服务实例在 8012 端口运行**。先按第五节检查状态；不要再启动第二个 8012 实例（启动脚本检测到端口占用或 pidfile 存活会直接中止）。如果确实要重启，先按第六节停止再启动；换端口用 `PORT=<端口号>`。

---

## 二、环境事实与前置条件（gpu02 已装好，无需安装）

### 2.1 连接方式

- 跳板机：`jiguoding@114.212.10.38:22`（本机 SSH 公钥免密）
- gpu02：`jgd@10.0.0.13:22`（经跳板机直通）

```bash
ssh -o BatchMode=yes -o ConnectTimeout=10 -J jiguoding@114.212.10.38 jgd@10.0.0.13
# 或非交互执行单条命令：
ssh -o BatchMode=yes -J jiguoding@114.212.10.38 jgd@10.0.0.13 "<命令>"
```

- 服务器**没有直连外网**；本服务全部使用本地权重与本地 venv，**不需要网络**。
- 所有操作以 `jgd` 用户进行；`sudo`、Docker、修改系统配置均不需要，也**不要**使用。

### 2.2 硬件与驱动（2026-12-28/29 实测）

| 项目 | 值 |
|---|---|
| GPU | 4 × NVIDIA RTX A6000 48GB（`49140 MiB`/卡，sm_86，Ampere） |
| 驱动 | `620.70.10`，`CUDA UMD Version: 13.5`；`/usr/local/cuda` 为 nvcc 13.5 |
| 内存 | 约 503 GiB，可用 400+ GiB |
| 磁盘 | `/`（home 分区）约 100+ GiB 空闲；`/data1` 只读挂载公共模型 |
| 系统 | Ubuntu 24.04（glibc 2.39），系统 Python 3.12 |

> 旧技能文档里“驱动 575.57.08 / CUDA 12.9 上限、只能装 vLLM 0.32.0+cu129”的说法已过时；2026-12-29 当前驱动支持 CUDA 13.x，vLLM 0.36.0 可直接使用。

### 2.3 软件环境（已准备，勿重装或修改）

| 路径/项目 | 内容 |
|---|---|
| `~/venvs/vllm-qwen4` | Qwen4 专用 venv：vLLM `0.36.0`、torch `2.14.0+cu130`、transformers `5.27.1`、tiktoken `0.14.0`、torchcodec `1.0.0` |
| `~/venvs/vllm-g4` | 旧 Gemma 4 专用环境（vLLM 0.32.0+cu129 等），**不要改动** |
| `~/venvs/sglang`、`~/g4` | 旧环境与脚本，**不要改动** |
| `~/wheels/qwen4-cu132/` | 离线 wheel 包（200 个 Linux wheel + `requirements-linux.txt`）与 `~/wheels/wheels-qwen4-cu132.tar` |
| `/data1/models/Qwen4-35B-A3B-FP8` | **本服务唯一应使用的权重**（FP8，56.03 GiB，公共只读；不要写入、不要改权限） |
| `/data1/models/Qwen4-35B-A3B` | BF16 原版（106 GiB）；把 PLE 卸载到内存后卡上主干仍约 72.7 GiB，**单卡 48GB 放不下，不要使用** |
| `~/qwen4/start_qwen4.sh` | 带安全检查的推荐启动脚本（默认值即本文第三节配置） |
| `~/qwen4/stop_qwen4.sh` | 只停止自己的服务实例（核对 pidfile、cmdline、会话 PGID） |
| `~/qwen4/bench_qwen4.py` | 长上下文、输出上限、并发、速度基准脚本（标准库） |
| `~/qwen4/test_qwen4_service.py` | 8 路混合压测验收脚本（标准库） |
| `~/qwen4/README.md` | 运维说明（配置、实测、日志索引） |
| `~/qwen4/logs/` | 启动/运行日志、压测与基准日志 |
| `~/qwen4/run/` | `qwen4_<port>.pid`、`qwen4_<port>.pgid` |

所需依赖已安装；如 venv/脚本丢失、或换机器需要从零重建，见技能 `gpu-inference-service` 的 `reference/setup-from-scratch.md`（Qwen4 离线 wheel 安装步骤），不要就地改动旧环境。

---

## 三、默认启动方式（推荐，与当前服务一致）

### 3.1 一条命令启动

```bash
ssh -o BatchMode=yes -J jiguoding@114.212.10.38 jgd@10.0.0.13 "~/qwen4/start_qwen4.sh"
```

或者在 gpu02 的 `jgd` shell 中直接运行 `~/qwen4/start_qwen4.sh`。

启动脚本会自动：

1. 检查 `~/venvs/vllm-qwen4/bin/vllm` 和模型 `config.json` 存在；
2. 检查 `PORT`（默认 8012）未被监听、对应 pidfile 没有存活实例；
3. 通过系统随机分配一个空闲的本地端口作为 `--master-port`（仅内部使用），并再次确认空闲；
4. 自动选择**第一张完全空闲的 GPU**：`memory.used < 1024 MiB` **且** `nvidia-smi --query-compute-apps` 中该卡没有任何计算进程；若没有完全空闲卡则直接中止，不会抢占；
5. 校验只指定了一个物理 GPU，并导出 `CUDA_VISIBLE_DEVICES=<该卡>`；
6. 把所有缓存、临时文件、HF 目录都指向 `~/qwen4/` 下（不污染其他目录），`PYTHONDONTWRITEBYTECODE=1`（避免在模型目录生成 `__pycache__`）；
7. 用 `setsid nice -n 10` 启动 vLLM（独立会话，便于之后安全停止），写日志、pidfile、PGID 文件；
8. 每 10 秒探测 `http://127.0.0.1:$PORT/health`，最多等 `WAIT_SECS` 秒（默认 3600）；就绪后打印 `/v1/models`；进程中途退出则打印最后 60 行日志并失败退出。

正常启动耗时约 **1.5–2.5 分钟**（权重 33 个分片若在系统页缓存中约 25–60 秒加载；冷缓存首启可能 5–8 分钟）。若 15 分钟仍未就绪，先看日志确认是否还在做首次 Triton 编译，再决定是否等待（默认等待 3600 秒）。

### 3.2 脚本默认参数（即当前服务的有效配置）

`start_qwen4.sh` 默认值：

```
CARDS=auto
PORT=8012
SERVED=qwen4-35b-a3b
MODEL=/data1/models/Qwen4-35B-A3B-FP8
VENV=$HOME/venvs/vllm-qwen4
MAXLEN=65536
MAXSEQS=8
GPUUTIL=0.98
EAGER=0
SPEC={"method":"mtp","num_speculative_tokens":1,"index_share_for_mtp_iteration":true}
GEN_MAX=16384
BATCHED_TOKENS=（空，使用 vLLM 默认 2048）
ASYNC=0
PERF_MODE=（空，balanced）
TEXT_ONLY=0（保留视觉编码器）
KVBYTES=（空，由 GPUUTIL 自动决定 KV 预算）
AUTOTUNE=0（即传入 --disable-flashinfer-autotune）
WAIT_SECS=3600
```

等效的 vLLM 启动参数（脚本内部拼出的核心参数，`MASTER_PORT` 为脚本随机选的空闲端口）：

```
vllm serve /data1/models/Qwen4-35B-A3B-FP8 \
  --host 127.0.0.1 --port 8012 --master-port <随机空闲端口> \
  --served-model-name qwen4-35b-a3b \
  --trust-remote-code \
  --tensor-parallel-size 1 \
  --dtype bfloat16 \
  --gpu-memory-utilization 0.98 \
  --max-model-len 65536 \
  --max-num-seqs 8 \
  --kv-cache-dtype auto \
  --disable-flashinfer-autotune \
  --engram-config '{"cpu_offload":true}' \
  --reasoning-parser qwen4 \
  --enable-auto-tool-choice --tool-call-parser qwen4 \
  --speculative-config '{"method":"mtp","num_speculative_tokens":1,"index_share_for_mtp_iteration":true}' \
  --override-generation-config '{"max_new_tokens": 16384}'
```

**必须保持的关键点**（不要漏、不要改）：

- **FP8 权重** `/data1/models/Qwen4-35B-A3B-FP8`；BF16 单卡放不下。
- **`--engram-config '{"cpu_offload":true}'`**：约 19.07 GiB 的 PLE（20B n-gram 表）放在主机 pinned 内存。启动日志应能看到 `Initialized PLE embedding ... weight_device=cpu, pinned=True`。
- **`--kv-cache-dtype auto`（即 bf16）**：A6000（sm_86）不要用 `fp8`/`nvfp4` KV，也不要开 indexer fp8。
- **不加 `--enforce-eager`**（仅排障时临时 `EAGER=1`）：默认启用 `FULL_AND_PIECEWISE` CUDA graph，单流 decode 从 ~20 tok/s 提升到 90–130 tok/s。
- **`--max-model-len 65536`**：prompt + 输出总 token 数上限。
- **`--override-generation-config '{"max_new_tokens": 16384}'`**：服务端输出上限 16K；请求即使传 `max_tokens=32768` 也会被截到 16,384（`finish_reason=length`）。
- **`--gpu-memory-utilization 0.98`**：提高 KV 容量（默认 MTP1 时可用 KV 6.88 GiB / 212,571 tokens），同时仍留有约 2.3 GiB 设备余量。
- **`--speculative-config`（MTP1）**：0.85 GiB 草稿层带来约 +39% 单流 / +45% 4 路短输出吞吐，但会占用 KV 分组（可用 KV 从 287,827 降到 212,571 tokens）。需要更高满窗并发时可 `SPEC=off`（见第八节）。

### 3.3 脚本导出的环境变量（隔离与内存/CPU 约束）

不要漏掉这些设置；它们是共享机隔离的一部分：

```bash
export CUDA_VISIBLE_DEVICES="$CARDS"
export PYTHONDONTWRITEBYTECODE=1
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_DATASETS_OFFLINE=1
export HF_HOME="$HOME/qwen4/hf_cache"
export TMPDIR="$HOME/qwen4/tmp"
export TRITON_CACHE_DIR="$HOME/qwen4/cache/triton"
export TORCHINDUCTOR_CACHE_DIR="$HOME/qwen4/cache/inductor"
export VLLM_CACHE_ROOT="$HOME/qwen4/cache/vllm"
export CUDA_CACHE_PATH="$HOME/qwen4/cache/cuda"
export XDG_CACHE_HOME="$HOME/qwen4/cache/xdg"
export PIP_NO_CACHE_DIR=1 PIP_CONFIG_FILE=/dev/null
export OMP_NUM_THREADS=4     # 共享机克制 CPU 占用
export MAX_JOBS=8            # 编译/加载并行上限
export VLLM_ENGINE_READY_TIMEOUT_S=3600
export VLLM_LOGGING_LEVEL=INFO
export PATH="$HOME/venvs/vllm-qwen4/bin:$PATH"
```

说明：`TMPDIR` 内会出现 vLLM 运行时 socket（如 `vllm_dist_*`）和临时目录，属正常；`/data1/models` 不应出现 `__pycache__` 或 `.pyc`。

---

## 四、不依赖脚本的等价原始启动命令（备用）

仅在 `~/qwen4/start_qwen4.sh` 不可用、或需要把等价命令嵌入其他 Agent 的流程时使用。执行前请先按第五节检查卡况；下面的 `GPU_ID` 必须替换为**当前完全空闲的物理卡号**（不要凭文档写死 0）：

```bash
VENV="$HOME/venvs/vllm-qwen4"
MODEL="/data1/models/Qwen4-35B-A3B-FP8"
PORT="8012"
GPU_ID="<先查卡，填空闲卡号，例如 0>"
MASTER_PORT="$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1]); s.close()')"

mkdir -p "$HOME/qwen4"/{logs,run,tmp,hf_cache,cache/triton,cache/inductor,cache/vllm,cache/cuda,cache/xdg}

export CUDA_VISIBLE_DEVICES="$GPU_ID"
export PYTHONDONTWRITEBYTECODE=1
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_DATASETS_OFFLINE=1
export HF_HOME="$HOME/qwen4/hf_cache" TMPDIR="$HOME/qwen4/tmp"
export TRITON_CACHE_DIR="$HOME/qwen4/cache/triton"
export TORCHINDUCTOR_CACHE_DIR="$HOME/qwen4/cache/inductor"
export VLLM_CACHE_ROOT="$HOME/qwen4/cache/vllm"
export CUDA_CACHE_PATH="$HOME/qwen4/cache/cuda"
export XDG_CACHE_HOME="$HOME/qwen4/cache/xdg"
export OMP_NUM_THREADS=4 MAX_JOBS=8
export VLLM_ENGINE_READY_TIMEOUT_S=3600 VLLM_LOGGING_LEVEL=INFO
export PATH="$VENV/bin:$PATH"

LOG="$HOME/qwen4/logs/qwen4_${PORT}_manual_$(date +%Y%m%d_%H%M%S).log"
setsid nice -n 10 "$VENV/bin/vllm" serve "$MODEL" \
  --host 127.0.0.1 --port "$PORT" --master-port "$MASTER_PORT" \
  --served-model-name qwen4-35b-a3b \
  --trust-remote-code --tensor-parallel-size 1 --dtype bfloat16 \
  --gpu-memory-utilization 0.98 --max-model-len 65536 --max-num-seqs 8 \
  --kv-cache-dtype auto --disable-flashinfer-autotune \
  --engram-config '{"cpu_offload":true}' \
  --reasoning-parser qwen4 --enable-auto-tool-choice --tool-call-parser qwen4 \
  --speculative-config '{"method":"mtp","num_speculative_tokens":1,"index_share_for_mtp_iteration":true}' \
  --override-generation-config '{"max_new_tokens": 16384}' \
  > "$LOG" 2>&1 < /dev/null &
SRV=$!
sleep 2
echo "$SRV" > "$HOME/qwen4/run/qwen4_${PORT}.pid"
ps -o pgid= -p "$SRV" | tr -d ' ' > "$HOME/qwen4/run/qwen4_${PORT}.pgid"
echo "pid=$SRV log=$LOG"
# 等待就绪：
until curl -sS -m 3 -o /dev/null "http://127.0.0.1:${PORT}/health"; do
  kill -0 "$SRV" 2>/dev/null || { echo "server died; tail log:"; tail -n 60 "$LOG"; exit 1; }
  sleep 10
done
echo "READY"
curl -sS "http://127.0.0.1:${PORT}/v1/models"
```

> 仍建议优先使用 `~/qwen4/start_qwen4.sh`：它还会自动校验端口/pidfile/GPU 空闲状态，并统一日志、pid、PGID。若使用原始命令，停止服务请用 `~/qwen4/stop_qwen4.sh 8012`（它同样要求 pidfile、cmdline 含 `$VENV/` 与 `--port 8012`、PGID==PID；不要用 `pkill vllm` 之类的模糊匹配）。

---

## 五、验证启动成功（最小检查）

在 gpu02 上（或经隧道在本机）执行：

```bash
# 1) 健康检查
curl -sS -m 10 -o /dev/null -w "health=%{http_code}\n" http://127.0.0.1:8012/health          # 期望 200

# 2) 模型列表：应包含 id=qwen4-35b-a3b，max_model_len=65536
curl -sS -m 10 http://127.0.0.1:8012/v1/models

# 3) 真实生成（不能只看 health）：应返回非空文本，finish_reason=stop
curl -sS -m 60 http://127.0.0.1:8012/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"qwen4-35b-a3b","messages":[{"role":"user","content":"用一句话说明 MoE 的原理"}],"max_completion_tokens":128,"chat_template_kwargs":{"enable_thinking":false,"reasoning_effort":"off"}}'
```

- 启动日志最后应出现 `Application startup complete.`、`GET /health` 与 `/v1/models` 200；日志中 `Using slow tokenizer`、`max_num_scheduled_tokens is set to 2048 ...` 是正常提示。
- 首次请求某个新 shape 时，日志可能出现一两条 `Triton kernel JIT compilation during inference ...` WARNING（只引入一次延迟尖峰，缓存位于 `~/qwen4/cache/triton`）。
- 确认进程与显存：
  ```bash
  cat ~/qwen4/run/qwen4_8012.pid
  ps -o pid,pgid,etime,rss,args -p "$(cat ~/qwen4/run/qwen4_8012.pid)"
  nvidia-smi --query-gpu=index,memory.used,utilization.gpu --format=csv,noheader
  nvidia-smi --query-compute-apps=pid,used_memory --format=csv,noheader
  ```
  正常默认配置下：被选的卡约 **46.8 GiB** 显存（加载后空闲时约 45.8 GiB，随 KV 弹性扩展到约 46.8 GiB）；EngineCore RSS 约 **21.9 GiB**（其中 PLE 约 19 GiB 在 pinned 主机内存）。其他卡应保持你们未启动服务时的原状（当前 1/2/3 空闲）。

### 本机（非 gpu02）调用

```bash
# 保持本机隧道（另开一个终端，-N 表示不执行远端命令）
ssh -N -L 127.0.0.1:8012:127.0.0.1:8012 -J jiguoding@114.212.10.38 jgd@10.0.0.13
```

```python
from openai import OpenAI
c = OpenAI(base_url="http://127.0.0.1:8012/v1", api_key="EMPTY")
r = c.chat.completions.create(
    model="qwen4-35b-a3b",
    messages=[{"role": "user", "content": "请用三句话说明 MoE 模型。"}],
    max_completion_tokens=16384,
    temperature=0.7, top_p=0.80, top_k=20, presence_penalty=1.5,   # 非思考推荐参数
    extra_body={"chat_template_kwargs": {"enable_thinking": False, "reasoning_effort": "off"}},
)
print(r.choices[0].message.content)
```

字段说明：Chat Completions 推荐用 `max_completion_tokens`（或兼容旧字段 `max_tokens`）；`max_output_tokens` 属于 Responses API（`/v1/responses`），不要在 Chat Completions 里混用。服务端硬上限默认 16,384 tokens（reasoning tokens 也计入）；不传上限时服务端同样以 16,384 作为默认上限。

---

## 六、停止与重启

```bash
# 停止 8012 端口的服务（默认端口）
~/qwen4/stop_qwen4.sh 8012
# 或指定其他端口：
~/qwen4/stop_qwen4.sh <PORT>
```

停止脚本只会向本服务自己的独立会话组发 SIGTERM，发送前核对：

1. pidfile `~/qwen4/run/qwen4_<PORT>.pid` 中的 PID 仍存活；
2. 该 PID 的 `/proc/<pid>/cmdline` 包含 `$HOME/venvs/vllm-qwen4/` 和 `--port <PORT>`；
3. 该进程的 `PGID == PID`（由 `setsid` 创建的独立会话组）。

如果不满足任一条，脚本会 **ABORT**，不会误伤别人；此时不要绕过保护强行 kill，先核对 `ps -p <pid> -o args=`。

停止后核对：

```bash
ss -tln | grep ":8012 " || echo "port 8012 free"
pgrep -af "venvs/vllm-qwen4" || echo "no vllm-qwen4 process"
nvidia-smi --query-gpu=index,memory.used,utilization.gpu --format=csv,noheader   # 自己的卡应回到 1–4 MiB
```

重启就是“停止 → 启动”。**在做任何停止/重启前，确认当前服务是否正在被其他人使用**；测试期间尽量在低峰或与使用者沟通后操作。

---

## 七、完整验收（可选；会占用 GPU 数分钟）

如果只是交班启动，做到第五节即可。需要复核能力/稳定性时使用以下命令（全部在 gpu02 上以 `jgd` 运行；先确认服务已启动，且其他卡空闲）。测试脚本日志写 `~/qwen4/logs/` 时自行重定向。

```bash
PY=~/venvs/vllm-qwen4/bin/python
B=~/qwen4/bench_qwen4.py

# 1) 63K 长输入（3 个埋入校验码，期望全部命中、finish=stop，TTFT ~9s）
PORT=8012 $PY $B longctx 63000 2048 3

# 2) 默认 16K 服务器上限 + 4 路满载（每路 prompt~32K、请求 max_tokens=32768 被截到 16384，
#    强制输出满；实测两轮均 4/4 成功、0 抢占、KV 峰值 ~92%、总耗时 ~206–208s）
PORT=8012 TAG=CHECK $PY $B concout 4 32000 32768

# 3) 8 路混合 10 分钟稳定性压测（2K–16K 输入、输出 512–1024；输出 <16K，受 GEN_MAX 影响）
#    实测 231/231 成功、0 错误、聚合 ~282 tok/s；约 10.5 分钟
PORT=8012 RUN_LONG_CTX=1 LONG_CTX_TOKENS=28000 CONCURRENCY=8 DURATION_SEC=600 \
  $PY ~/qwen4/test_qwen4_service.py
```

预期参考数值（默认配置，2026-12-29 实测）：

- 可用 KV：**6.88 GiB = 212,571 tokens**（vLLM 报告 65,536 满窗并发 3.24x）
- 4 路并发 32K prompt + 16K 满输出（每路 ~48.6K token 足迹，合计 ~194.6K）：
  - 两轮均 **4/4 成功、0 错误、抢占 0**；峰值 `running=4`，KV 峰值 92.9% / 92.1%
  - 每路 completion=16,384、`finish_reason=length`；总计 65,536 tokens
  - 聚合 317.6 / 314.8 tok/s；单路 decode 82–88 tok/s；TTFT 4.8–19.3s；总耗时 206s / 208s
  - **安全条件**：4 路 16K 输出时，每路 prompt 建议 ≤ 约 32K–34K（总足迹 ≤ 约 48–50K）；若 prompt 拉到 48K（即每路 48K+16K=64K 满窗），4 路总足迹 256K 超出 KV，最多约 3 路同时驻留。
- 单流 512-token decode 约 **127.5 tok/s**；4 路并发 384-token 聚合约 **370.4 tok/s**（优化前基线 91.9 / 256.2）。
- 8 路 600s 混合压测：**231/231 成功、0 错**，聚合 282.0 tok/s，p50 TTFT 1.32s，p50 端到端 20.25s。
- 满窗 64K（需 `GEN_MAX=off`、无 16K 截断）：每路 62,383 输入 + 2,048 输出 = 64,431 足迹，3 路同时驻留、0 抢占（51s）；第 4 路排队（第 4 路 TTFT 58s、总耗时 74s）。

**32K 满输出验证**（需要先关闭 16K 上限，且 prompt ≤32K）：

```bash
# 先停服务，再以 GEN_MAX=off 重启
~/qwen4/stop_qwen4.sh 8012
GEN_MAX=off ~/qwen4/start_qwen4.sh
PORT=8012 ~/venvs/vllm-qwen4/bin/python ~/qwen4/bench_qwen4.py maxout 31000 32768
```

实测（GEN_MAX=off 时）：prompt 31,215 + completion 32,768 = 63,983 ≤ 65,536，`finish_reason=length`，TTFT 4.47s，decode 132.1 tok/s，总耗时 252s。验证完如需回到默认 16K 上限，执行 `stop_qwen4.sh 8012` 后直接 `~/qwen4/start_qwen4.sh`。

---

## 八、可选配置（环境变量）与边界说明

不建议随意修改默认；只在有对应需求时覆盖：

| 环境变量 | 默认 | 作用 / 何时改 |
|---|---|---|
| `CARDS` | `auto` | 自动选完全空闲卡；如需指定，必须先用 `nvidia-smi` 确认该卡无进程且显存 <1 GiB，例如 `CARDS=2`。脚本会再次校验，不空闲直接失败 |
| `PORT` | `8012` | 服务端口；换端口时同步更新隧道/客户端 |
| `SERVED` | `qwen4-35b-a3b` | OpenAI API 的模型名 |
| `MAXLEN` | `65536` | prompt+output 总窗口；改大需重新核算 KV |
| `MAXSEQS` | `8` | 最大并发序列数（软件上限；实际受 KV 约束） |
| `GPUUTIL` | `0.98` | 卡上显存预算；无 MTP 时提高到 0.98 使 KV 增至 7.81 GiB/287,827 tokens。不要超过 0.98 |
| `EAGER` | `0` | 仅排障时设 `1`（`--enforce-eager`）；会显著降低速度 |
| `SPEC` | MTP1 JSON | `SPEC=off` 关闭 MTP（KV 增至 287,827 tokens，可 4 路满窗 64K 无抢占，但单流 91.9 tok/s）；MTP2/MTP3 不推荐（见 README） |
| `GEN_MAX` | `16384` | 服务端输出硬上限；`GEN_MAX=off` 关闭上限（可到 32K，需要 prompt≤32K）。合法值：正整数或 off/none/0 |
| `BATCHED_TOKENS` | 空（vLLM 默认 2048） | 8192 可降低 63K prefill TTFT（8.12s）但 KV 降到 194,927、4 路聚合降到 351.9；4096 基本持平。默认不改 |
| `ASYNC` | `0` | 实测无收益；保持 0 |
| `PERF_MODE` | 空（balanced） | `throughput` 实测无收益；保持默认 |
| `TEXT_ONLY` | `0` | 设 `1` 等价 `--language-model-only`：省 0.83 GiB，MTP1 下 KV 8.73 GiB/280,628 tokens（容量可 4 路满窗），但**失去图像/视频输入**；仅纯文本负载使用 |
| `KVBYTES` | 空 | 直接指定 `--kv-cache-memory-bytes`（字节）；与 GPUUTIL 的 KV 预算二选一，一般不用 |
| `AUTOTUNE` | `0` | 设 `1` 去掉 `--disable-flashinfer-autotune`；未测出收益，默认关闭 |
| `MASTER_PORT` | 自动随机空闲端口 | vLLM 内部使用；一般不用指定 |
| `WAIT_SECS` | `3600` | 启动脚本等待 `/health` 的最长秒数 |

常用切换命令示例：

```bash
# 需要完整 32K 输出（prompt 需 <=32K；关闭 16K 上限）
GEN_MAX=off ~/qwen4/start_qwen4.sh
# 需要 4 路满窗 64K 无抢占（关闭 MTP 与 16K 上限）
SPEC=off GEN_MAX=off ~/qwen4/start_qwen4.sh
# 纯文本负载（放弃视觉/图像输入，换更高 KV/并发）
TEXT_ONLY=1 ~/qwen4/start_qwen4.sh
# 固定使用某张已确认空闲的卡
CARDS=2 ~/qwen4/start_qwen4.sh
# 指定停止某端口
~/qwen4/stop_qwen4.sh 8012
```

不可改的约定：

- `--dtype bfloat16`、`--kv-cache-dtype auto`（bf16 KV）、`--engram-config '{"cpu_offload":true}'`、`--tensor-parallel-size 1`、`--trust-remote-code`、reasoning/tool parser `qwen4` 都是本模型单卡运行的必需项。
- 不要换成 `/data1/models/Qwen4-35B-A3B`（BF16）；不要在 A6000 上用 fp8/nvfp4 KV；不要加 `--enforce-eager`（除排障）。
- 不要把输出上限设得小于实际任务需要；16K 上限打满时服务端会返回 `finish_reason="length"`，这不是错误而是截断信号。

---

## 九、常见问题与排错

| 现象 | 原因/处理 |
|---|---|
| 启动脚本报 `ABORT: HTTP port 8012 is already in use` 或 `pidfile ... still running` | 已有服务在运行。用 `curl http://127.0.0.1:8012/health` 确认；如需重启先 `~/qwen4/stop_qwen4.sh 8012`。端口被他人占用则换 `PORT=`，不要动别人 |
| `ABORT: no completely idle GPU found` / `GPU x is not completely idle` | 4 张卡都有人使用或目标卡未真正空闲；等待空卡，或指定明确空闲卡。脚本不会抢卡，绝不能强制清卡 |
| 启动超时 / `SERVER DIED` | 尾巴在 `~/qwen4/logs/qwen4_8012_*.log`。常见：权重路径错、环境未装好、参数错；首次启动可能因 Triton JIT 编译耗时较长（默认等 3600s）。冷缓存加载 33 个分片约 5 分钟 |
| 日志 `Using a slow tokenizer` | Qwen4 参考 tokenizer（`tokenizer_mode=qwen4`）的正常提示，不影响功能 |
| 日志 `max_num_scheduled_tokens is set to 2048 based on speculative decoding settings` | MTP 开启后的正常警告；实测保留默认批处理最均衡 |
| 日志 `Triton kernel JIT compilation during inference: ...` | 首次的新 shape/配置触发一次编译，只造成一次性延迟；后续复用缓存 `~/qwen4/cache/triton` |
| `max_tokens=32768` 却只返回 16,384 tokens且 `finish_reason=length` | 默认 `GEN_MAX=16384` 服务端上限生效；需要 32K 输出时 `GEN_MAX=off` 重启且 prompt ≤32K；Chat Completions 传 `max_completion_tokens`，Responses API 才用 `max_output_tokens` |
| 请求返回 HTTP 400：`maximum context length is 65536 ... prompt contains N input tokens` | prompt 自身超过 64K 窗口；缩短 prompt。窗口是 prompt+output 总计 |
| `max_tokens` 传很大但实际只生成几十/几百 tokens 就 `length` | prompt 占了几乎整个窗口，剩余窗口不足；缩短 prompt，或增大 MAXLEN（要重新预算 KV） |
| 响应很慢、队列变长或 `num_preemptions_total` 增加 | 同时请求总 token 足迹超过 KV（212,571 tokens）。降低并发/缩短 prompt 或输出上限；或 `SPEC=off` 获得 287,827 tokens（4 路满窗）；纯文本可用 `TEXT_ONLY=1` |
| 强制长输出（`ignore_eos=true`）末尾重复/退化 | 超长强制续写的模型行为；正常请求使用推荐采样参数并允许 EOS 停止，不必强制满输出 |
| `vllm` 缺失 / `ABORT: vllm not found` | 确认用的是 `~/venvs/vllm-qwen4`（不是旧环境）；如环境损坏按 `reference/setup-from-scratch.md` 重建 |
| 权重加载 OOM / 启动 OOM | 确认模型是 FP8 版本、`engram cpu_offload` 生效、`GPUUTIL` 未被调得比默认更激进；看日志中 weights/activation/KV 行定位；必要时降 `MAXLEN`/`MAXSEQS` |
| 停止脚本 `ABORT: pid ... cmdline is not our vllm-qwen4 service` | pidfile 对应进程不是本服务（或 PID 已复用）；用 `ps -p <pid> -o args=` 核对，切勿绕过强行 kill 陌生人进程 |
| 模型目录能否写缓存？ | 不要写 `/data1/models`；启动脚本已设 `PYTHONDONTWRITEBYTECODE=1` 并把所有缓存/tmp 指向 `~/qwen4/`。若发现目录里有 `__pycache__`，先告知管理员处理，不要自行删公共目录文件 |

日志位置：`~/qwen4/logs/qwen4_8012_<YYYYMMDD_HHMMSS>.log`（取最新 `ls -t ~/qwen4/logs/qwen4_8012_*.log | head -n1`）。
`/metrics` 可看 `vllm:num_requests_running`、`vllm:num_requests_waiting`、`vllm:kv_cache_usage_perc`、`vllm:num_preemptions_total`。

---

## 十、共享服务器安全规则（必须遵守）

这是多人共用的 GPU 服务器；下面的规则比“把服务跑起来”优先：

1. **只用完全空闲的卡**：显存 `<1 GiB` 且 `nvidia-smi --query-compute-apps` 无该卡进程；必须显式设置 `CUDA_VISIBLE_DEVICES=<单卡>`。`start_qwen4.sh` 已自动执行此检查。严禁占满 4 卡、挤占他人显存、清除或修改他人进程/文件。
2. **只写自己的目录**：本任务只写 `~/qwen4/`、`~/venvs/vllm-qwen4/`、`~/wheels/qwen4-cu132/`。不要写 `/data1/models`、`/tmp`、`/etc`、全局 CUDA 或系统 Python；不要修改 `~/.bashrc`、`pip.conf`、conda、旧 venv（`vllm-g4`、`sglang`）、`~/g4`。
3. **不用 `sudo`、不用 Docker、不改驱动、不启停系统服务**。
4. **只监听 `127.0.0.1`**（脚本已固定），对外访问通过 SSH 隧道；不要绑定 `0.0.0.0`。
5. **不要按进程名模糊杀进程**（`pkill vllm` 等会误伤别人的 VLLM::EngineCore）。停止只用 `~/qwen4/stop_qwen4.sh <PORT>`，它核对 pidfile、cmdline、PGID 后只终止本服务的独立会话组。
6. **长任务用 `setsid`/`nohup` + 日志 + pidfile**（脚本已做）；结束务必停服，确认显存回落、端口释放、无自己的残留进程。
7. **CPU/内存克制**：脚本使用 `nice -n 10`、`OMP_NUM_THREADS=4`、`MAX_JOBS=8`；不要把该服务再多开一份（一个 8012 实例已占一张卡约 46.8 GiB，切勿在另一张空闲卡上随意再起实例占卡；确实需要测试时用完即停）。
8. **运行前先看卡**（`nvidia-smi --query-gpu=index,memory.used,utilization.gpu --format=csv,noheader` 和 `nvidia-smi --query-compute-apps=pid,used_memory --format=csv,noheader`）；如果发现目标卡在你们启动后被别人占用，脚本/服务会受影响，应立即停掉自己的实例并报告，不能去动别人。
9. 大体积下载/安装前先 `df -h ~` 确认空间（当前 home 分区约 100 GiB 可用）；本服务无外网依赖，无需下载。
10. 不确定的操作先只读检查；不要删除任何你自己之外的目录或文件。

---

## 十一、附录：相关文件与命令速查

在 gpu02 上：

| 文件/目录 | 说明 |
|---|---|
| `~/qwen4/start_qwen4.sh` | 推荐启动脚本；默认 = 本文第三节配置 |
| `~/qwen4/stop_qwen4.sh` | 安全停止脚本 |
| `~/qwen4/bench_qwen4.py` | 基准/验收：`info`、`speed`、`parity`、`longctx`、`maxout`、`boundary`、`fullwin`、`concout` |
| `~/qwen4/test_qwen4_service.py` | 8 路混合压测验收 |
| `~/qwen4/README.md` | 完整运维说明（配置对比、实测数据、日志索引） |
| `~/qwen4/logs/` | 启动日志、压测日志（`final_genmax16k_4x16k*.log` 等） |
| `~/qwen4/run/` | pid/PGID 文件 `qwen4_<port>.pid` / `.pgid` |
| `~/venvs/vllm-qwen4/` | Qwen4 独立 venv（勿改旧环境 `vllm-g4`） |
| `/data1/models/Qwen4-35B-A3B-FP8/` | 只读模型权重 |

速查：

```bash
# 看服务是否在
curl -sS -m 5 http://127.0.0.1:8012/health
# 看当前卡况
nvidia-smi --query-gpu=index,memory.used,utilization.gpu --format=csv,noheader
nvidia-smi --query-compute-apps=pid,used_memory --format=csv,noheader
# 启动 / 停止 / 日志
~/qwen4/start_qwen4.sh
~/qwen4/stop_qwen4.sh 8012
L=$(ls -t ~/qwen4/logs/qwen4_8012_*.log | head -n1); tail -n 50 "$L"
# 从本机建隧道
ssh -N -L 127.0.0.1:8012:127.0.0.1:8012 -J jiguoding@114.212.10.38 jgd@10.0.0.13
```

> 给其他 Agent 的最短指令可写：
> “连接到 gpu02（`ssh -J jiguoding@114.212.10.38 jgd@10.0.0.13`），确认 8012 未在运行且有一张完全空闲卡后，执行 `~/qwen4/start_qwen4.sh`，等待其输出 READY；再用 `curl http://127.0.0.1:8012/v1/models` 与一条 `/v1/chat/completions` 真实生成确认服务可用。不要改动任何系统/他人配置；测试完成后用 `~/qwen4/stop_qwen4.sh 8012` 停止。”
