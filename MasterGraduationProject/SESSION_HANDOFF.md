# 会话交接：流式智能体异质缓存第五版第一章正式实验与交叉验收闭环

> 本文档完整记录本会话从接续旧交接至第五版第一章全部正式实验完成、模型升级至单卡在线 FP8 版 `Gemma-4-26B-A4B-it`、独立复查后核心机制与纯净基线短流修复重跑、六套本地强制回归与五轮独立只读 Codex `split-verify`（最终 `VERDICT: PASS`）的完整演进链；新会话可直接按本文档与 [README.md](README.md) 接手远端同步、Git 清洁提交、参考文献校对、Word 排版或第二章推进。

| 字段 | 值 |
|---|---|
| 生成时间 | 2026-12-15 10:21 +08:00（Asia/Shanghai） |
| 来源会话 | Antigravity 会话（`eae46ed8-8206-4ca9-b37c-a426542297ed`），规划与执行双阶段协作 |
| 交接范围 | `MasterGraduationProject/` 第五版第一章主线及配套仿真、真机多场景评测集、审计器、论文插图与目录索引（不包含父仓库 `../ThatsNOTMyBusiness/` 无关改动） |
| 项目根目录 | 相对路径入口 `MasterGraduationProject/`（本机物理路径 `Q:/workspace/2026Spring2Winter/MasterGraduationProject`） |
| 仓库状态 | 分支 `main`，`HEAD` 提交 `05f9eae2fda0cb794754378a5198b4fc6a126713`，工作区含尚未提交的已修改文件与新增产物；另存在无关工作树 `C:/Users/48520/.grok/build-desktop/worktrees/2026Spring2Winter/59154145`（`1cae53d` `[cursor/59154145]`）未操作 |
| 目标环境 | 本机 Windows + 远端公用推理机 `gpu02`（已停机释放） / 待同步远端机 `k8s-15`（当前跳板机 SSH 不可达） |
| 文档完整性 | 完整（含 `k8s-15` 跳板机 SSH 阻塞项及工作区未提交提示） |

---

## 1. 60 秒接手简报

- **最终目标：** 完成硕士论文第五版第一章（流式智能体异质缓存的安全复用、统一字节演化感知调度与基于执行依赖的按需局部修复）的全部方法定稿、三项对照实证、论文插图与正文回写，并在网络条件恢复后将多场景评测集同步至 `k8s-15:/data1/jgd/workplace/agent_trace_dataset`。
- **完成标准：** 第五版正文（[第一章第五版](thesis/ch1/第一章_改后初稿_第五版.md)）与实验设计（[第五版实验设计](design/research/第五版第一章_实验设计_2026-12-11.md)）无占位符且与原始统计完全一致；六套本地核验链（标定溯源只读核验、`sim/tests`、`test_exp3_engine.py`、`verify_exp3_multiscene.py`、`dataset/verify/verify.py --all`、五层一致性审计器）全部退出码 `0` 通过；独立只读 Codex `split-verify` 返回 `VERDICT: PASS`；远端 `gpu02` 算力安全释放。
- **当前已核验状态：** **第五版第一章全部正式实验与独立交叉验收已正式完结。** 实验一（18 行 + 12/12 历史对齐 + 12/12 标定消融）、实验二（15 次仿真 + 旁路耗时彻底剥离的决策审计 + 图 1-4/图 1-5）、实验三（18 事件受控 + `BC01`–`BC06`、`Gemma-4-26B-A4B-it` 单卡 FP8 `162` 轮自主真机 + `24` 轮纯 `docs_v0` 对称短流 + `P3` 实测生产组件折算）均已落盘并回写；本地六套校验全部通过，第五轮只读 Codex `split-verify` 给出 **`VERDICT: PASS`**（`26/26` SHA-256 校验和与工作区 `1,783` 文件零改动确认）；`gpu02` 服务与端口转发均已停止。
- **下一步优先级最高动作：** 若当前会话环境可连通 `k8s-15` 跳板机，将 `dataset/darp_eval/exp3_multiscene/` 同步至 `/data1/jgd/workplace/agent_trace_dataset/darp_eval/exp3_multiscene/` 并远程运行 `verify_exp3_multiscene.py`；随后在 `MasterGraduationProject/` 范围内执行清洁 Git 提交（勿混入 `../ThatsNOTMyBusiness/`），再按需开展第一章参考文献核对/Word 排版或第二章工作。
- **主要未决项：** 本机此前探测 `k8s-15` 跳板机（`114.212.131.71:22`、`114.212.135.20:22`、`114.212.135.74:22`）均返回 `Connection closed`，远端数据集目录同步尚待网络连通恢复。
- **必须保持的约束：** 不移动、不改名 `dataset/` 与 `exp_motivation/`；严禁修改六个 `v0.3.0` 冻结核心文件或原始 `repair_v2_*.jsonl`；保留磁盘上的 `Gemma-4-12B-it` 与审计前历史归档；严格区分“本地轻量库实测壁钟”与“`P3` 实测组件端到端折算”；严格保留全部不占优或未通过对照结果（`E06`/`E12`/`E13`/`E14`、`SS03` 漏召 `rag_sla_RG04`、`SS04 +105.03%` 重生成代价与实验二管理开销）。

---

## 2. 用户意图、交付清单、范围约束与关键原话偏好

### 目标与授权边界

用户先授权扩充实验三多场景评测集（方案 B：18 事件 + 4 短流）、模型选择与执行粒度；后在 `12B` 思考模型实测基础上授权测试 `/data1/models/gemma-4-26B-A4B-it` 单卡量化加载，并拍板采用**方案 A**（以单卡在线 FP8 `Gemma-4-26B-A4B-it` 替代主表模型 + 新增基于 `P3` 实测组件的只读生产耗时折算表）。在独立复查发现早期版本的标定、舍入、旁路计时与短流公平性偏差后，用户进一步明确拍板 **`3B` / `3D` / `2W-A`** 三项改进路线，并要求借助本地 OpenAI Codex 共同验证关键处以杜绝数值或方法误差，最后再次调用 `/session-handoff` 更新交接快照。

### 交付清单

| 编号 | 交付物 | 形态与位置 | 验收标准 | 状态 |
|---|---|---|---|---|
| D-01 | 实验一与实验二仿真引擎修复与重跑 | `sim/unified_byte_scheduler.py`、`sim/run_v5_experiments.py`、`sim/c4_queue_and_runner.py`、`sim/audit_v5_ch1_consistency.py`、`sim/results/v5_ch1/*` | `v4_audit` `12/12` 精确对齐及 `12/12` 旧 `0.70` 标定消融；统一 HEAD `96.6667%` 标定（缺失溯源 fail-closed）；单次 `Decimal` 均值；实验二锁定 `1,064,695 B`、块级失效激活、已提交旁路计数全部移入 `shadow_dt_s`；`sim/tests` 30 单测与 5 层审计通过 | 已完成并核验 |
| D-02 | Stage 3 实验二论文配图（图 1-4、图 1-5） | `sim/plot_v5_ch1_figures.py`、`thesis/ch1/figures/统一字节预算下*.*`（PDF/SVG/PNG） | 数据严格读自重跑后 `exp2_summary.csv` 与 `exp2_decision_audit.json`，试算与提交审计分柱呈现，PNG 经视觉核对无图例遮挡或截断 | 已完成并核验 |
| D-03 | 实验三多场景评测集与双模型执行引擎 | `dataset/darp_eval/exp3_multiscene/`（`build`、`verify`、`exp3_engine.py`、`run_exp3_multiscene.py`、`test_exp3_engine.py`） | 18 事件 + 4 短流 + `BC01`–`BC06` 全通过 `7/7` 隔离/真值哈希校验；`competing` 纯 `docs_v0` 与清零通知隔离、严格一对一 RAG/SQL 判分及预热 `v0` 步骤留存；5 项引擎单测通过 | 已完成并核验 |
| D-04 | 实验三全量实测（受控 + `26B-A4B FP8` 162 轮 + 纯净 24 轮短流） | `runs/controlled_01/`、`runs/live_162_gemma26b_fp8/`、`runs/short_24_gemma26b_fp8/` | 162 行与 24 行 JSONL（全量附步骤级 SQL/RAG 证据与 `competing_evidence_source`）完整落盘，早先 `12B` 与审计前目录保留归档 | 已完成并核验 |
| D-05 | 只读 `P3` 生产组件折算表 | `dataset/darp_eval/exp3_multiscene/project_prod_latency.py` 及两份 `*_prod_projection.csv`、`canonical_exp3_summary.json` | 严格读取 `deployment_profiles.json` 中 `status="measured"` 的 `P3` 分量，按高精度 `Decimal` 置换折算并与本地壁钟分列 | 已完成并核验 |
| D-06 | 正文第五版、实验设计与目录索引回写 | `thesis/ch1/第一章_改后初稿_第五版.md`、`design/research/第五版第一章_实验设计_2026-12-11.md`、`README.md`、`dataset/darp_eval/exp3_multiscene/README.md` | 消除全部过时数字与占位符，显式披露 `p_clean=1/(1+0.15·d_i)` 静态代理与预热 `v0` 实证判分机制，遵循 `AGENTS.md` 规范 | 已完成并核验 |
| D-07 | `k8s-15` 数据集同步 | `/data1/jgd/workplace/agent_trace_dataset/darp_eval/exp3_multiscene/` | 远端 `verify_exp3_multiscene.py` 返回 `7/7 PASS` | 阻塞（跳板机 SSH 不可达） |
| D-08 | 独立复查整改与 Codex 五轮交叉核验闭环 | [核验与修复决策记录](design/research/第五版第一章_复查修复与Codex交叉核验记录_2026-12-14.md)、[sim/audit_v5_ch1_consistency.py](sim/audit_v5_ch1_consistency.py) | 六套本地验证链退出码 `0`；五轮 Codex 只读 `split-verify` 收敛至 `VERDICT: PASS` | 已完成并核验 |

### 范围约束与用户关键原话

| 编号 | 用户原话或关键约束 | 对设计与执行的影响 | 来源 |
|---|---|---|---|
| U-01 | 采取方案 B 扩充数据集，越丰富越好，兼顾有利、持平与不利情形 | 将实验三构建为 4 类执行结构、6 个业务任务、18 个事件及 4 条短流，如实保留持平与全局失效边界 | 用户第 5 轮指示 |
| U-02 | “所有数据集都要同步到 `k8s-15` 的 `/data1/jgd/workplace/agent_trace_dataset`” | 构建自包含 `exp3_multiscene/` 与校验脚本，网络受阻时在交接文档保留同步步骤与验收口径 | 用户第 5 轮指示 |
| U-03 | 保留 `dataset/`、`exp_motivation/` 原位与六个 `v0.3.0` 冻结核心文件不可修改 | `exp3_multiscene` 复制独立 `base_v0.sqlite` 及事件只读副本，原始 `repair_v2_*.jsonl` 与冻结资产只读消费 | [AGENTS.md](AGENTS.md) |
| U-04 | 生产 SQL 不可能几毫秒结束；测试单卡量化加载 `Gemma-4-26B-A4B` 并替代原主表模型 | 攻克单卡在线 FP8 量化加载并采用方案 A 重跑及新增 `P3` 实测组件折算，禁插人工 `sleep` | 用户本轮中期指示 |
| U-05 | 选 `3B` / `3D` / `2W-A`，并与 Codex 讨论对齐验证，杜绝数值计算错误 | 按 `3B`/`3D`/`2W-A` 修复判分、对称短流与正文表述，建立五层只读审计器并通过五轮 Codex 只读 `split-verify` | 用户第 23–25 轮指示 |
| U-06 | 用完整中文术语指代研究内容，默认 Markdown 不创建 HTML，客观呈现全部实测边界 | 正文、设计文档、摘要及交接文件使用完整中文名称，如实保留未通过与高开销项 | [AGENTS.md](AGENTS.md) |

---

## 3. 完整演进时间线与关键决策记录

1. **阶段 1：上下文恢复与第 1.3.2 节机制核查（2026-12-14 上午–中午）**
   - **已确认**：接手前版交接后梳理第 1.3.2 节动态重放逻辑与公平基线，确认基本依赖图须保留拓扑序核验、输入未变早停、模板重绑定与重规划能力，仅以读取作用域索引、控制优先分离裁剪与跨分支规范键拉开客观机制差异。
2. **阶段 2：多场景评测集扩充定案（方案 B -> 18 事件 + 4 短流 + 6 边界检查）**
   - **已确认**：构建自包含评测集 [exp3_multiscene](dataset/darp_eval/exp3_multiscene/README.md) 与 [评测规格](design/research/第五版实验三_多场景局部修复评测集规格_2026-12-14.md)，实现三层显式版本模型（表级独立版本向量 + 5 张显式声明分区表静态可证单分区 opt-in + 整库快照边界），通过 `7/7` 隔离与哈希一致性验证。
3. **阶段 3：仿真引擎初版对齐与 `Gemma-4-12B-it` 首轮全量实测（已取代归档）**
   - **已确认**：诊断出 `gpu02` 1 号 RTX A6000 硬件风扇异常（`Fan: ERR!`）与双卡 `TP=2` CUDA Graph 捕获阻塞；完善 `public_table_schema`、16 轮对话上限与固定模板保持指令；`Gemma-4-12B-it`（思考模式）实测耗时 `44–49 s` 淹没本地毫秒库收益，已完整归档于 `live_162_gemma12b` 与 `short_24_gemma12b`。
4. **阶段 4：单卡在线 FP8 破局（方案 A）与审计前全量运行（已归档至 `_archive_pre_audit_20261214/`）**
   - **已确认**：在 `gpu02` 空闲健康的 2 号 RTX A6000 上以 `TP=1`、`--quantization fp8`、默认 BF16 KV Cache 与非思考模式运行 `Gemma-4-26B-A4B-it`，保留本地真值不变并新增基于 `deployment_profiles.json`（`P3`）的置换式生产折算表。
5. **阶段 5：独立复查、用户拍板 `3B` / `3D` / `2W-A` 与第一轮集中修复重跑**
   - **已确认**：先输出完整独立复查报告与差异清单，按用户拍板落地 `3B`（严格一对一 SQL 匹配与全证据落盘 + `162` 轮重跑）、`3D`（对称 `p_clean` 折扣、去角色特权、对称 `M0` 贪心淘汰、`truth_v0` 判分与建表起计时）与 `2W-A`（保留 `mu_denom = max(rate_window_s, elapsed_obs_s)` 并同步正文表述）；建立 [audit_v5_ch1_consistency.py](sim/audit_v5_ch1_consistency.py) 五层审计器，修复实验一 `Decimal` 单次舍入、`--rescore-verify` 只读核验、实验二旁路审计 `shadow_dt_s` 完全隔离与 `unified_path_full_v5` Targeted 重跑及图 1-4/图 1-5 重绘。
6. **阶段 6：五轮独立只读 Codex `split-verify` 对抗核验闭环（Round 1–4 FAIL -> Round 5 PASS）**
   - **Round 1 (`FAIL`)**：定位实验一 CSV 二次舍入尾差、实验二已提交旁路计数混入管理耗时与 `55.9%`/`1,064,695 B` 同步遗漏、`SS04` `truth_v0` 误用与风险权重不对称、表 1-2 `E07`/`E08`/`E16` 舍入、`S-26` 格式异常及审计器缺口。全部关闭。
   - **Round 2 (`FAIL`)**：独立复算通过实验一、实验二刷新重跑、实验三 `162` 轮与 `26` 项 SHA-256；进一步揪出 `--rescore-verify` 缺文件隐式写入、短流竞争任务仍读取 `docs_by_eid` 新增文档（`doc_refund_supp_e01`、`doc_wh_exc_e13`）及更新通知、`competing_resp_hit` 无步骤证据直接放行、文档 RAG 联合集合覆盖，以及审计器 11 类对抗缺口与 `exp3 README` `4/4` 未更新。
   - **阶段 7（对应修复与纯 `docs_v0` 短流重跑）**：将 `--rescore-verify` 改为严格 fail-closed（`FileNotFoundError`）；在 `exp3_engine.py` 为竞争重放加入 `base_only=True` 与清零 `_base_v0` 通知，淘汰前保留预热 `v0` SQL/RAG 步骤证据；`run_exp3_multiscene.py` 改为严格一对一 RAG 匹配与全 24 轮 `competing` 实证判分（`scorer_version="one_to_one_v3"`）；在 `gpu02` 2 号卡（FP8，停机前确认显存释放至 `1 MiB`）重跑 24 轮短流并重算 `P3` 折算；同步升级审计器与 30 项 `sim/tests` 负例测试。
   - **Round 3–5 (`FAIL -> FAIL -> PASS`)**：Round 3 与 Round 4 相继清理正文第 1.5 节与设计文档第 1 节概览中残留的上一版短流摘要、补齐审计器 `competing_evidence_source` / `competing_resp_hit` / `competing_llm_ms` 耦合校核以及设计文档过时百分比/矛盾 `18/24` 防退化规则与 7 项定向负例测试。**第五轮只读 Codex `split-verify` 全面通过（`36/36` 额外短流篡改拦截、`26/26` SHA-256 精确匹配、工作区 `1,783` 个文件 `17,490,391,157` 字节零修改），输出 `VERDICT: PASS`。**

| 编号 | 状态 | 核心决定 | 依据与取舍 | 后果与复查条件 |
|---|---|---|---|---|
| K-01 | 已确认 | 实验三采用 **18 事件多场景评测集 + 4 条受控短流**（方案 B） | 覆盖 4 类依赖结构与 4 类影响程度，兼顾正收益、持平、全局失效与负例边界 | 取代原 9 事件方案；`eval_only` 与 `online_visible` 硬隔离且经 `7/7` 核验 |
| K-02 | 已确认 | 在线模型通过 `public_table_schema` + 模板保持 + 16 轮上限运行 | 自主模式禁用 `eval_only`，需向模型提供公开表语义字典及固定模板保留指令 | `E15`/`E18` 稳定通过，且经 `test_exp3_engine.py` 无泄漏单测核验 |
| K-03 | 已取代 | 初版真机降级使用 `Gemma-4-12B-it`（带思考链） | 当时因 GPU 1 风扇异常及 `TP=2` 卡死暂代；`12B` 思考过慢（`44–49 s`）且大区切换漏召 | 已作为历史归档保存于 `live_162_gemma12b` 与 `short_24_gemma12b`，不再作为主表 |
| K-04 | 已确认 | 实验三主表采用 **`Gemma-4-26B-A4B-it` 单卡在线 `--quantization fp8`** + BF16 KV | 2 号卡单卡 `25.07 GiB` 可跑且免改环境、`~108 tok/s`、统一全章三实验模型系列 | 若未来双健康卡 `TP=2` BF16 恢复可用，可对比精度与量化前差异 |
| K-05 | 已确认 | 采用**方案 A**：保持本地 SQLite 真值不变，新增只读 `P3` 生产组件折算 | 零人工 `sleep`、零真值破坏、复用已核验的 `deployment_profiles.json` | 严格分列“本地实测壁钟”与“基于 `P3` 实测组件的端到端折算” |
| K-06 | 已确认 | 采用**方案 3B**：实验三主表判分采用步骤级严格一对一匹配与单卡 FP8 `162` 轮重跑 | 杜绝多步骤共享同一结果哈希导致虚高通过率，完整落盘每步摘要与命中文档 | 全量 `162` 轮均经过独立最大二分匹配/一对一重算校验（`39/42/42`） |
| K-07 | 已确认 | 采用**方案 3D**：短流使用严格对称无特权估值、纯 `docs_v0` 与预热 `v0` 步骤实证判分 | 剥离角色特权、统一静态代理 $p_{\text{clean},i}=1/(1+0.15\cdot d_i)$ 与 `M0` 淘汰序、隔离 `base_db`/`docs_v0` 且取消缓存命中无证据自动放行 | 清零非 `v0` 文档泄漏（`0` 次），竞争路径组 `12/12` 全通，全 24 轮均有 `v0` 实证 |
| K-08 | 已确认 | 采用**方案 2W-A**：实验二保留 `mu_denom = max(rate_window_s, elapsed_obs_s)` | 避免短观测窗初期虚高放大更新率，将第 1.3.1 节文字精确对齐为“近期窗口与累计可观测时长中的较大值” | 实现、正文与审计一致 |

---

## 4. 当前已核验状态与实验一至三完整实测汇总

### 工作区与远端服务实时状态

- **核验时间：** 2026-12-15 10:21 +08:00
- **运行中服务：** 无。`gpu02`（`10.0.0.13`）8000 端口已在 24 轮短流重跑完成后执行 `~/g4/stop_gemma.sh 8000` 退出，`port 8000: free`；停机后 `nvidia-smi` 实测：0 号卡 `1 MiB / 0 %`、1 号卡 `Fan: ERR!` 异常占位（严禁触碰）、2 号卡释放回 `1 MiB / 0 %`、3 号卡为同机其他用户占用 `42,760 MiB`（严禁触碰）；SSH 端口转发已取消。
- **本地回归与交叉验收状态：** 最新全部修复写入后实跑六套本地验证链均以退出码 `0` 通过（`measure_repair_v2_sql_injected.py --rescore-verify` 输出 `29/30 = 96.6667%`；`sim/tests` `30/30 OK`；`test_exp3_engine.py` `5/5 OK`；`verify_exp3_multiscene.py` `7/7 PASS`；`dataset/verify/verify.py --all` `P0–P6` 全通过；`sim.audit_v5_ch1_consistency --check-all` Layer 1–5 全通过；`git diff --check` 通过）；第五轮独立只读 Codex `split-verify` 输出 **`VERDICT: PASS`**。六个 `v0.3.0` 核心冻结文件与原始 `repair_v2_*.jsonl`、`dataset/v1_long_v12` 均未修改。

### 实验一至实验三完整实测结果表（均已落盘核对）

| 实验 | 核心对象与口径 | 实测关键指标 | 结论与边界定位 | 原始出处 |
|---|---|---|---|---|
| **实验一（在线安全复用）** | `v1_test_4/5/6` 三流；分池 `0.25` 档；统一 HEAD `96.6667%` 标定（单次未舍入高精度） | **仅结构校验**：安全复用 `74.48`（语义 `61.07`）/百请求，全部误用 `4.9044`（静默 `4.3089`，其他 `0.5956`），前台 `1,180.81 ms`，P95 `6,484.91 ms`，准确率 `90.244%`，损失上界均值 `6.096 pp`。<br>**轻量反馈完整门控**：安全复用 `50.86`（语义 `35.98`），全部误用 `2.4756`（**-49.5%**；静默 `2.4422`，其他 **`0.0333`**），前台 `3,002.85 ms`，P95 `8,582.33 ms`，准确率 **`92.607%`**，上界 `1.829 / 3.974 / 3.614 pp`；合并覆盖率 **`79.849%`**（`13,520` 可判定 / `3,412` 跳过 / `15` 不一致，共 `16,932` 次语义放行），改判 `1,792` 次（`1,733→放`，`59→拒`）。<br>**原版完整门控**：安全复用 `46.81`，误用 `2.2600`，前台 `3,361.28 ms`，准确率 **`92.807%`**，上界 `2.855 pp`。 | **有效（控误用）**：非版本误用压至近零，覆盖与精度之间存在明确权衡，适用于命中前未知完整计划与工具键的在线场景。 | [exp1_table1_1.csv](sim/results/v5_ch1/exp1_table1_1.csv)<br>[summary_report.json](sim/results/v5_ch1/summary_report.json) |
| **实验二（统一字节调度）** | `v1_val_2` 峰值存活 `4,258,780 B` × 25% 锁定 **`1,064,695 B`**；三流均值；`15,000` 请求 | **固定分区配额**：前台 `2,177.76 ms`（P95 `7,601.00`），准确率 `90.753%`，净管理 `196.82 s`。<br>**统一池 LRU**：`2,552.47 ms`（P95 `7,576.62`），准确率 `92.318%`，净管理 `1.93 s`。<br>**统一池独立估值**：`1,811.68 ms`（P95 `6,732.48`），准确率 `90.589%`，净管理 `34.57 s`。<br>**无更新折扣调度**：`1,811.03 ms`，净管理 `122.96 s`。<br>**完整演进感知调度**：**`1,807.32 ms`**（**-17.0%** 对固定配额、**-29.2%** 对统一 LRU，P95 `6,732.48`），准确率 `90.593%`，净管理 **`125,998.7 ms`**（`126.00 s` / `8.40 ms/请求`，已彻底剔除试算与提交旁路审计均值 `29,383.5 ms`）；15 次运行均实际触发块级检索失效移除（`139–188` 次）。<br>**决策审计**：试算路径差异 `71.5%–74.7%`（提交 **`48.8%–52.5%`**），共享块差异 **`100.0%`**，提交折扣重排 **`28.0%–29.1%`**（试算 `54.1%` / **`55.9%`** / `54.9%`）。 | **空间共享主导收益（-370.44 ms）**；块级失效与共享块增益改变底层淘汰序，低冲突长流下净提速 `4.36 ms` 且管理开销较高，如实报告适用条件。 | [exp2_summary.csv](sim/results/v5_ch1/exp2_summary.csv)<br>[exp2_decision_audit.json](sim/results/v5_ch1/exp2_decision_audit.json) |
| **实验三（受控执行）** | 18 事件 + `BC01`–`BC06` 确定性执行（无模型推理） | 全项及边界 `18/18`、`6/6` 通过；18 事件总后端调用：**无缓存 `137` → 基本依赖图 `67` → 增强依赖图 `54` → 动态重放 `42`**（降 **`69.3% / 37.3% / 22.2%`**）；六项归因清晰分离。 | **机制纯增量完全坐实**：每条原理各自贡献可量化调用缩减。 | [table1_2_controlled.csv](dataset/darp_eval/exp3_multiscene/runs/controlled_01/table1_2_controlled.csv) |
| **实验三（162 轮自主真机 · `26B-A4B FP8` 主结果）** | 单卡 2 号 RTX A6000；`Gemma-4-26B-A4B-it` FP8；严格一对一判分 | **通过率（54 轮/组）**：完整 `39/54`（`72.2%`），基本 `42/54`（`77.8%`），动态重放 **`42/54`（`77.8%`）**（14/18 双局部全通；13/18 三组全通）。<br>**累计调用（全量 / 14 双通 / 13 三通）**：全量 `392 → 258 → 144`（**-63.27% / -44.19%**）；14 双通 `318 → 198 → 117`（**-63.21% / -40.91%**）；13 三通 `303 → 180 → 108`（**-64.36% / -40.00%**）；零回退；标准中位数建索引 `8.190 ms`、更新标脏 `0.0055 ms`、依赖 `779 B`。<br>**本地实测壁钟**：162 轮总标准中位 `11.05 s`（比 `12B` 归档快 **`3.74×`**，各组 `3.80–3.89×`）；14 双通配对差 `-108.63 ms` 至 `+27.32 ms`（首轮预热 `-699.57 ms`，第 2/3 轮 `+2.03 / -6.07 ms`）。<br>**置换式 `P3` 折算均值**：全量中位组件 `22,496.5 → 19,493.6 → 15,678.9 ms`（**-30.31% / -19.57%**，14 双通 `-31.71% / -17.65%`，13 三通 `-32.62% / -16.85%`）；全量均值组件 `30,470.7 → 22,586.8 → 18,038.1 ms`（**-40.80% / -20.14%**）。 | **核心强结论且子集稳健**：调用与 `P3` 折算大幅改善，明确揭示端到端壁钟取决于关键路径权重。 | [table1_2_summary.csv](dataset/darp_eval/exp3_multiscene/runs/live_162_gemma26b_fp8/table1_2_summary.csv)<br>[canonical_exp3_summary.json](dataset/darp_eval/exp3_multiscene/runs/live_162_gemma26b_fp8/canonical_exp3_summary.json) |
| **实验三（24 轮同口径对称纯净短流 · `26B-A4B FP8`）** | `SS01`–`SS04` × 2 对称策略 × 3 轮；`p_clean=1/(1+0.15·d_i)` 代理；纯 `docs_v0` 与清零通知 + 预热缓存 `v0` 步骤实证判分 | **零非 `v0` 文档泄漏，24/24 全量附步骤证据，目标任务 `18/24`，竞争任务路径 `12/12`、独立 `9/12`，双方双通 `15/24`**。`SS01`（`5,384 B`）总调用 **`5→4`**、`P3` **`-36.11%`**（双通 `3/3 vs 3/3`）；`SS02`（`7,892 B`）总调用 **`9→6`**、双通 `0/3→3/3`、`P3` **`-33.55%`**；`SS03`（`6,911 B`）总调用 **`7→3`**、双通 `0/3 vs 0/3`（双方竞争 `3/3` 且目标 `7/7` SQL，均漏 `rag_sla_RG04`）、`P3` **`-41.06%`**；`SS04`（`7,970 B`）调用同为 `3 vs 3`、双通 `3/3 vs 3/3`，路径组免去 `T6` 后端调用且对 `truth_v0` `7/7` 全通，因重生成回答致 `P3` **`+105.03%`**。 | **纯净基线揭示效益与重生成权衡**：`SS01–SS03` 带来 `33.55%–41.06%` `P3` 降幅，`SS04` 展现紧预算重生成代价。 | [table1_3_short_streams.csv](dataset/darp_eval/exp3_multiscene/runs/short_24_gemma26b_fp8/table1_3_short_streams.csv)<br>[table1_3_prod_projection.csv](dataset/darp_eval/exp3_multiscene/runs/short_24_gemma26b_fp8/table1_3_prod_projection.csv) |

---

## 5. 备选路线、已否决项与已取代决策

| 编号 | 备选方案或旧状态 | 当前状态 | 原因与证据 | 重开条件 |
|---|---|---|---|---|
| A-01 | 第四版正文及 `12 月 9 日设计基线`（分池容量 + 后台主动维护） | 已取代（保留历史对照） | 第五版已完成“统一字节调度 + 在线轻反馈 + 按需局部修复”重构并全部重跑实证 | 仅作历史对照引用 |
| A-02 | `Gemma-4-12B-it`（单卡带思考链）作为实验三主模型 | 已取代（归档于 `live_162_gemma12b`） | 思考链过慢（`44–49 s`）且在 `E11/E16/SS03` 漏召明显；`26B-A4B FP8` 统一全章模型 | 不建议重用；仅可作不同体量模型行为备注 |
| A-03 | 在本地 SQLite 工具内人为插入 `time.sleep` 模拟慢库 | 已否决 | 人工延迟无真实系统支撑，易引发审稿质疑 | 永久否决 |
| A-04 | 将 19 个多场景 SQLite 全部 100 倍扩容（~19 GB）并用 ONNX 重排物理重跑 162 轮 | 暂缓（被方案 A 替代） | 实施改造与真值哈希重构工作量大，当前方案 A 已基于实测 `P3` 分量提供精确可核对折算 | 若外审明确要求全量真机物理连接百万行网关跑端到端壁钟时再按需实施 |
| A-05 | 将旧失效回答保留作为局部文字改写修复材料 | 暂缓（条件性保留讨论） | `brief_followup` 先导中局部改写相对直接重生成中位多耗 `+215/+538/+530 ms`，未达负收益门槛 | 仅当长文段输出任务具备独立分段交付与实测负时延差时再纳入容量竞价 |
| A-06 | 将检索内部混合重排优化纳入第 1.3.2 节主线 | 已否决 | 混合检索先导（446/864 省重排）保留于 `exp_motivation/hybrid_retrieval_pilot/` 作为旁支资产 | 不混入实验三主线 |

---

## 6. 产物与来源总表（含完整 SHA-256 校验码）

所有路径均以项目根目录 `MasterGraduationProject/` 为起点，均为**工作区已更新或新增文件（尚未提交到 Git）**：

| 编号 | 产物或源码路径 | 定位与权威性 | 完整 SHA-256（2026-12-15 核验） |
|---|---|---|---|
| S-01 | [README.md](README.md) | 项目总入口与任务路由 | `9B61519D1A0A19575F397E7DB9E87239F6151BDEEF40ECEF37D2C80A08F264A7` |
| S-02 | [AGENTS.md](AGENTS.md) | 写作规范、冻结边界与协作纪律 | `23FAD1379DBF6633BD438410889D3107832AF568147B6B4744CC62461F139737` |
| S-03 | [design/current/README.md](design/current/README.md) | 一、二章设计规格索引 | `53B142BF4C8E693E75957E816B21306B0A70C944219913046DF4A9A45D0077B9` |
| S-04 | [thesis/ch1/第一章_改后初稿_第五版.md](thesis/ch1/第一章_改后初稿_第五版.md) | **第五版第一章权威正文** | `91AAAE3AA88537BC7D31A1312BDB53C5CF280B96E023116B123D7E0437585B23` |
| S-05 | [design/research/第五版第一章_实验设计_2026-12-11.md](design/research/第五版第一章_实验设计_2026-12-11.md) | 第五版总实验协议与执行汇总 | `2290C8F23AE840E4565AFEF77B8E6222AAFADB553CCAECD74439F96D185EF3E1` |
| S-06 | [design/research/第五版实验三_多场景局部修复评测集规格_2026-12-14.md](design/research/第五版实验三_多场景局部修复评测集规格_2026-12-14.md) | 18 事件与 4 短流权威设计规格 | `D658564231D90DE74D83994C156EF55F1BB0C9D2EE4E04AFA740AF362B75D221` |
| S-07 | [sim/unified_byte_scheduler.py](sim/unified_byte_scheduler.py) | 统一字节演化感知调度仿真核 | `260F53D55F46770A9C812A1239BD0ED2F64BE4683635377CACC9BFD69658D8D4` |
| S-08 | [sim/run_v5_experiments.py](sim/run_v5_experiments.py) | 实验一、二批跑脚本 | `B8E84C44658F1FD6D3AF8788F30CECFD759CCA85CBA32C3EBEFEDC0EDB85305E` |
| S-09 | [sim/plot_v5_ch1_figures.py](sim/plot_v5_ch1_figures.py) | 图 1-4、图 1-5 论文配图脚本 | `64B78BF35D391145AC0FE093CE7222E3427C071B9EF398C999D6F6AE76CE0690` |
| S-10 | [sim/audit_v5_ch1_consistency.py](sim/audit_v5_ch1_consistency.py) | 五层只读一致性审计器 | `6AADC48D2F3761BFAE119C57236D71DD2504C44463815774D5294F33CB581691` |
| S-11 | [sim/results/v5_ch1/exp1_table1_1.csv](sim/results/v5_ch1/exp1_table1_1.csv) | 实验一完整 18 行实测表 | `0CCD3795D46E8AC559EE968FED1CB5EFAEB92A372012B7479F92EFE8260CF462` |
| S-12 | [sim/results/v5_ch1/exp2_summary.csv](sim/results/v5_ch1/exp2_summary.csv) | 实验二 15 组实测汇总表 | `C03FFB826BCAA5431990CCBA7EC1C029ABFDD0457F74B2FDF285EEF3E59B3501` |
| S-13 | [sim/results/v5_ch1/exp2_decision_audit.json](sim/results/v5_ch1/exp2_decision_audit.json) | 实验二旁路淘汰审计日志 | `07A0EF8A67DE7894337ABDB5E58FFFFFC8B22507FD30F7770938F9B342FBD639` |
| S-14 | [sim/results/v5_ch1/v5_budget_lock.json](sim/results/v5_ch1/v5_budget_lock.json) | `v1_val_2` 25% 预算锁定契约 | `0BD0580B352B834D174245ABBCBED6DBB672A5404F9A511949E6242D51DFA43E` |
| S-15 | [dataset/costs/repair_v2/repair_v2_rescored_provenance.json](dataset/costs/repair_v2/repair_v2_rescored_provenance.json) | `29/30` 标定重评只读溯源记录 | `9D930F1889F1384D0F1D0A4DF923FCD801C18314284CCE14E2EEEC3E3A47459D` |
| S-16 | [dataset/darp_eval/exp3_multiscene/README.md](dataset/darp_eval/exp3_multiscene/README.md) | 实验三目录索引与运行指南 | `150FD5A5654E712791D590CFA08785C4E0125A46FFEFE46CF0756C3402FEBE43` |
| S-17 | [dataset/darp_eval/exp3_multiscene/exp3_engine.py](dataset/darp_eval/exp3_multiscene/exp3_engine.py) | 实验三双源缓存、依赖图与对称短流引擎 | `5537FA216FA77407243D36A295491C17FADEC828917CD32DB1693DBCA1CE4A0F` |
| S-18 | [dataset/darp_eval/exp3_multiscene/run_exp3_multiscene.py](dataset/darp_eval/exp3_multiscene/run_exp3_multiscene.py) | 实验三受控/自主/短流运行器 | `8E468673AD8977E8ECB52063977AFD57CC56908DAFB6612E34A32E2B4009CD0B` |
| S-19 | [dataset/darp_eval/exp3_multiscene/project_prod_latency.py](dataset/darp_eval/exp3_multiscene/project_prod_latency.py) | 置换式 `P3` 实测生产组件折算器 | `DA210CE8180FEDF31F49F7ED86505B666193BA35A6C9AE1AE1E74D84A7F76DA4` |
| S-20 | [dataset/darp_eval/exp3_multiscene/verify_exp3_multiscene.py](dataset/darp_eval/exp3_multiscene/verify_exp3_multiscene.py) | 实验三 `7/7` 隔离与真值校验器 | `2EC483F988A973693E7CB8DBC2CE583CD4145642ED651EA8FA45F47983627459` |
| S-21 | [runs/controlled_01/table1_2_controlled.csv](dataset/darp_eval/exp3_multiscene/runs/controlled_01/table1_2_controlled.csv) | 实验三受控执行 18 事件总表 | `8D6FBF39248D2165CFC7B3D8E3174FA3786034F877C554DADE463C4DC498C43D` |
| S-22 | [runs/live_162_gemma26b_fp8/table1_2_summary.csv](dataset/darp_eval/exp3_multiscene/runs/live_162_gemma26b_fp8/table1_2_summary.csv) | 162 轮自主真机主表（`26B FP8`） | `307A4B67C9F7C33B3A27CBC0CDF24C1985D4F41B51379343ECEFB5FD3FF25157` |
| S-23 | [runs/live_162_gemma26b_fp8/table1_2_prod_projection.csv](dataset/darp_eval/exp3_multiscene/runs/live_162_gemma26b_fp8/table1_2_prod_projection.csv) | 18 事件 `P3` 生产耗时折算表 | `9CAD1DA7235D7EBFE336304218DFA7C182464B2383C5446880B52C9FE9FA0E1E` |
| S-24 | [runs/live_162_gemma26b_fp8/canonical_exp3_summary.json](dataset/darp_eval/exp3_multiscene/runs/live_162_gemma26b_fp8/canonical_exp3_summary.json) | 实验三规范化统计总摘要 | `BA5388A62CB3565E0C6AB9B80DBDDBFD59B387D1ED4A8D29D3176C063DDB6B0D` |
| S-25 | [runs/short_24_gemma26b_fp8/table1_3_short_streams.csv](dataset/darp_eval/exp3_multiscene/runs/short_24_gemma26b_fp8/table1_3_short_streams.csv) | 24 轮对称短流验证主表（`26B FP8`） | `431DFBCBB9E04CB1D739131F1FE4F6538A3077C792138CA1B8D31E39F9ED02E1` |
| S-26 | [runs/short_24_gemma26b_fp8/table1_3_prod_projection.csv](dataset/darp_eval/exp3_multiscene/runs/short_24_gemma26b_fp8/table1_3_prod_projection.csv) | 4 条短流 `P3` 生产耗时折算表 | `42C4F4AA5FEBBEC122A26E0CDACCE878846387BBF1482428A7DE5239A15B5502` |

### 补充复查与核验档案（`S-01`–`S-26` 审计表外）

| 档案路径 | 角色 | SHA-256 / 说明 |
|---|---|---|
| [第五版第一章_复查修复与Codex交叉核验记录_2026-12-14.md](design/research/第五版第一章_复查修复与Codex交叉核验记录_2026-12-14.md) | 复查根因、`3B`/`3D`/`2W-A` 决策、五轮 Codex `split-verify` 闭环记录 | `48793ED61B74F5CA2767E572D7B8F09B7882D119234D9658E9E5ABA5A8E40320` |
| [第五版第一章_Gemini独立复查提示词_2026-12-14.md](design/research/第五版第一章_Gemini独立复查提示词_2026-12-14.md) | 本轮独立复查任务书 | 已随复查完整执行 |
| [第五版第一章_实验一与实验三独立复查清单_2026-12-14.md](design/research/第五版第一章_实验一与实验三独立复查清单_2026-12-14.md) | Codex 独立复查清单参照 | 与任务书互参对照 |

---

## 7. 运行环境、硬件红线与只读核验 / 复现命令

### 运行环境与硬件红线

| 项目 | 详情 |
|---|---|
| 操作系统与 Shell | Windows NT 10.0（build 26100），Windows PowerShell `5.1.26100.10248` |
| Python 与工具链 | `Python 3.14.10`（AMD64）；已安装 `numpy`、`scipy`、`jsonschema`、`onnxruntime`、`tokenizers`、`matplotlib` 等 |
| 凭据变量名（严禁记录密钥值） | `dataset/.env.gpu02` 仅使用环境变量名 `LLM_BASE_URL`、`LLM_API_KEY`、`LLM_MODEL_SMALL`、`LLM_MODEL_LARGE`；`gpu02` 远端使用 `$HOME/g4/api.env` 中的 `VLLM_API_KEY` |
| `gpu02` 节点硬件提示 | 1 号 RTX A6000 存在风扇硬件故障（`Fan: ERR!`, `100%` 空转），**严禁使用 1 号卡或未经 `nvidia-smi` 检查直接抢卡**；3 号卡在最近一次观测中有其他用户任务占用（`42,760 MiB`）；如需再跑 `gemma-4-26B-A4B-it`，在空闲健康卡上用 `TP=1 --quantization fp8` 与默认 BF16 KV 即可，经本机 SSH `-L 127.0.0.1:8000:127.0.0.1:8000` 转发时注意设置 `NO_PROXY=127.0.0.1,localhost` |
| PowerShell 跨 SSH 注意事项 | 本机向 `gpu02` 传 bash 脚本时，须消除 `\r` 并做 UTF-8 Base64 编码转发，避免 BOM 或 CRLF 报错 |
| 外部主机网络阻塞 | 本机当前无法连通 `k8s-15`（别名 `gpu3090`, `10.0.0.9`）跳板机（`114.212.131.71:22`、`114.212.135.20:22`、`114.212.135.74:22` 均 `Connection closed`） |

### 只读核验与全量复现命令

```powershell
# 在 MasterGraduationProject 根目录运行：

# 1. 六套核心回归（代码、标定只读、隔离与冻结数据零失败标准）
python dataset/costs/measure_repair_v2_sql_injected.py --rescore-verify
python -m unittest discover -s sim/tests -p "test_*.py"
python -m unittest dataset/darp_eval/exp3_multiscene/test_exp3_engine.py
python dataset/darp_eval/exp3_multiscene/verify_exp3_multiscene.py
python dataset/verify/verify.py --all
python -m sim.audit_v5_ch1_consistency --check-all

# 2. 格式空白核验
git diff --check -- SESSION_HANDOFF.md README.md design/current/README.md thesis/ch1/第一章_改后初稿_第五版.md design/research/第五版第一章_实验设计_2026-12-11.md dataset/darp_eval/exp3_multiscene/README.md

# 3. 无 GPU 重跑 P3 折算与 Stage 3 画图
python dataset/darp_eval/exp3_multiscene/project_prod_latency.py --live-dir dataset/darp_eval/exp3_multiscene/runs/live_162_gemma26b_fp8 --short-dir dataset/darp_eval/exp3_multiscene/runs/short_24_gemma26b_fp8
python sim/plot_v5_ch1_figures.py
```

---

## 8. 未决问题、风险与证据边界

| 编号 | 类别 | 问题描述 | 已知现状与冲突边界 | 是否阻塞 | 所需处理 |
|---|---|---|---|---|---|
| O-01 | 外部依赖 | `k8s-15` 远端数据集目录同步未执行 | 实测已知跳板机 IP（`114.212.131.71`、`114.212.135.20`、`114.212.135.74`）22 端口关闭 | 阻塞同步，不阻塞论文完成 | 恢复校园网或确认新跳板机端口后，使用 `rsync`/`scp` 同步并跑通远程 `verify_exp3_multiscene.py` |
| O-02 | 版本状态 | 当前多份改动与新增产物尚未提交到 Git；父仓库 `../ThatsNOTMyBusiness/` 有无关修改 | 若误用 `git add -A` 会混入其他项目文件 | 否 | 后续提交时显式限定路径至 `MasterGraduationProject/` |
| O-03 | 口径边界 | 本地实测壁钟与 `P3` 实测组件折算并存；`Gemma-4-26B-A4B-it` 单卡 FP8 量化；短流采用静态风控代理 $1/(1+0.15\cdot d_i)$ 及预热 `v0` 实证判分 | 全章已采用统一严格标记与坦诚披露，严禁后续文字删去“折算口径”、“FP8 单卡”、“4 个全组未通事件”、“`SS03` 漏 `rag_sla_RG04`”或“`SS04 +105.03%`” | 否 | 后续润色或翻译英文摘要时同步保持口径一致 |
| O-04 | 后续写作 | 论文进入参考文献统一编排、格式排版（Word/LaTeX 导出）与第二章衔接 | 第一章定稿与实验数据条件齐备，[参考文献汇总](thesis/ch1/第一章_参考文献汇总.xlsx) 与第五版末尾引用待最终合并校对 | 否 | 按学校模板开展统稿与文献交叉核验 |

---

## 9. 按序可执行下一步行动清单

| 顺序 | 行动描述 | 预期输出 | 验收标准 | 依赖前提 | 建议负责 | 状态 |
|---:|---|---|---|---|---|---|
| 1 | 连通性探测 `k8s-15` 跳板机并同步 `dataset/darp_eval/exp3_multiscene/` | 远端 `/data1/jgd/workplace/agent_trace_dataset/darp_eval/exp3_multiscene/` 与本地一致 | 远程运行 `python verify_exp3_multiscene.py` 返回 `7/7 PASS`，且六个 `v0.3.0` 冻结核心文件未变 | 校园网或跳板机 SSH 恢复 | Agent / 用户 | Blocked（网络） |
| 2 | 在 `MasterGraduationProject/` 范围做清洁 Git 提交（或归档打标签） | 本章工作树全部改动独立入库 | `git status` 在 `MasterGraduationProject/` 内无意外遗漏，未混入 `../ThatsNOTMyBusiness/` | 用户确认提交时机 | 用户 / Agent | Ready |
| 3 | 第一章全文参考文献校对、Word/排版导出及第二章推进 | 符合学位论文规范的排版章节稿与参考文献表 | 图表编号（表 1-1 至 1-3、图 1-1 至 1-5）、文献脚注与论文正文完全闭合 | 本章第五版已定稿并通关 | Agent / 用户 | Optional |

---

## 10. 可复制的续作提示词

```text
请先按顺序只读 MasterGraduationProject/AGENTS.md、MasterGraduationProject/README.md 与 MasterGraduationProject/SESSION_HANDOFF.md，执行第 7 节的六套本地核验链（含 python -m sim.audit_v5_ch1_consistency --check-all）与 git diff --check，确认工作区第五版正文（thesis/ch1/第一章_改后初稿_第五版.md）、实验一至三数据及六个 v0.3.0 冻结核心文件完整无误。

当前第五版第一章的全部正式实验、独立复查后的 3B/3D/2W-A 修复（含 24 轮纯 docs_v0 对称短流重跑）、六套本地回归以及第五轮独立只读 Codex split-verify（VERDICT: PASS）已全部完成并闭环。请勿重开已定案的 3B/3D/2W-A 或方案 A/B 决策，直接按第 9 节顺序接续处理：
1. 如当前网络已可连接 k8s-15（gpu3090），先只读探测连通性与 /data1/jgd/workplace/agent_trace_dataset 空间，随后将 dataset/darp_eval/exp3_multiscene/（含 runs/，不触碰任何冻结核心文件）同步过去并在远端验证 verify_exp3_multiscene.py 输出 7/7 PASS；若仍不可达，向我确认新跳板机地址或代理方式。
2. 如需执行清洁 Git 提交、参考文献核查、Word 排版导出或推进第二章，请严守 AGENTS.md 写作规范与统计口径（保留本地实测壁钟与 P3 折算区分、静态代理与预热 v0 实证说明及 SS03/SS04 边界），且提交时严禁混入 ../ThatsNOTMyBusiness/ 下的无关修改。
```

---

## 11. 待确认优先级清单

| 优先级 | 问题或缺失确认项 | 对后续工作的影响 | 未确认前的安全默认值 |
|---:|---|---|---|
| 1 | `k8s-15`（`10.0.0.9` / `gpu3090`）当前可用的跳板机地址、端口或校园网代理状态 | 决定能否执行第 9 节动作 1 的远端数据集同步与远程 `7/7` 校验 | 保持本地 `dataset/darp_eval/exp3_multiscene/` 完好并暂不触发阻塞 SSH |
| 2 | 是否立即将 `MasterGraduationProject/` 当前全部工作区修改提交至 Git `main` | 决定版本基线固化与后续排版/第二章分支起点 | 保持工作区只读稳态，等待用户明确授权后仅分目录暂存提交 |

---

## 12. 本会话议题覆盖对照表

| 讨论议题 | 最终结果 | 交接位置 |
|---|---|---|
| 第 1.3.2 节算法梳理与实验三 18 事件 + 4 短流扩充（方案 B） | 已确认并实施 | 第 2 节 `D-03`、`U-01`；第 3 节 `K-01` |
| `gpu02` 硬件告警避让、单卡 FP8 `Gemma-4-26B-A4B-it` 部署及 `P3` 折算（方案 A） | 已确认并替代 `12B` 归档 | 第 3 节 `K-03`–`K-05`；第 5 节 `A-02`、`A-04` |
| 独立复查后的三项路线拍板（`3B` 一对一判分、`3D` 对称纯 `docs_v0` 短流、`2W-A` 更新率分母） | 已确认并全部落实重跑 | 第 2 节 `U-05`；第 3 节 `K-06`–`K-08` |
| Codex 五轮只读 `split-verify`（`Round 1–4 FAIL -> Round 5 VERDICT: PASS`） | 已完成并闭环 | 第 2 节 `D-08`；第 3 节阶段 6；第 6 节补充档案 |
| `k8s-15` `/data1/jgd/workplace/agent_trace_dataset` 远端同步 | 外部网络阻塞待恢复 | 第 1 节；第 2 节 `D-07`；第 8 节 `O-01`；第 9 节动作 1 |
| 第一章参考文献排版导出与第二章衔接 | 已具备条件，列为可选后续动作 | 第 8 节 `O-04`；第 9 节动作 3 |
