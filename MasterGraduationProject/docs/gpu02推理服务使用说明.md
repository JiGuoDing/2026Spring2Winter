# gpu02 推理服务使用说明（Gemma-4 / Qwen3.8 双模型）

访问手册。服务跑在实验室公用 GPU 服务器 gpu02 上，只监听回环地址。对外访问有两条路径：跳板机上的常驻端口转发（任何机器可用，主路径），以及本机 SSH 隧道（仅本机，备用）。

最后核对时间：2026-11-30 09:40（**服务已停止**：Qwen3.8-27B 已关、跳板机转发已关、本机无隧道；模型目录已是标准路径，重启命令见 §0 与 §14.5）。

---

## 0. 当前部署与模型切换

两个模型共用同一套基础设施（gpu02 的 8000 端口、跳板机 38000 转发、同一把 API key），**同一时间只能跑一个**。

| 模型 | `model` 名 | 启动器 | 上下文 | 实测速度 | 特点 |
|---|---|---|---|---|---|
| Gemma-4-26B-A4B | `gemma-4-26b-a4b` | `~/g4/start_gemma26.sh` | 262144 | ≈116 tok/s | MoE（26B 总 / 4B 激活），思考只有开关 |
| Qwen3.8-27B | `qwen3.8-27b` | `~/g4/start_qwen38.sh` | 262144 | ≈24.5 tok/s | 稠密混合注意力，三档思考等级，XML 工具调用 |

切换就是停一个、起另一个：

```powershell
ssh gpu02 "~/g4/stop_gemma.sh 8000"     # 通用停止脚本，按端口兜底，两个模型都能停
ssh gpu02 "~/g4/start_qwen38.sh"        # 或 ~/g4/start_gemma26.sh
```

**下文 §1–§13 以 Gemma 为例**（访问链路、隧道、鉴权、排错对两个模型完全通用），Qwen 的差异集中在 §14。

---

## 1. 速查表

| 项目 | 值 |
|---|---|
| 访问地址（任意机器） | `http://114.212.10.38:38000/v1` |
| 访问地址（本机备用） | `http://127.0.0.1:8000/v1`，需先建本机隧道 |
| 模型名（`model` 字段） | `gemma-4-26b-a4b` |
| 是否需要 key | 需要，`Authorization: Bearer <key>` |
| key 存放（服务器） | `~/g4/api.env`（600 权限，仅本人可读） |
| key 存放（笔记本） | `dataset/.env.gpu02`（已被 `.gitignore` 排除） |
| 健康检查（免鉴权） | `GET /health` |
| 满上下文并发 | 262144 长度请求可同时服务 6.05 个 |

---

## 2. 访问链路

**主路径（任何机器可用）**：

```
任意客户端（笔记本 / 另一台机器）
    │  http://114.212.10.38:38000/v1  + Authorization: Bearer <key>
    ▼
跳板机 114.212.10.38:38000（用户态 ssh 监听，绑 0.0.0.0）
    │  ssh -N -L 0.0.0.0:38000:127.0.0.1:8000 jgd@10.0.0.13
    ▼
gpu02 127.0.0.1:8000（vLLM 只绑回环）
```

**备用路径（仅本机）**：`127.0.0.1:8000`（本机 ssh 的 `LocalForward`）→ ProxyJump 跳板机 → gpu02 回环 8000。

关键点：服务本身没有绑 `0.0.0.0`，暴露到网络的是跳板机上那个**普通用户进程**的监听。它不需要 root，也不需要改跳板机 sshd 的 `GatewayPorts`（实测该项为默认 `no`，但那管的是 sshd 自己创建的反向监听，管不到用户态 `ssh -L`）。

---

## 3. 服务配置（当前生效值）

| 参数 | 值 | 说明 |
|---|---|---|
| 模型路径 | `/data1/models/gemma-4-26B-A4B-it` | 48.07 GiB bf16，MoE 128 专家激活 8，30 层 |
| 显卡 | 1、3 号卡 | 0 号（约 20.9 GiB）和 2 号（约 14.5 GiB）被他人占用 |
| 张量并行 | `--tensor-parallel-size 2` | 49 GB 单卡 48 GB 装不下 |
| 上下文 | `--max-model-len 262144` | KV 池 1,585,707 tokens，满上下文并发 6.05x |
| 精度 | bf16 权重 + bf16 KV | sm_86 无 FP8 KV 路径，设 fp8 会启动失败 |
| 显存 | `--gpu-memory-utilization 0.90` | 实测每卡约 43.1 GiB（权重 24.3 + KV 18.09 + 激活/CUDA graph） |
| 并发 | `--max-num-seqs 32` | |
| 多模态 | 关闭 | `--limit-mm-per-prompt {"image":0,"video":0}`，纯文本 |
| 前缀缓存 | 开启 | 相同前缀第二次请求走命中 |
| 监听 | `127.0.0.1:8000` | |
| 认证 | `VLLM_API_KEY` 环境变量 | 不走命令行参数，避免出现在 `ps` 里 |
| 思考解析 | `--reasoning-parser gemma4` | 开启思考时 `reasoning` 与 `content` 分离 |
| 工具调用 | `--enable-auto-tool-choice --tool-call-parser gemma4` | 缺这两项时，带 `tools` + `tool_choice=auto` 的请求直接 400 |
| 用量明细 | `--enable-prompt-tokens-details` | 关闭时 `usage.prompt_tokens_details` 恒为 `null`，客户端读不到 `cached_tokens`，缓存命中率会一直显示 0 |

实测性能：单流解码约 **116.5 tok/s**；30k prompt 冷启 4.6 s、命中缓存 0.22 s；250k prompt 冷启 136 s、命中缓存 1.0 s。冷启动约 165 s（首次）／45 s（编译缓存命中）。

### 3.1 已实测的能力矩阵

| 能力 | 状态 | 备注 |
|---|---|---|
| 普通对话 | 通过 | |
| 流式（`stream: true`） | 通过 | delta 里 `reasoning` 与 `content` 分离，正常收 `[DONE]` |
| 思考开关（`reasoning_effort`） | 通过 | 任意非 `none` 值等价，只有开/关 |
| 思考 token 预算（`thinking_token_budget`） | 通过 | 实测 20 → `reasoning_tokens=20`，按预算截断 |
| 工具调用（`tools` + `tool_choice: auto`） | 通过 | 返回 `finish_reason=tool_calls` |
| 并行工具调用 | 通过 | 一次返回 2 个 `tool_calls` |
| 工具结果回填（`role: "tool"`） | 通过 | 完整 agent 循环可跑通 |
| 单请求缓存用量（`usage.prompt_tokens_details`） | 通过 | 实测同 prompt 第二次 `cached_tokens=12000 / created_cache_tokens=0`，首次相反 |
| 指定工具（`tool_choice` 为对象） | 接受但模型可能不遵守 | 服务端不报错，模型仍可能一次调用多个 |
| 结构化输出（`response_format: json_schema`） | 通过 | 返回符合 schema 的 JSON |
| 多轮带 reasoning 历史 | 通过 | 服务端接受 `reasoning`/`reasoning_content` 字段 |
| API key 鉴权 | 通过 | 无 key 401 |

---

## 4. 启停（在笔记本上一条命令完成）

```bash
# 启动（参数已固化，不需要再传）
ssh gpu02 "~/g4/start_gemma26.sh"

# 停止
ssh gpu02 "~/g4/stop_gemma.sh 8000"

# 看是否在跑
ssh gpu02 "nvidia-smi --query-gpu=index,memory.used --format=csv,noheader; ss -tln | grep 8000"
```

- 启动器会自动查卡（目标卡已用显存 > 2 GB 直接退出）和查端口（被占直接退出），然后等 `/health` 最多 15 分钟，失败时打印日志尾部。
- 日志：`~/g4/logs/gemma_8000_<日期>_<时间>.log`
- pid 文件：`~/g4/run/gemma_8000.pid`

**不用时务必停掉**，否则 1、3 两张卡各约 44 GB 一直被占，别人无法使用。

### 4.1 完整关闭（三层都要停）

```powershell
# 1) gpu02 上的 vLLM（释放显存）
ssh gpu02 "~/g4/stop_gemma.sh 8000"

# 2) 跳板机上的转发（关掉对外端口，否则 38000 仍暴露）
ssh jiguoding@114.212.10.38 "~/gpu02_forward/stop_forward.sh"

# 3) 本机备用隧道（如果开着）
#    关掉运行 ssh -N gpu02-tunnel 的窗口，或结束该 ssh 进程
```

验证三处都干净：

```powershell
ssh gpu02 "nvidia-smi --query-gpu=index,memory.used --format=csv,noheader; ss -tln | grep 8000"
ssh jiguoding@114.212.10.38 "ss -tln | grep 38000"
netstat -ano | Select-String ':8000'
```

期望：卡 1、3 回到 4 MiB 左右，两个端口都没有输出，`pgrep -af 'vllm serve'` 为空。

关闭不影响 API key：重新启动时 key 仍然有效，不需要重新生成。

---

## 5. 访问方式

### 5.1 主路径：跳板机转发端口（任何机器可用）

跳板机上有一个**带自动重连的守护进程**，把 `0.0.0.0:38000` 转发到 gpu02 的回环 8000。

```powershell
# 启动 / 停止 / 查看
ssh jiguoding@114.212.10.38 "~/gpu02_forward/start_forward.sh"
ssh jiguoding@114.212.10.38 "~/gpu02_forward/stop_forward.sh"
ssh jiguoding@114.212.10.38 "ss -tln | grep 38000"

# 从任意机器验证
curl.exe -s -o NUL -w "%{http_code}" http://114.212.10.38:38000/health
```

行为特性：

- 监听由**普通用户进程**创建，不需要 root，也不改跳板机 sshd 配置；
- **断线自动重连**：`supervise_forward.sh` 守护循环在 ssh 退出后按 5→10→20→40→60 秒退避重连；稳定运行超过 2 分钟会把退避重置回 5 秒（实测 kill 掉子进程后 15 秒内自动恢复）；
- 跳板机重启后不会自动恢复（未加 `@reboot`），需要重跑一次 `start_forward.sh`；
- gpu02 上重启 vLLM **不影响**这条转发——转发连的是 gpu02 的 sshd，不是 vLLM 进程；
- 换端口：`PORT=38001 ssh jiguoding@114.212.10.38 "~/gpu02_forward/start_forward.sh"`；
- 日志：`~/gpu02_forward/logs/forward.log`（连接起止）与 `logs/supervisor.log`（守护进程自身输出）。

### 5.2 备用路径：本机隧道（仅本机）

跳板机转发挂掉时，或不想依赖共享机上的常驻进程时使用。`C:\Users\48520\.ssh\config` 里定义了两个 Host：

```sshconfig
Host gpu02
    HostName 10.0.0.13
    User jgd
    ProxyJump jiguoding@114.212.10.38
    ServerAliveInterval 30
    ServerAliveCountMax 3
    StrictHostKeyChecking accept-new

Host gpu02-tunnel
    HostName 10.0.0.13
    User jgd
    ProxyJump jiguoding@114.212.10.38
    LocalForward 127.0.0.1:8000 127.0.0.1:8000
    ExitOnForwardFailure yes
    ServerAliveInterval 30
    ServerAliveCountMax 3
    TCPKeepAlive yes
```

`gpu02` 用于日常登录（不带端口转发），`gpu02-tunnel` 专用于访问推理服务。分开是为了避免交互式登录时也去抢占 8000 端口。

```powershell
ssh -N gpu02-tunnel
netstat -ano | Select-String ':8000'      # 应看到 127.0.0.1:8000 LISTENING
curl.exe -s -o NUL -w "%{http_code}" http://127.0.0.1:8000/health
```

### 5.3 两条路径的关系

| | 主路径（跳板机 38000） | 备用路径（本机 8000） |
|---|---|---|
| 能用的机器 | 任何能连到 114.212.10.38 的机器 | 仅本机 |
| 依赖 | 跳板机上的常驻 ssh 进程 | 本机的 `ssh -N` |
| 暴露面 | 公网可达，靠 API key 保护 | 仅本机回环 |
| 跳板机重启后 | 需手动重跑 | 不受影响 |
| 同时开启 | 端口不同，互不冲突 | |

---

## 6. 认证

服务设置了 API key，三种情况的行为：

| 请求 | 结果 |
|---|---|
| 无 `Authorization` 头 | `401` |
| 头里是错误 key | `401` |
| 头里是正确 key | `200` |
| `GET /health` | `200`（vLLM 不对 health 鉴权，只暴露服务状态） |
| `GET /metrics` | `200`（同样不鉴权；主路径下**公网可达**，只有计数类统计，不含 prompt 内容） |

key 由 `head -c 32 /dev/urandom | base64` 生成，只存在于两处：服务器 `~/g4/api.env` 和本地 `dataset/.env.gpu02`。文档、日志、命令行里都没有它的明文。

### 轮换 key

```powershell
# 1) 服务器上删除旧 key 并重新生成
ssh gpu02 "rm -f ~/g4/api.env && bash ~/g4/setup_auth.sh"
# 2) 重启服务让新 key 生效（停机约 1 分钟，冷启动约 3 分钟）
ssh gpu02 "~/g4/stop_gemma.sh 8000; ~/g4/start_gemma26.sh"
# 3) 笔记本上重新取 key，写入 dataset/.env.gpu02 的 LLM_API_KEY 行
scp -o ProxyJump=jiguoding@114.212.10.38 jgd@10.0.0.13:~/g4/api.env "$env:TEMP\api.env"
```

不要把 key 加进 `--api-key` 命令行参数：那样 `ps` 里所有登录用户都能看到。

---

## 7. 调用示例

以下示例默认走主路径 `http://114.212.10.38:38000/v1`；若改用备用路径，把地址换成 `http://127.0.0.1:8000/v1` 即可。

### 7.1 加载 key

```powershell
# PowerShell
$env:LLM_API_KEY = ((Get-Content dataset\.env.gpu02 -Encoding UTF8 |
    Where-Object { $_ -match '^LLM_API_KEY=' }) -split '=', 2)[1].Trim()
```

```bash
# bash
export LLM_API_KEY=$(grep '^LLM_API_KEY=' dataset/.env.gpu02 | cut -d= -f2-)
```

### 7.2 curl

```powershell
curl.exe -s -H "Authorization: Bearer $env:LLM_API_KEY" http://114.212.10.38:38000/v1/models
```

```powershell
$body = '{"model":"gemma-4-26b-a4b","messages":[{"role":"user","content":"用一句话解释 PagedAttention"}],"max_tokens":256,"temperature":0}'
$p = Join-Path $env:TEMP 'req.json'
[System.IO.File]::WriteAllText($p, $body, (New-Object System.Text.UTF8Encoding($false)))
curl.exe -s -H "Authorization: Bearer $env:LLM_API_KEY" -H "Content-Type: application/json" --data-binary "@$p" http://114.212.10.38:38000/v1/chat/completions
```

用文件而不是 `--data-raw` 是为了避免 PowerShell 把中文和引号搞坏。

### 7.3 Python（不装第三方包）

```python
import json, os, urllib.request

key = os.environ["LLM_API_KEY"]
req = urllib.request.Request(
    "http://114.212.10.38:38000/v1/chat/completions",
    data=json.dumps({
        "model": "gemma-4-26b-a4b",
        "messages": [{"role": "user", "content": "你好"}],
        "max_tokens": 256,
        "temperature": 0,
    }).encode(),
    headers={"Content-Type": "application/json",
             "Authorization": f"Bearer {key}"},
)
print(json.loads(urllib.request.urlopen(req, timeout=300).read())
      ["choices"][0]["message"]["content"])
```

装了 `openai` 包的话等价于 `OpenAI(base_url="http://114.212.10.38:38000/v1", api_key=key)`。

### 7.4 标定脚本

`dataset/.env` 里是云端配置，不要动。本地这份单独一份 profile：

```bash
python dataset/tools/run_calibration_from_env.py --env-file dataset/.env.gpu02 --dry-run
python dataset/tools/run_calibration_from_env.py --env-file dataset/.env.gpu02 --limit 5
```

`dataset/.env.gpu02` 内容（key 行自行填写）：

```
LLM_BASE_URL=http://114.212.10.38:38000/v1
LLM_API_KEY=<见文件，勿外传>
LLM_MODEL_SMALL=gemma-4-26b-a4b
LLM_MODEL_LARGE=
```

注意：`LLM_MODEL_SMALL` 实际对应 **26B MoE（激活 4B）**，不是 7B。如果成本表里那一行叫 `local-small-7b`，需要把命名/口径改成与实际模型一致，否则成本对比不可比。

两个实测到的坑：

1. **dry-run 会在「pending 成本行」处 FAIL**。原因是 `LLM_MODEL_LARGE` 为空，成本表的 `api-large-placeholder` 行保持 pending。这与端点地址无关（用 `127.0.0.1:8000` 同样失败）。要么给 `LARGE` 也填一个模型，要么接受该校验报错。
2. **用公网地址时 `local=False`**。脚本用 host 判断本地性（`run_model_calibration.py:222`），`114.212.10.38` 不算 localhost。实际影响只有两处：key 变成必填（已满足）、日志里显示 `local=False`；请求行为不受影响。若以后有依赖 `is_local` 的成本口径，要注意这里。

---

## 8. max_tokens 与上下文

**客户端侧要留输出余量**：如果客户端（如 DSH）把 `contextWindow` 直接配成 262144，长会话可能把 prompt 撑到接近上限，此时 vLLM 算出的剩余输出预算趋近 0。建议客户端 `contextWindow` 配 245760（240K），留 16K 给输出。

**规则**：有效输出上限 = `min(你设的 max_tokens, 262144 − prompt_tokens)`。vLLM 是静默截断而不是报错，只有 prompt 本身超长才返 400。

**速度**：约 116.5 tok/s（单流），即每 1k 输出 token 约 8.6 秒。

| max_tokens | 最坏耗时 | 用途 |
|---|---|---|
| 64–256 | 0.5–2 s | 连通性自检、短问答 |
| **2048** | **17.6 s** | **标定脚本默认值（推荐）** |
| 4096 | 35 s | 较长改写 |
| 8192 | 70 s | 长文生成 |
| 32768 | 281 s | 仅在确实需要万字输出时 |

判定方法：看响应里的 `finish_reason`。频繁出现 `length` 说明触顶，加一档；一直是 `stop` 就不要再加。

**思考模式：只有开关，没有等级**。Gemma 4 不提供 low/medium/high 这类思考等级，也没有 reasoning token 预算参数；只有一个布尔开关，对应模板里的 `<|think|>` 控制 token。

服务已启用 `--reasoning-parser gemma4`，行为如下：

| 请求 | 结果 |
|---|---|
| 不传 `chat_template_kwargs` | 默认关闭。模板会塞一个空 `<|channel>thought\n<channel|>` 把思考通道压掉，`content` 直接是答案 |
| `"chat_template_kwargs": {"enable_thinking": true}` | 思考链进 `reasoning` 字段，`content` 只留最终答案 |

实测同一个问题（`17*23`）：

| 模式 | completion_tokens | content | reasoning |
|---|---|---|---|
| 关闭 | 4 | `391` | 空 |
| 开启 | 222 | `391` | 完整推理链（三种验算方法） |

注意两个后果：

1. **思考 token 计入 `max_tokens`**。上例思考占了 218 token，是答案的 50 倍以上。开思考时 2048 的预算大约只够 2k 的推理过程，长推理任务要相应放大。
2. **返回字段名是 `reasoning`**（不是 OpenAI 的 `reasoning_content`），客户端解析时注意。

多轮对话时不要把历史轮次的 `reasoning` 拼回 messages —— 模型 README 明确要求历史里只保留最终回复。

开启思考的请求体（在普通请求基础上加一个字段）：

```json
{
  "model": "gemma-4-26b-a4b",
  "messages": [{"role": "user", "content": "一个班 40 人，60% 是女生，男生几人？"}],
  "max_tokens": 2048,
  "temperature": 1.0,
  "chat_template_kwargs": {"enable_thinking": true}
}
```

注意这里的 `temperature` 用模型 README 推荐的 1.0；标定实验若需要确定性输出再改 0。

### 7.5 工具调用

服务已开 `--enable-auto-tool-choice --tool-call-parser gemma4`。请求里带 `tools` 时，模型会按 OpenAI 格式返回 `tool_calls`：

```json
{
  "model": "gemma-4-26b-a4b",
  "messages": [{"role": "user", "content": "南京今天天气怎么样？"}],
  "max_tokens": 300,
  "temperature": 0,
  "tool_choice": "auto",
  "tools": [{
    "type": "function",
    "function": {
      "name": "get_weather",
      "description": "查询指定城市的天气",
      "parameters": {
        "type": "object",
        "properties": {"city": {"type": "string"}},
        "required": ["city"]
      }
    }
  }]
}
```

实测返回（节选）：

```json
{"choices":[{"finish_reason":"tool_calls",
  "message":{"content":null,"tool_calls":[{"type":"function",
    "function":{"name":"get_weather","arguments":"{\"city\": \"南京\"}"}}]}}]}
```

注意 `finish_reason` 是 `tool_calls`（不是 `stop`），`content` 为 `null`，参数是 JSON 字符串需要再解析一次。工具结果回填时用 `{"role":"tool","tool_call_id":"...","content":"..."}` 追加到 messages。

**已知限制**：`run_calibration_from_env.py` 只把 `LLM_BASE_URL`、`LLM_API_KEY`、`LLM_MODEL` 三个键转发给子进程，`LLM_MAX_TOKENS_*` 写在 `.env` 里不会生效。当前做法是在 shell 里先设环境变量：

```powershell
$env:LLM_MAX_TOKENS_PLAN = "2048"
$env:LLM_MAX_TOKENS_RESP = "2048"
$env:LLM_MAX_TOKENS_CACHE = "2048"
```

---

## 9. 观测指标（研究用）

`GET /metrics` 暴露 Prometheus 格式指标，可直接用于缓存价值建模与生命周期控制实验。注意这个端点**不需要 key**（vLLM 只对 `/v1/*` 鉴权）；主路径下它随 38000 端口一起暴露到公网，任何人可读这些计数（不含 prompt 内容）。要彻底封住只有两条路：在跳板机上加一层路径过滤代理，或把监听改绑内网 `10.0.0.11`。

| 指标 | 含义 |
|---|---|
| `vllm:prefix_cache_hits_total` / `_queries_total` | 前缀缓存命中 / 查询的 token 数 |
| `vllm:prompt_tokens_cached_total` | 被缓存复用（命中）的 prompt token 数 |
| `vllm:prompt_tokens_by_source_total` | 按来源拆分的 prompt token（区分新算与命中） |
| `vllm:request_prefill_kv_computed_tokens_sum` | 每次请求实际计算的 KV token 数 |
| `vllm:kv_cache_usage_perc` | KV 显存占用比例 |
| `vllm:num_requests_running` / `num_requests_waiting` | 运行中 / 排队请求数 |
| `vllm:time_to_first_token_seconds_*` | 首 token 延迟分布 |
| `vllm:request_num_preemptions_*` | 显存不足导致的抢占次数 |
| `vllm:cache_config_info` | 缓存配置快照（含 `kv_cache_size_tokens`、`kv_cache_max_concurrency`） |

除 Prometheus 指标外，单个请求的响应 `usage.prompt_tokens_details` 也会给出本次的缓存明细（需服务端启动时带 `--enable-prompt-tokens-details`）：

```json
{"prompt_tokens": 12022,
 "prompt_tokens_details": {"cached_tokens": 12000, "created_cache_tokens": 0, "multimodal_tokens": null}}
```

`cached_tokens` 是本次复用到的 token 数，`created_cache_tokens` 是本次新写入缓存的 token 数，两者相加约等于 prompt 长度。客户端算「缓存命中率」通常就是 `cached_tokens / prompt_tokens`。

```bash
curl -s http://114.212.10.38:38000/metrics | grep -E 'prefix_cache|kv_cache_usage'
```

---

## 10. 故障排查

| 现象 | 原因 | 处理 |
|---|---|---|
| `401 Unauthorized` | 没带 key 或 key 过期 | 重新从 `dataset/.env.gpu02` 取；必要时按 §6 轮换 |
| 连接被拒绝 | 隧道没建 | `ssh -N gpu02-tunnel`，再用 `netstat` 确认监听 |
| `http://114.212.10.38:38000` 连不上 | 跳板机转发未启动，或跳板机重启过 | `ssh jiguoding@114.212.10.38 "~/gpu02_forward/start_forward.sh"` |
| 转发启动报「端口 38000 已被占用」 | 有残留 ssh 进程 | 先 `stop_forward.sh`，再 `ss -tlnp \| grep 38000` 确认释放后启动 |
| 主路径偶发超时、备用路径正常 | 跳板机与 gpu02 之间链路抖动 | 守护进程会在 5–60 秒内自动重连；看 `~/gpu02_forward/logs/forward.log` 的 `ssh exited` 记录 |
| 38000 短暂不可达后自己恢复 | 守护进程正在重连，属正常 | 无需干预；连续超过 2 分钟不恢复才手动 `start_forward.sh` |
| `curl` 卡住不返回 | 长 prompt 预填充中 | 250k prompt 冷启约 136 s 属正常；确认 `prompt_tokens` 再判断 |
| 启动报 `ABORT: GPU x already uses N MiB` | 卡被别人占了 | 重新 `nvidia-smi` 看哪两张空，`CARDS=1,3` 换卡 |
| 启动报 `port 8000 is already in use` | 端口冲突 | 换 `PORT=8001`，同时改 `~/.ssh/config` 的 `LocalForward` 两端 |
| 启动 OOM / CUDA-OOB | 上下文过大 | 阶梯回退 `MAXLEN=131072` → `65536`，改环境变量重启即可 |
| `finish_reason=length` | 触到 max_tokens | 加一档，或缩短要求 |
| `400 "auto" tool choice requires --enable-auto-tool-choice and --tool-call-parser` | 服务没开工具调用，而客户端（如 DSH）默认带 `tools` + `tool_choice=auto` | 已修：启动器带 `--enable-auto-tool-choice --tool-call-parser gemma4`。自己重启服务时别漏这两项 |
| 前缀缓存命中为 0 | 两次 prompt 前缀不完全一致 | 检查是否有多余的时间戳/序号混在前缀里 |
| 客户端（DSH 等）显示的缓存命中率恒为 0% | 服务端没开 `--enable-prompt-tokens-details`，`usage.prompt_tokens_details` 为 `null` | 已修（启动器已带该开关）。重启后仍为 0，则查客户端是否每轮都在系统提示里塞了变化内容 |
| `400 Unexpected reasoning effort high` | Qwen3.8 只接受 `xhigh` / `medium` / `low` / `none` | 客户端把推理等级改成这三档；关闭用 `none`，不要用 `null` |
| 启动报 `ABORT: 模型目录缺少 tokenizer.json` | 模型目录的分词器文件被改名（带 `_` 后缀） | 改回规范名，见 §14.6 |
| 服务能起但输出是空的/乱码，`encode` 返回空列表 | 同上：分词器静默退化 | 同上 |
| Qwen 长请求排队 | 262144 满长并发只有 2.08 | 缩短上下文或减少并发请求 |

服务器上还留了一个鉴权自检脚本，怀疑 key 配置有问题时直接跑：

```bash
ssh gpu02 "bash ~/g4/verify_auth.sh"
```

---

## 11. 共享机纪律

- 只用自己的卡（1、3），只写 `~/` 下自己的目录；
- 不动卡 0、2 上他人的进程，不 `kill` 非本人进程；
- 不 `sudo`、不改系统级 CUDA/Python、不绑 `0.0.0.0`；
- 跑完或不用时执行 `stop_gemma.sh 8000`，确认显存回落到 4 MiB 左右；
- 不要把 key 贴进聊天、提交进仓库或写进日志。

---

## 12. 文件清单

服务器（`jgd@10.0.0.13`）：

| 路径 | 用途 |
|---|---|
| `~/g4/start_gemma26.sh` | 本服务专用启动器（参数固化、读 key、查卡查端口） |
| `~/g4/start_gemma.sh` | 通用启动器（查卡/查端口/pidfile/等健康检查） |
| `~/g4/stop_gemma.sh` | 停止（pidfile → 按端口反查兜底） |
| `~/g4/setup_auth.sh` | 生成 key 并收紧目录权限 |
| `~/g4/verify_auth.sh` | 鉴权自检 |
| `~/g4/metrics_check.sh` | 检查 `/metrics` 鉴权状态并列出可用指标名 |
| `~/g4/check_ctx.py` | 长上下文与前缀缓存自检 |
| `~/g4/start_qwen38.sh` | Qwen3.8-27B 启动器（含分词器文件校验） |
| `~/g4/qwen_check.sh` | Qwen 服务自检：模型信息 / KV / 显存 / 鉴权 |
| `~/g4/qwen_func_test.py` | Qwen 功能测试：对话 / 三档思考 / 工具 / 非法等级 |
| `~/g4/qwen_bench.py` | Qwen 解码速度测量 |
| `~/g4/crc_check.py` | 比对模型目录文件与 `crc32.txt` 清单 |
| `~/g4/api.env` | API key（600） |
| `~/g4/logs/` | 服务日志（700） |
| `~/g4/run/gemma_8000.pid` | pid 文件 |

跳板机（`jiguoding@114.212.10.38`）：

| 路径 | 用途 |
|---|---|
| `~/gpu02_forward/start_forward.sh` | 启动 `0.0.0.0:38000` → gpu02 `127.0.0.1:8000` 转发（带守护） |
| `~/gpu02_forward/supervise_forward.sh` | 守护循环，ssh 断开后自动重连 |
| `~/gpu02_forward/stop_forward.sh` | 停止守护进程与子 ssh |
| `~/gpu02_forward/logs/forward.log` | 转发日志 |
| `~/gpu02_forward/run/supervisor.pid` | 守护进程 pid |
| `~/gpu02_forward/run/child.pid` | 当前 ssh 子进程 pid |

笔记本：

| 路径 | 用途 |
|---|---|
| `C:\Users\48520\.ssh\config` | `gpu02` / `gpu02-tunnel` 两个 Host |
| `dataset/.env.gpu02` | 本地服务的 base_url / key / 模型名（已 gitignore） |
| `dataset/.env` | 云端配置，与本服务无关，勿混用 |

---

## 13. 给其他 agent 的接入卡

如果你是一个 agent，要在这个仓库里调用这套服务，只读这一节就够。

### 13.1 先跑自检

```powershell
python dataset/tools/probe_endpoint.py --env-file dataset/.env.gpu02 --timeout 120
```

打印 `[OK]` 并给出往返耗时，说明端点、key、模型名三者都对。这个脚本不会打印密钥，只显示脱敏后的 scheme+host。

### 13.2 凭据在哪

| 项 | 位置 |
|---|---|
| base_url / key / 模型名 | `dataset/.env.gpu02`，键名 `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL_SMALL` |
| 是否入库 | 匹配 `.gitignore` 的 `dataset/.env.*`，不入库；不要复制到任何会被提交的文件里 |
| 环境变量 | 本机没有设 `GPU02_API_KEY`；DSH 的 provider 从凭据库解析，普通脚本从 `.env.gpu02` 解析 |
| 云端配置 | `dataset/.env` 是另一套（云端模型），不要混用 |

### 13.3 接口参数

| 项 | 值 |
|---|---|
| 端点 | `http://114.212.10.38:38000/v1`（OpenAI 兼容） |
| 模型名 | `gemma-4-26b-a4b` |
| 认证 | `Authorization: Bearer <LLM_API_KEY>` |
| 上下文 | 262144；实际输出上限 = `262144 − prompt_tokens` |
| 推荐采样 | `temperature=1.0 / top_p=0.95 / top_k=64`（模型 README）；需要确定性或做标定时用 0 |
| 思考 | 传 `reasoning_effort`（任意非 `none` 值）或 `chat_template_kwargs.enable_thinking=true` |
| 工具 | 支持 `tools` + `tool_choice=auto`，返回标准 `tool_calls` |

### 13.4 三处与 OpenAI 标准不同

1. 思考内容在 `message.reasoning`，不是 `reasoning_content`。
2. `usage.prompt_tokens_details` 提供 `cached_tokens` 和 `created_cache_tokens`，可直接算缓存命中率。
3. 超过剩余上下文的 `max_tokens` 会被**静默截断**而不报错，只有 prompt 本身超长才返回 400。

### 13.5 不要做

- 不要把 key 写进代码、文档、日志或提交信息；
- 不要对这个共享 GPU 端点做并发压测或批量刷请求（会挤掉别人的实验）；
- 用完即停会话，不要长期挂大并发。

### 13.6 DSH 内部

本机 DSH profile 里已注册同名 provider `gpu02`，其他会话直接选模型 `gemma-4-26b-a4b` 即可，不需要自己拼 HTTP 请求。

---

## 14. Qwen3.8-27B 服务

### 14.1 参数

| 项 | 值 |
|---|---|
| 模型路径 | `/data1/models/Qwen3.8-27B`（标准目录，直接可用） |
| 架构 | `Qwen3_5ForConditionalGeneration`，64 层混合注意力（48 线性 + 16 全注意力，每 4 层一个） |
| 卡 / 并行 | 1、3 号卡，`--tensor-parallel-size 2`，每卡约 43.8 GiB |
| 上下文 | 262144（原生上限） |
| KV 池 | 544,275 tokens，满长并发 **2.08x** |
| 多模态 | 关闭（纯文本） |
| `model` 名 | `qwen3.8-27b` |
| 启动耗时 | 135–190 秒 |
| 速度 | 约 24.5 tok/s，每 1k 输出 token 约 41 秒 |

### 14.2 与 Gemma 的四点差异

| 项 | Gemma-4-26B | Qwen3.8-27B |
|---|---|---|
| 思考控制 | 只有开 / 关 | **三档**：`xhigh`（默认）/ `medium` / `low`，另可用 `none` 关闭 |
| 默认思考状态 | 关闭 | **开启**（不传 `reasoning_effort` 就是 xhigh） |
| 工具调用格式 | 模型内建 | XML：`<tool_call><function=...><parameter=...>`，解析器 `qwen3_xml` |
| 速度 | ≈116 tok/s | ≈24.5 tok/s |

### 14.3 思考等级的两个坑

1. **只接受 `xhigh` / `medium` / `low`**，传 `high` 直接 400：

   ```
   Unexpected reasoning effort high. Supported types are xhigh (default), medium, and low.
   ```

2. **关闭思考必须显式传 `none`**。不传这个字段等于开启（默认 xhigh）。所以 DSH 之类客户端里，「关闭」要映射成 `none` 而不是 `null`——写 `null` 实际是开着思考。

### 14.4 工具调用示例

```json
{"model":"qwen3.8-27b",
 "messages":[{"role":"user","content":"南京天气？"}],
 "max_tokens":256,"temperature":0,"tool_choice":"auto",
 "tools":[{"type":"function","function":{"name":"get_weather",
   "parameters":{"type":"object","properties":{"city":{"type":"string"}},"required":["city"]}}}]}
```

返回 `finish_reason=tool_calls`，`tool_calls[0].function` 为 `get_weather` / `{"city": "南京"}`。

### 14.5 启停与自检

```powershell
ssh gpu02 "~/g4/start_qwen38.sh"              # 启动（查卡、查端口、等健康检查）
ssh gpu02 "~/g4/stop_gemma.sh 8000"           # 停止
ssh gpu02 "bash ~/g4/qwen_check.sh"           # 模型信息 / KV / 显存 / 鉴权
ssh gpu02 "python3 ~/g4/qwen_func_test.py"    # 对话 / 三档思考 / 工具 / 非法值
ssh gpu02 "python3 ~/g4/qwen_bench.py"        # 解码速度
```

### 14.6 模型目录曾经的一个坑（已修）

原目录里 `tokenizer.json`、`vocab.json`、`chat_template.jinja` 被加了 `_` 后缀（如 `tokenizer.json_`）。后果不是报错，而是**静默退化**：transformers 找不到规范文件名，退化成只有 33 个特殊 token 的空词表，`encode('你好，世界')` 返回空列表。服务能启动，但什么都编码不出来。

2026-11-29 已把三个文件改回规范名并验证：`vocab=248077`、编码解码正常。启动器现在启动前会校验 `tokenizer.json`、`vocab.json`、`merges.txt` 是否存在，缺任何一个直接 `ABORT`，避免同类问题再次静默发生。

目录内的 `crc32.txt` 清单显示当时只是改名、内容无损：三个大文件的校验值与清单完全一致，只有 `tokenizer_config.json`、`generation_config.json`、`chat_template.jinja` 在 15:53 被改写过（与清单不符，但当前版本功能全部验证通过）。
