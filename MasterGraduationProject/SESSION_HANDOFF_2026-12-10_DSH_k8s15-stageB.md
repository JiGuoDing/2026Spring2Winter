# Session Handoff: k8s-15 推理服务恢复 + C3 局部修复模型/门控验证（DSH 会话，2026-12-10 下午）

> 续接本会话：先确认 k8s-15 推理服务与镜像修复状态，再决定最终保留哪个修复模型（E2B/E4B/27B），然后按需推进程序化门控的 claim 级验证与正式实验。

| Field | Value |
|---|---|
| Generated | 2026-12-10 14:55（15:20 更新：E2B 0.60 显存配置与运维文档上线）, Asia/Shanghai |
| Source agent / session | DSH Web GUI 会话（root agent `lead`），2026-12-10 09:42–14:55；前序会话遗留 `SESSION_HANDOFF_2026-12-10_DSH.md`（当日 08:57） |
| Handoff scope | Session plus project state：仅覆盖 k8s-15 推理服务、Stage B 模型/门控测试、数值评测器修复；不覆盖 DARP/第二章/并行 Codex 会话内容 |
| Project root | `MasterGraduationProject/`（机器路径 `Q:\workspace\2026Spring2Winter\MasterGraduationProject`） |
| Repository state | 父仓库 `Q:\workspace\2026Spring2Winter`，branch `main`，HEAD `a0afb78`（2026-12-10 08:55:54）；**工作区 dirty**（本会话改动见 §4，另含其他会话未跟踪文件） |
| Target environment | 同机 Windows + 远程集群 k8s-15（10.0.0.9 / 192.28.132.15）、gpu02（10.0.0.13）、跳板 k8s-20（10.0.0.2 / 114.212.131.71） |
| Document completeness | Complete with listed gaps（§11 待确认项、§8 未决项） |

## 1. 60-second continuation brief

- **Objective:** 保证 k8s-15（RTX 3090）上的推理服务可随时可用，并完成 C3 局部修复的“修复模型 + 在线门控”选型验证（E4B → E2B，LLM 自评 → 程序化 SQL 门控），产出内部测试报告。
- **Definition of done:** ① 目标模型服务 1/1 Running，`/health` 200、`/v1/models` 正确、真实 chat 200；② Stage B 三主模型槽位各 40 对结果落盘；③ 门控对比数字与测试报告写入仓库；④ 评测器修复后全部测试与 `verify.py --all` 通过。
- **Current state:** E2B 服务（NodePort 30811）**运行中**（health 200，`gpu-memory-utilization=0.60`，显存 14.2 GB，空闲 9.9 GB 可共卡 RAG）；E4B（30810）与 Qwen3.8-27B（30800）已缩容 0；镜像 `vllm/vllm-openai:qwen38` 已缓存于 k8s-15；测试报告已写；评测器修复与重算已落盘（**未提交 git**）。
- **Next move:** 决定是否恢复 27B 公网 18080（或给 E2B 单开 socat）；随后做 claim 级独立评估，并把程序化门控接进 `measure_repair_v2_hetero_3090.py` 做正式消融。
- **Main uncertainty:** 程序化门控只校验数值，**claim 级漏检率未知**；E2B 还未被用户批准为正式方案。
- **Must preserve:** 用户明确“先不要写成正式小结，只做测试验证”；数值评测器修复口径（千分位 + 精度感知容差）不得回退；程序化门控与注入证据同源，不能当独立评测引用；不擅自 git commit。

## 2. User intent and boundaries

### Goal

用户原始问题是“k8s-15 的 `/data1/jgd/workplace/infer` 里启动过的推理服务还能不能启动”。本会话依次完成了：镜像恢复 → 27B 服务恢复 → 按用户选择改用 E4B 且独占 3090 → 修复并优化数值评测器 → 尝试 E2B 并对比质量/速度 → 按用户同意的思路测试“E2B + 程序化 SQL 门控”并写测试报告。最终目标仍是支撑毕设第一章 C3（更新后局部修复 vs 完整重生成）的实测与论证。

### Deliverables

| ID | Deliverable | Required form | Acceptance criteria | Status |
|---|---|---|---|---|
| D-01 | 恢复 k8s-15 上被 GC 的 vLLM 镜像 | 节点镜像缓存可用 | Pod 启动不再拉取镜像；`/health` 200、chat 200 | Done（已验证） |
| D-02 | 部署 `gemma-4-E4B-it` 服务 | Deployment/Service + 文档 + 启停脚本 | Pod 1/1、NodePort 30810、chat 正常 | Done（已验证） |
| D-03 | 修复并优化数值评测器 | 代码修复 + 回归测试 + 重算 summary | 19 项 costs 测试、22 项 sim 测试、`verify.py --all` 全通过 | Done（已验证） |
| D-04 | 部署 `gemma-4-E2B-it` 并做 Stage B 对比 | 三槽位 40 对结果 + 对比分析 | 数值 gold、dual pass、延迟、净省时齐全 | Done（已验证） |
| D-05 | E2B + 程序化 SQL 门控测试报告 | 内部测试报告（非论文小结） | 报告落盘、数字可由脚本复算 | Done（`docs/E2B程序化SQL门控_StageB验证测试报告_2026-12-10.md`） |
| D-06 | 本会话 handoff | 本文件 | 新 agent 可独立续接 | Done（本文件） |

### Scope

- **Included:** k8s-15 推理服务启停/排错；镜像恢复；E4B/E2B 部署与 Stage B 测试；数值评测器修复与重算；核验 prompt 迭代；程序化门控测试报告。
- **Excluded:** 论文正文/正式小结改写（用户明确暂不做）；DARP 设计（并行 Codex 会话）；第二章内容；`sim` 结果重跑；`path_costs.csv` 回写；git commit。
- **Constraints:** 3090 显存 24 GB，同一时刻只能跑一个模型；k8s-15 无直连外网，containerd 与用户进程均须经 `10.0.0.2:13333` 代理；gpu02 无外网且与 k8s-15 网络不通；共享机器只动本人目录/进程；不记录凭据明文。
- **Success priorities:** 事实正确性 > 可复现数字 > 省时幅度；用户明确“测试验证性质”，不以论文结论强度要求本次结果。

### User preferences and decision-critical wording

| ID | Preference or quotation | Why it matters | Source |
|---|---|---|---|
| U-01 | “启动 gemma-4-E4B-it 这个模型的推理服务吧，我觉得性能和速度应该还可以吧？” | 确认 E4B 作为 3090 修复器候选并授权部署 | 用户消息 |
| U-02 | 选择“停 27B，E4B 独占 3090（推荐）” | 3090 只能单模型；27B 不作为本阶段修复器 | 用户对显存冲突选项的回答 |
| U-03 | “把评测器也修复优化好吧。” | 授权修改评测器代码并重算受影响结果 | 用户消息 |
| U-04 | “再试试E2B那个模型，看看是不是可以保持质量的同时更快呢？” | 授权 E2B 部署与对比 | 用户消息 |
| U-05 | “我同意你这个思路，去试试吧，先不要写成正式小结，只是做一个测试验证，并写好测试报告。” | 授权 E2B+程序化门控测试；明确**不写正式小结**、要测试报告 | 用户消息 |
| U-06 | “加载一下当前项目中的 session-handoff skill 给dsh。” | 本文件即该请求的产物 | 用户消息 |
| U-07 | “更新一下吧”（针对服务文档公网地址与镜像恢复记录） | 文档更新已执行并留备份 | 用户消息 |
| U-08 | “去测一下吧”（pilot/全量 Stage B） | 授权跑 Stage B 全量 40 对测试 | 用户消息 |
| U-09 | “同意，不过 E2B 的 gpu-memory-utilization 保底为 0.60 吧。” | 确定 E2B 为 k8s-15 默认服务，显存利用率下限 0.60（不可再降） | 用户消息 |

## 3. Decision record

| ID | Status | Decision or fact | Rationale and evidence | Consequence | Source |
|---|---|---|---|---|---|
| K-01 | Confirmed | 同模型 Qwen3.8-27B 不适合当 C3 局部修复器 | `repair_v2` 实测 local_rewrite p50≈125 s、dual_verify≈50 s、full_regen≈58 s；Stage 1B 净省时为负 | 改用轻量非思考模型做 repairer | `dataset/costs/repair_v2/repair_v2_summary.json`（修正后） |
| K-02 | Confirmed | 镜像 `vllm/vllm-openai:qwen38` 被节点镜像 GC 清理，需重新导入 | Node status 镜像列表（23 个）中无 vllm；Pod `ImagePullBackOff`、`invalid_token`/`EOF` | 走 SWR 镜像 + helper pod 导入原镜像名 | 本会话排查记录 |
| K-03 | Confirmed | Docker Hub 经校园代理直拉不可行（0.2–4 MB/s、token 5 分钟失效） | 实测拉取 30 分钟无实质进展；`invalid_token` 反复出现 | 改用 `swr.cn-north-4.myhuaweicloud.com/ddn-k8s/docker.io/vllm/vllm-openai:qwen38`（匿名、约 40 MB/s） | 10:40–10:50 操作记录 |
| K-04 | Confirmed | 镜像导入不依赖 sudo 密码，用临时 helper Pod 通过 containerd socket 导入 | 用户提供 sudo 密码；按凭据规则**未使用**；helper pod 挂 `/data1/jgd`+`/run/containerd`，`ctr -n k8s.io images import` 成功 | 后续同类操作沿用 helper pod 方式 | 用户消息 + Pod 日志 |
| K-05 | Confirmed | E4B 可用缓存镜像运行（镜像已含 Gemma4 架构） | 探针 Pod：`Gemma4ForConditionalGeneration` 在 registry、AutoConfig 识别 `Gemma4Config`；服务启动成功 | 无需为新模型准备镜像 | 探针日志 |
| K-06 | Confirmed | E4B 开启 CUDA Graph（去掉 `--enforce-eager`）更快且未 OOM | 实测 rewrite p50 3.15 s（eager）→ 1.18 s（graph，短 prompt） | 部署/manifest 采用无 `--enforce-eager` | 实测记录 |
| K-07 | Confirmed | 数值评测器千分位 bug：`-?\d{1,3}(?:,\d{3})*...` 会把无逗号 4 位数字拆开 | `5844.23`→`584`+`4.23`；E4B 表格常无逗号 → 被误判 | 修复正则 + 精度感知容差；重算 Stage 1B 与 Stage B summary | `dataset/costs/measure_repair_v2_sql_injected.py` |
| K-08 | Confirmed（修正口径） | Stage 1B 局部修复数值 gold 通过率原报偏低 | 修正后：gemma 36→40/40、gpt-oss 32→35/40、qwen 29→39/40；Stage B 假放行全部归零 | 旧数字需以备份区分，不再引用旧口径 | `repair_v2_summary_buggy_round.json` |
| K-09 | Confirmed | E2B 修复质量与 E4B 同档，速度约 2× | local_change：E2B rw p50 1.6–2.2 s / vf 0.7–0.8 s；E4B rw 3.0–4.3 s / vf 1.6–1.9 s；E2B 数值 gold 100%（qwen/gemma）、gpt-oss 39/40 | E2B 可作为快速修复器候选 | `hetero_summary_e2b.json` |
| K-10 | Confirmed | E2B 的 LLM 自评核验不可靠 | 旧 prompt：qwen 槽位 real accept 24/40（误拒 15）；v6 prompt：accept 38/40 但构造错误只检出 7/14 | E2B 不应单独承担语义核验 | `.tmp/e2b_verify_prompt_compare.json`（临时产物） |
| K-11 | Confirmed（测试结论） | 程序化 SQL 门控 + E2B 在测试条件下净省时最高 | local_change（GPU+c1）：qwen +96.9%、gpt-oss +68.2%、gemma +58.2%；E4B +程序化为 +94.1%/+17.0%/+23.4% | 下一步是把门控接入 pipeline 做正式消融，而非直接引用 | `hetero_prog_gate_test.json` |
| K-12 | Confirmed | 公网入口变更 | 旧 `114.212.135.74:18080` 不通；现 `http://114.212.131.71:18080`（k8s-20 socat → 30800） | 文档已更新，旧地址标注“已不通” | k8s-20 实测 + `QWEN38-SERVICE.md` |
| K-13 | Confirmed | 27B 镜像恢复后 27B 服务可正常启动 | 11:03 起 Pod 1/1，`/v1/models`→`qwen3.8-27b`/65536，chat 200；后被 E4B/E2B 替代并缩容 0 | 需要时可 `./start-qwen38.sh` 切回 | 本会话验收记录 |
| K-14 | Superseded | “E4B gold 83.3%、假放行 10–20%” | 上述为评测器 bug 导致；修正后 gold 100%、假放行 0/40 | 不得再引用旧数字 | 评测器修复与重算 |
| K-15 | Assumption | 程序化门控可在线执行 | 门控输入（候选文本 + 运行时 SQL 结果）在维护时刻本已存在；仅多毫秒级计算 | 尚未接入 pipeline；正式实验前需实现与测试 | 分析结论 |
| K-16 | Confirmed | k8s-15 默认常驻 `gemma-4-e2b`；E4B/27B 保留但缩容 0 | 用户同意推荐方案：E2B 快约 2×、显存可压到 0.60 留 9.9 GB 给 RAG | 补齐 E2B 文档/启停脚本并落盘；E4B/27B 可随时切回 | 用户消息 U-09 |
| K-18 | Confirmed | E2B `gpu-memory-utilization` 定为 0.60（用户指定保底） | 重启后实测 GPU 14.2 GB 占用、9.9 GB 空闲；health 200、max_model_len 16384 | manifest 固定 0.60，不再下调 | 用户消息 + `nvidia-smi` |
| K-19 | Unknown | 是否恢复 27B 公网 `18080` 入口（或给 E2B 加 socat） | 27B 缩容 0 后 18080 无后端（实测 000） | 需要恢复时启动 27B；否则维持集群内/隧道访问 | 用户决定 |
| K-17 | Confirmed | E2B/E4B 权重来自 ModelScope，与 gpu02 副本同哈希 | E4B `cfbd3d2f…`、E2B `2db5482b…`；匿名下载 38–68 MB/s | 换机/重装可复现下载 | 下载日志与 sha256 |

## 4. Current state

### Completed work

| ID | Work | Output | Verification | Status |
|---|---|---|---|---|
| W-01 | 恢复被 GC 的 vLLM 镜像 | k8s-15 节点缓存 `docker.io/vllm/vllm-openai:qwen38`（7.59 GB） | `kubectl get node` 镜像列表；Pod 启动日志“already present” | Verified |
| W-02 | 恢复 27B 服务并验收 | `qwen3-8-27b` 1/1；`/v1/models`、chat 200；GPU 23.2 GB | Pod/事件/接口检查 | Verified（当前已缩容 0） |
| W-03 | 更新服务文档与守卫 | `QWEN38-SERVICE.md`（公网地址、镜像恢复记录）、`start-qwen38.sh` 互斥检查；备份 `*.bak-20261210` | `bash -n`；服务仍健康 | Verified |
| W-04 | 部署 E4B 服务 | NodePort 30810；`GEMMA-E4B-SERVICE.md`、`gemma-4-e4b-service.yaml`、启停脚本 | `/health`、`/v1/models`、chat、GPU | Verified |
| W-05 | 部署 E2B 服务 | NodePort 30811；`gemma-4-e2b-service.yaml` | `/health` 200；Stage B 全量跑通 | Verified |
| W-06 | Stage B E4B（3 槽位×40 对） | `hetero_{3 槽位}__by__gemma-4-e4b.jsonl` | 汇总 JSON 与逐条日志 | Verified |
| W-07 | Stage B E2B（3 槽位×40 对） | `hetero_{3 槽位}__by__gemma-4-e2b.jsonl` | 同上 | Verified |
| W-08 | 修复能力核验（E4B/E2B） | 数值 gold、幻觉、保持度对比 | `.tmp` 分析脚本输出 | Verified |
| W-09 | 核验 prompt 迭代 | E4B 用 v6：real accept 38/40、误拒 1、构造错误检出 12/13；E2B 用 v6 不可用（漏检 7/14） | A/B 测试记录 | Verified（v6 未入库） |
| W-10 | 评测器修复 + 回归测试 | 正则/容差修复；新增 4 组回归用例 | costs 19/19、sim 22/22、`verify.py --all` 全通过 | Verified |
| W-11 | 重算评测 summary | `repair_v2_summary.json` 更新（备份 `repair_v2_summary_buggy_round.json`） | 差异对比与测试 | Verified |
| W-12 | 程序化门控测试 + 报告 | `docs/E2B程序化SQL门控_StageB验证测试报告_2026-12-10.md`；`analyze_prog_gate_test.py`；`hetero_prog_gate_test.json` | 脚本复算一致 | Verified |
| W-13 | E2B 运维化与 0.60 显存配置 | 远端 `GEMMA-E2B-SERVICE.md`、`start/stop-gemma-e2b.sh`、manifest 0.60；E4B/QWEN38 文档补当前状态 | `bash -n` + 实跑 start 脚本：health 200、models 16384、GPU 14.2 GB/9.9 GB 空闲 | Verified |

### Current implementation and workspace state

- **Verified at:** 2026-12-10 14:51–14:55 Asia/Shanghai（远端命令窗口时区 CST）
- **Repository:** `main` @ `a0afb78`；dirty。本会话改动：
  - `M dataset/costs/measure_repair_v2_sql_injected.py`（评测器修复，+68/−? 行）
  - `M dataset/costs/repair_v2/repair_v2_summary.json`（修正值；原文件备份为 `repair_v2_summary_buggy_round.json`）
  - `M dataset/costs/tests/test_measure_repair_v2.py`（新增回归测试）
  - `?? dataset/costs/analyze_prog_gate_test.py`
  - `?? dataset/costs/repair_v2_hetero_3090/`（Stage B 全部产物与备份）
  - `?? docs/E2B程序化SQL门控_StageB验证测试报告_2026-12-10.md`
  - 另有**非本会话**的未跟踪文件：DARP 设计/交接文档、`exp_motivation/darp_pilot/`、`.agents/skills/session-resume` 修改、`.tmp/` 脚本等（并行会话产物，勿归入本会话）。
- **Running services or jobs:**
  - k8s-15：`gemma-4-e2b` 1/1（30811，health 200，`gpu-memory-utilization=0.60`，GPU 14.2/24.5 GB，空闲 9.9 GB 可共卡 RAG）；
  - `gemma-4-e4b` 0/0、`qwen3-8-27b` 0/0（Service/NodePort 保留）；
  - 公网 18080 当前不可用（其目标 30800 无后端）；
  - 本机无遗留 SSH 隧道（后台任务均已 kill）。
- **Build / test status:** `python -m unittest discover -s dataset/costs/tests` → 19 OK；`-s sim/tests` → 22 OK；`python dataset/verify/verify.py --all` → 全部通过。
- **Known incomplete areas:** 程序化门控未接入 pipeline；claim 级独立评估缺失；`sim` 结果未重跑；`path_costs.csv` 未回写；prompt v6 未入库；27B 公网 `18080` 仍不可用（待决定是否恢复）。

### Evidence and experiment results

| ID | Question | Setup or comparison | Result | Interpretation status | Evidence |
|---|---|---|---|---|---|
| E-01 | 27B 能否当 local repairer？ | 同模型（gpu02 标定），SQL 注入 prompt，40 对 | local_rewrite p50≈125 s、dual_verify≈50 s、full_regen≈58 s；净省时约 −238% | Supported（不适合） | `dataset/costs/repair_v2/repair_v2_summary.json`（修正后） |
| E-02 | E4B 修复质量与速度 | 40 对×3 槽位，3090 | local_change：rw p50 3.0–4.3 s、vf 1.6–1.9 s；数值 gold 100%（qwen/gemma）、gpt-oss 85%；幻觉 0–2 对 | Supported | `hetero_summary_e4b.json` |
| E-03 | E2B 是否保持质量且更快 | 同上 | rw 1.6–2.2 s、vf 0.7–0.8 s（约 2×）；gold 100%（qwen/gemma）、gpt-oss 39/40；幻觉 0–1 对；保持度 0.954–0.987 | Supported | `hetero_summary_e2b.json` |
| E-04 | LLM 自评门控下的净省时 | E4B/E2B × 三槽位 × local_change | E4B：+57.4%/−18.6%/−23.1%；E2B：+45.6%/+23.4%/−5.1% | Supported（条件性） | `hetero_summary_*.json` |
| E-05 | 程序化 SQL 门控能否提升 | 确定性重算，无新模型调用 | E2B：+96.9%/+68.2%/+58.2%（qwen/gpt-oss/gemma，GPU+c1）；CPU+c8 +97.0%/+77.5%/+75.0% | Supported（受 §6 限制） | `hetero_prog_gate_test.json` |
| E-06 | 核验 prompt 优化对 E4B 有效吗 | 40 正确 + 14 构造错误，A/B | 旧：accept 34/40、误拒 5、构造检出 8/18；v6：accept 38/40、误拒 1、检出 12/13 | Supported | `.tmp/verify_prompt_iter_v6.json`（临时） |
| E-07 | v6 能直接给 E2B 吗 | 同上，E2B | v6：accept 38/40 但构造错误只检出 7/14（假放行 7） | Not supported（需重新调 prompt 或换门控） | `.tmp/e2b_verify_prompt_compare.json`（临时） |
| E-08 | 评测器 bug 影响多大 | 重算 Stage 1B/Stage B | Stage 1B gold：gemma 36→40、gpt-oss 32→35、qwen 29→39（/40）；Stage B 假放行 5–6 → 0 | Supported | 修正后 summary + 备份 |
| E-09 | 权重来源可复现吗 | ModelScope 匿名下载 | E4B 15.99 GB、E2B 10.25 GB；sha256 与 gpu02 一致 | Supported | 下载日志、sha256 |
| E-10 | 镜像可恢复吗 | SWR ddn-k8s 镜像 + helper pod 导入 | 节点缓存 7.59 GB；Pod 启动“already present”；health 200 | Supported | 节点镜像列表、Pod 日志 |

## 5. Alternatives, rejected paths, and superseded decisions

| ID | Option | Status | Reason | Conditions that would justify revisiting |
|---|---|---|---|---|
| A-01 | 继续用 Docker Hub 直拉镜像 | Rejected | 代理链路 0.2–4 MB/s、token 反复失效 | 代理链路稳定且速度 > 15 MB/s |
| A-02 | 使用用户提供的 sudo 密码做 ctr import | Rejected | 凭据处理红线；改用 helper pod 达到同等目的 | 若 helper pod 方案被禁用且用户明确要求改用 sudo |
| A-03 | 用 Qwen3.8-27B 作 repairer | Rejected | 实测慢于完整重生成（E-01） | 若模型/硬件升级使 T_small < p·T_full |
| A-04 | 从 gpu02 直接 scp 到 k8s-15 | Rejected（网络不通） | gpu02 与 k8s-15 路由隔离；经本机中转 10.2–15.9 GB 太慢 | 网络打通或需要极少量文件 |
| A-05 | 用 v6 核验 prompt 跑 E2B | Rejected（当前） | 误拒降但构造错误检出 13/14→7/14 | 重新设计针对小模型的核验 prompt 并通过对抗测试 |
| A-06 | 用 LLM 自评作为唯一门控 | Superseded（测试中） | E4B 误拒 15%、E2B 误拒 37–45%；程序化门控在数值维度更可靠 | 需要语义覆盖时作第二层门 |
| A-07 | 把程序化门控结果直接当论文结论 | Rejected（用户+方法学） | 与注入证据同源、只覆盖数值、小样本 | claim 级独立评估完成后 |
| A-08 | 30 分钟脚本 rollout 继续等 Docker Hub 拉取 | Superseded | 改用 SWR 后 3 分钟完成 | 镜像源再变 |

## 6. Artifacts and source map

| ID | Artifact or source | Role | Location | Authority | Last verified |
|---|---|---|---|---|---|
| S-01 | 本会话 handoff | 续接入口 | `SESSION_HANDOFF_2026-12-10_DSH_k8s15-stageB.md` | 本会话 | 2026-12-10 14:55 |
| S-02 | E2B+程序化门控测试报告 | 测试结论 | `docs/E2B程序化SQL门控_StageB验证测试报告_2026-12-10.md` | 实测 | 2026-12-10 14:20 |
| S-03 | 门控对比机器可读结果 | 数据 | `dataset/costs/repair_v2_hetero_3090/hetero_prog_gate_test.json` | 实测（可复算） | 2026-12-10 14:10 |
| S-04 | 门控对比复算脚本 | 工具 | `dataset/costs/analyze_prog_gate_test.py` | 代码 | 2026-12-10 14:15 |
| S-05 | Stage B E4B 原始结果 | 数据 | `dataset/costs/repair_v2_hetero_3090/hetero_{3 槽位}__by__gemma-4-e4b.jsonl` | 实测 | 2026-12-10 12:15 |
| S-06 | Stage B E2B 原始结果 | 数据 | `dataset/costs/repair_v2_hetero_3090/hetero_{3 槽位}__by__gemma-4-e2b.jsonl` | 实测 | 2026-12-10 13:25 |
| S-07 | 两版 Stage B 汇总 | 汇总 | `.../hetero_summary_e4b.json`、`hetero_summary_e2b.json` | 实测 | 2026-12-10 14:10 |
| S-08 | Stage B 旧汇总（评测器 bug 口径） | 历史对照 | `.../hetero_summary_buggy_round.json` | 历史 | 2026-12-10 12:00 |
| S-09 | 评测器代码（修复后） | 权威代码 | `dataset/costs/measure_repair_v2_sql_injected.py` | 当前代码 | 2026-12-10 12:50 |
| S-10 | 评测器回归测试 | 测试 | `dataset/costs/tests/test_measure_repair_v2.py` | 当前代码 | 2026-12-10 12:50 |
| S-11 | Stage 1B 修正后汇总 | 数据 | `dataset/costs/repair_v2/repair_v2_summary.json` | 实测（修正口径） | 2026-12-10 13:05 |
| S-12 | Stage 1B 旧汇总备份 | 历史对照 | `dataset/costs/repair_v2/repair_v2_summary_buggy_round.json` | 历史 | 2026-12-10 08:00 |
| S-13 | 服务文档（27B） | 运维/权威 | `/data1/jgd/workplace/infer/QWEN38-SERVICE.md`（远端；本地无副本） | 运维文档 | 2026-12-10 11:50 |
| S-14 | E4B 服务文档/manifest/脚本 | 运维 | 远端 `infer/GEMMA-E4B-SERVICE.md`、`gemma-4-e4b-service.yaml`、`start/stop-gemma-e4b.sh` | 运维文档 | 2026-12-10 11:50 |
| S-15 | E2B manifest（0.60） | 运维 | 远端 `infer/gemma-4-e2b-service.yaml`（本地 `.tmp/gemma-4-e2b-service.yaml` 同源） | 运维（当前权威） | 2026-12-10 15:13 |
| S-16 | 27B 镜像恢复脚本/日志 | 参考 | 远端 `infer/pull_qwen38_swr.py`、`pull_qwen38_swr.log` | 参考 | 2026-12-10 10:46 |
| S-17 | 模型权重 | 环境 | k8s-15 `/data1/jgd/models/{gemma-4-E2B-it,gemma-4-E4B-it,Qwen3.8-27B-INT4,...}` | 环境 | 2026-12-10 14:51 |
| S-18 | 临时分析脚本（未入库） | 临时 | `.tmp/verify_e4b_capability_v3.py`、`verify_prompt_iter_v6.py`、`e2b_verify_prompt_compare.py`、`compare_e4b_e2b.py`、`prog_gate_test.py` 等 | 临时 | 2026-12-10 14:30 |
| S-19 | 会话前序 handoff | 上下文 | `SESSION_HANDOFF_2026-12-10_DSH.md`（当日 08:57） | 历史 | 2026-12-10 08:57 |
| S-20 | E2B 服务文档与启停脚本 | 运维 | 远端 `infer/GEMMA-E2B-SERVICE.md`、`start-gemma-e2b.sh`、`stop-gemma-e2b.sh` | 运维文档 | 2026-12-10 15:13 |

## 7. Environment and reproduction

| Item | Value |
|---|---|
| Operating system | Windows（本地控制机）；Ubuntu 22.04 集群节点（k8s-15） |
| Runtime / compiler / application versions | 本地 Python 3.14.10；远端 vLLM 镜像 dev build（`vllm 0.1.dev19754+g3a0914114`，transformers 5.15.0）；集群 k8s v1.33.4、containerd 1.7.6 |
| Package or dependency state | 本会话未改 Python 依赖；镜像与权重均在远端 |
| Required services | k8s-15（10.0.0.9 / 192.28.132.15）：3090，namespace `fluid-sinapis-jgd-test`；Secret `qwen3-api-key`（文件 `/data1/jgd/workplace/infer/qwen3-api-key.txt`）；SSH 别名 `gpu3090`（经 `jgd@114.212.131.71`）；gpu02（`gpu02`，经 `jiguoding@114.212.10.38`） |
| Setup commands | `ssh gpu3090`；`kubectl -n fluid-sinapis-jgd-test get pods,svc`；隧道：`ssh -N -L 127.0.0.1:8002:192.28.132.15:30811 gpu3090` |
| Run / build / test commands | `python -m unittest discover -s dataset/costs/tests`（19 OK）；`python -m unittest discover -s sim/tests`（22 OK）；`python dataset/verify/verify.py --all`（全部通过）；`python dataset/costs/analyze_prog_gate_test.py` |
| Machine-specific caveats | 路径为 Windows 盘符 `Q:\...`；k8s-15 无直连外网，须经 `10.0.0.2:13333` 代理；gpu02 无外网且到 k8s-15 无路由；镜像恢复用 `swr.cn-north-4.myhuaweicloud.com/ddn-k8s/docker.io/...`；`vllm/vllm-openai:qwen38` digest `sha256:d392f621…`；E4B/E2B 权重 sha256 见 K-17 |

## 8. Open issues, conflicts, and evidence gaps

| ID | Type | Issue | Evidence | Blocking? | Resolution needed |
|---|---|---|---|---|---|
| O-01 | User decision | 最终保留 E2B / E4B / 27B 中哪一个（或按场景切换） | 当前 E2B 运行、另两者缩容 0 | Yes（影响文档/脚本收尾） | 用户拍板 |
| O-02 | Verification gap | 程序化门控只验证数值，claim 级漏检率未知 | 构造测试显示数值门控对文字错误无效 | Yes（论文口径） | 设计 claim 级独立评估（含非数值错误样本） |
| O-03 | Implementation gap | 程序化门控尚未接入 `measure_repair_v2_hetero_3090.py`/pipeline | 目前仅为离线复算脚本 | No（下一步） | 加 gate 策略选项并重跑 Stage B |
| O-04 | Verification gap | E2B 的 5 分钟首次启动（torch.compile）未做运维化处理 | 容器重建后缓存不保留 | No | 视使用频率决定是否预热/固化为镜像层 |
| O-05 | Consistency risk | `sim/contracts.py` 读取 `repair_v2_summary.json` 的 gold 准确率，已有 `sim/results` 未重跑 | 代码引用 + 修正后 summary | No | 用户决定是否重放 sim |
| O-06 | Pending write | `path_costs.csv` 回写未执行 | `rebuild_all_summaries_and_writeback(writeback=True)` 未调用 | No | 需用户确认后执行 |
| O-07 | Repo hygiene | 本会话改动未提交，另有并行会话未跟踪文件混杂 | `git status` | No | 用户决定提交范围与时机 |
| O-08 | Docs gap / pending decision | E2B 文档与启停脚本已补齐（W-13）；27B 公网 18080 仍不可用 | 远端 `infer/` 列表；18080 实测 000 | No | 决定是否恢复 27B 公网入口，或给 E2B 加独立 socat |

## 9. Next actions

| Order | Action | Expected output | Acceptance test | Dependencies | Suggested owner | Status |
|---:|---|---|---|---|---|---|
| 1 | ~~与用户确认最终服务选择~~ 已完成：E2B 默认 + 0.60 保底 | 用户决定 | — | 无 | User | Done |
| 2 | 补齐 E2B 文档/启停脚本并验收 | 已完成（W-13） | health 200、models 16384、GPU 14.2 GB | 动作 1 | Agent | Done |
| 2b | 决定是否恢复 27B 公网 18080（或给 E2B 加 socat） | 公网入口方案 | 用户确认 | 动作 1 | User | Ready |
| 3 | claim 级独立评估程序化门控 | 门控在非数值错误上的漏检率报告 | 构造含文字错误/缺项样本，量化漏检率 | 无（可复用现有 JSONL） | Agent | Ready（可选） |
| 4 | 把程序化门控接入实验脚本并重跑 Stage B | gate 策略参数 + 新 summary | 结果与离线复算一致；测试通过 | 动作 3 结论或用户同意 | Agent | Optional |
| 5 | 决定 sim 重跑与 `path_costs.csv` 回写 | 更新后的 sim 结果/成本表 | 用户确认；数据一致 | 动作 1（若影响正式实验） | User + Agent | Optional |

## 10. Continuation prompt

```text
Read the complete handoff at SESSION_HANDOFF_2026-12-10_DSH_k8s15-stageB.md before acting.

Treat these decisions as settled unless direct evidence conflicts with them:
- 3090 同一时刻只能跑一个模型：当前 gemma-4-e2b 运行（30811），E4B（30810）与 Qwen3.8-27B（30800）已缩容 0。
- 镜像 vllm/vllm-openai:qwen38 已由 SWR ddn-k8s 镜像 + helper pod 导入并缓存；不要重走 Docker Hub 直拉。
- 数值评测器已按“完整数字串 + 精度感知容差”修复；旧口径数字只作历史对照（*_buggy_round）。
- 程序化 SQL 门控与注入证据同源、只覆盖数值，不能当独立评测；E2B + 程序化门控的 96% 净省时是内部测试结果，不是论文结论。
- 用户明确本阶段只做测试验证、不写正式小结；不擅自 git commit。

Inspect these authoritative sources first:
- docs/E2B程序化SQL门控_StageB验证测试报告_2026-12-10.md
- dataset/costs/repair_v2_hetero_3090/hetero_prog_gate_test.json
- dataset/costs/measure_repair_v2_sql_injected.py
- 远端 /data1/jgd/workplace/infer/QWEN38-SERVICE.md、GEMMA-E4B-SERVICE.md、gemma-4-e2b-service.yaml

Start with next action 1: confirm with the user which serving configuration to keep.
Then produce the service/doc changes and verify with /health, /v1/models and a real chat call.
Do not repeat rejected options A-02 (sudo credential use), A-03 (27B as repairer), A-05 (v6 prompt for E2B) unless their recorded revisit conditions occur.
Report what changed, verification evidence, remaining gaps, and the next unblocked action.
```

## 11. Priority confirmations

| Priority | Question or missing fact | Why it blocks or changes work | Safe default until confirmed |
|---:|---|---|---|
| 1 | 是否恢复 27B 公网 `18080` 入口（或给 E2B 单开 socat）？ | 影响公网访问与文档口径 | 保持现状：18080 不可用，E2B 走 30811（集群内/隧道） |
| 2 | 程序化门控是否进入正式实验（含论文口径）？ | 决定是否需要 claim 级验证与 pipeline 改造 | 仅作内部测试结论，不写入论文 |
| 3 | 是否重跑 sim 结果与回写 `path_costs.csv`？ | 修正后的 gold 准确率会影响 sim 输入 | 暂不重跑、不回写 |
| 4 | 本会话改动是否提交 git？ | 工作区含并行会话文件，提交范围需用户定 | 不提交 |

## 12. Session topic coverage

| Topic discussed | Outcome | Handoff location |
|---|---|---|
| k8s-15 推理服务能否再启动 | 确认可恢复；缺镜像是唯一阻塞 | §3 K-02, §4 W-01/W-02 |
| 公网入口地址核实 | 旧 IP 不通，新 IP 114.212.131.71:18080 可用；文档已更新 | §3 K-12, U-07 |
| 更新服务文档与启动脚本 | 已更新并留备份；start 脚本加互斥保护 | §4 W-03 |
| E4B 部署（3090） | 已部署验收，含镜像能力探针、CUDA Graph 调优 | §3 K-05/K-06, §4 W-04 |
| E4B 用于 C3 局部修复是否够快 | 同模型 27B 不适合；E4B 修复质量好但 LLM 核验偏保守 | §3 K-01/K-09/K-10, E-01/E-02 |
| E2B 尝试与对比 | 速度约 2×、质量保持；LLM 核验更弱 | §3 K-09/K-10, E-03 |
| 核验 prompt 优化 | E4B v6 有效；E2B v6 放水，不采用 | §3 E-06/E-07, A-05 |
| 程序化门控概念/在线可行性 | 可在线；用运行时 SQL 结果；只覆盖数值；未接 pipeline | §3 K-11/K-15, E-05, O-02/O-03 |
| 测试报告撰写 | 已写内部测试报告（非正式小结） | U-05, S-02 |
| 数值评测器修复 | 正则+容差修复、回归测试、重算 summary | §3 K-07/K-08, §4 W-10/W-11 |
| E2B 显存配置与运维化 | 用户定 0.60 保底；文档/脚本上线并验收 | U-09, K-18, W-13 |
| 会话 handoff | 本文件 | S-01 |
| 并行会话内容（DARP 等） | 不在本会话范围 | 表头 scope、§4 workspace 说明 |
