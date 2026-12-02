# 契约变更记录

规则：任何对 `schema/`、`contracts/`、`config/`、`common/` 的改动都必须在此登记，
写明原因、影响范围与已通知的 agent。

## 2026-11-30 · v0.9.0

**变更**：零破坏冻结 `v0.3.0` 主干数据与 `v0.8.0` 三部署双模型真机标定，完成两项生产级规模与真实负载升级：（1）**20,000 篇文档 / 100,170 块生产级 RAG 语料与块向量扩容及 6 阶段全量重排实测**；（2）**基于 FAST'25 Mooncake 与 OSDI'24 Azure 真实生产轨迹的请求流嫁接**（保留全部 `v0.8.0` 地面真值语义与零未来快照泄漏）。

- **生产级 RAG 语料扩容与 10 万块真机检索基准**（`knowledge/build_prod_scale_corpus.py` + `tools/build_scale_chunk_embeddings.py` + `costs/measure_rag_rerank.py --scale prod`）：
  - 确定性扩容至 **20,000 篇唯一文档（10×）/ 100,170 块总计 / 单快照 90,910 活跃块（20.16×）**，完整保留 6,000 行核心版本化文档与 13,770 核心块，新增 18,000 篇同域多类业务干扰文档（86,400 块）经 `Xenova/bge-small-zh-v1.5` ONNX 编码（`100,170 × 512` float32 L2 归一化，产物 `docs_scale_100k.jsonl` 与 `chunk_embeddings_100k.npz` 不进 Git 与顶层 MANIFEST，元数据 `knowledge/scale/meta.json` 与 `embeddings/scale/meta.json` 纳入版本控制与校验）。
  - 300 条标定请求 6 阶段实测（`costs/rag_rerank_scale_costs.csv`、`costs/rag_ir_scale_eval.csv`、`embeddings/calibration/rag_rerank_scale_300.jsonl`，全部 `measured=1`）：
    - 相对 13.7k 基线，**BM25** p50 由 11.42 ms → **150.84 ms（13.2×）**，**Dense** p50 由 4.15 ms → **62.09 ms（15.0×）**，**Hybrid RRF（无重排）** p50 由 27.04 ms → **235.58 ms（8.7×，p95 352.71 ms）**；交叉编码器重排 Top-20 维持 $O(K)$ 常数级（p50 **1,694.72 ms**），端到端 `e2e_rag` p50 **1,922.37 ms** / p95 **2,482.41 ms** / mean **1,966.66 ms**。
    - 20× 活跃块干扰下检索难度显著上升：`hybrid_rrf_rerank_dynamic` 的 `doc_R@5` 由 20.05% → **12.60%**、`MRR@5` 由 0.5587 → **0.3531**、动态截断返回块数 `avgK` 由 4.63 → **6.11**（`tau=0.50`）。
- **真实生产追踪嫁接流**（`events/build_real_trace_streams.py` + `events/trace_grafting_diagnostics.json`）：
  - 基于官方 FAST'25 Mooncake `toolagent_trace.jsonl`（23,608 条真实工具型智能体调用）与 OSDI'24 Azure `trace2023_conv.csv` 构造两条 3,000 请求真迹嫁接流 `events/streams/trace_mooncake_3000.jsonl` 与 `events/streams/trace_azure_3000.jsonl`，完整继承 `request_stream` 契约与 `v0/v1/v2` 快照因果约束：
    - `seed42`（合成基线）：`CV=1.065`，`Gini=0.428`，`Top20%=51.8%`，`LRU={C15: 6.5%, C30: 12.6%, C50: 19.7%}`；
    - `trace_mooncake_3000`：**`CV=4.172`**（重尾突发性近 4× 合成流），**`Gini=0.587`**，**`Top20%=67.1%`**，**`LRU={C15: 50.5%, C30: 54.83%, C50: 57.53%}`**；
    - `trace_azure_3000`：`CV=1.010`，**`Gini=0.688`**，**`Top20%=73.8%`**，**`LRU={C15: 41.33%, C30: 51.00%, C50: 58.87%}`**。
- **远端 `10.0.0.9`（RTX 3090）全栈迁移与 PyTorch FP16 GPU Rerank 实测对照**：
  - 将 `dataset-v0.9.0` 完整迁移至 `10.0.0.9:/data1/jgd/workplace/agent_trace_dataset/`（离线补齐 `docs_scale_100k.jsonl` 与 444.5 万行 `prod_scale.sqlite`，隔离 venv 复用 `torch 2.8.0+cu128`，远端 `verify/verify.py --all` 62 / 62 PASS 且 6 个冻结核心 SHA-256 逐字节一致），保持大模型推理节点留驻 `gpu02`。
  - 新增 `costs/rag_pipeline.py` 与 `costs/measure_rag_rerank.py` 的 `--backend torch_gpu` 双后端支持，在单张 RTX 3090 上完成 300 条 × 4 模式 GPU FP16（`bge-small-zh-v1.5` + `bge-reranker-v2-m3` + GPU 张量内积）全量实测对照：
    - **13,770 块基线**（`rag_rerank_gpu_costs.csv` / `rag_ir_gpu_eval.csv`）：`query_encode` p50 **3.91 ms**、`dense` p50 **0.40 ms**、`rerank` p50 **38.86 ms**（较 CPU INT8 1,822.74 ms 加速 **46.9×**）、端到端 `e2e_rag` p50 **56.19 ms** / p95 **69.53 ms**（较 CPU 1,856.43 ms 加速 **33.0×**）；`MRR@5 = 0.5736`、`NDCG@5 = 0.2556`。
    - **100,170 块扩容**（`rag_rerank_scale_gpu_costs.csv` / `rag_ir_scale_gpu_eval.csv`）：`dense` p50 降至 **0.87 ms**（加速 **71.4×**）、`rerank` p50 降至 **37.41 ms**（加速 **45.3×**），CPU 倒排 `bm25`（p50 **163.47 ms**）反超重排成为最大阶段，端到端 `e2e_rag` p50 **212.98 ms** / p95 **309.74 ms**（较 CPU 1,922.37 ms 加速 **9.0×**）；`MRR@5 = 0.3622`。
  - 新增 `costs/measure_act_prod.py` 的 `--out-suffix` / `--env-label` 支持，在 `10.0.0.9`（64 核 Linux / 251 GiB RAM，444.5 万行 `prod_scale.sqlite`）补跑全量 `c=1/8/16` ACT 网关对照（`act_prod_linux_costs.csv` / `act_prod_linux_300.jsonl`）：`c=1` p50 **146.81 ms**（mean **241.74 ms**）、`c=8` p50 **343.40 ms**（p95 **1,059.61 ms**）、`c=16` p50 **760.09 ms**（p95 **3,197.34 ms**，其中 `pool_wait` p50 **568.42 ms** 占 **74.8%**）。
- **新增第 3 开源模型家族 / 第 4 组模型部署 `gpt-oss-20b` 全套 5 项真机实测**（`gpu02` 单张 A6000 `TP=1`，`MXFP4 MoE 21B-3.6B`，`max_tokens=8192`，`workers=8`，隔离落盘于 `embeddings/calibration/models/gpt-oss-20b/`）：
  - `main_300`（n=300，零截断、零空输出）：`plan` p50 **9,129.6 ms**（mean 9,368.8 ms），`resp` p50 **9,339.0 ms**（mean 9,919.1 ms），总计 p50 **18,586.5 ms** / p95 **27,590.5 ms** / mean **19,287.9 ms**（`token_total = 653,226`），精准填补 `gemma-4`（7.2 s）与 `qwen3.8-27b`（119.4 s）之间的中速推理档位；
  - `branch_120`（n=120）：全量 p50 **20,247.9 ms** vs 缓存命中 p50 **6,099.9 ms**（**净省 69.87%**）；
  - `repair_40`（n=40）：`local_rewrite` p50 **15,401.9 ms**，`dual_verify` p50 **8,771.0 ms**，`full_regen` p50 **16,935.9 ms**，通过率 **13.33%** / 回退率 **86.67%**（随模型推理强度单调收敛：`gemma-4` 66.67% → `gpt-oss-20b` 13.33% → `qwen3-27b` 0.0%）；
  - `plan_adapt_30`（n=30）：`adapt_plan` p50 **8,167.2 ms** vs `full_plan` p50 **10,043.4 ms**，返工率 **66.67%**；
  - `concurrency`（48 × 3 档）：`c=1` p50 **4,387.5 ms**、`c=8` p50 **8,766.3 ms**、`c=16` p50 **9,990.3 ms**（mean 4.51 → 8.90 → 10.54 s）；已通过 `writeback_model_suite.py --keep-fast-slot` 汇总进 `path_costs.csv`（238 行）、`model_concurrency_costs.csv`（9 行）与 `model_comparison.json`（4 个模型档案）。
- `tools/gen_manifest.py` + `tools/stage_motivation.py` + `verify/verify.py`：清单跳过大体积可一键重建扩容文件（保留 `meta.json`）；动机实验投影增至 29 个文件；验收器升版至 `0.9.0` 并扩至 **62 项断言（62 / 62 PASS）**。

## 2026-11-29 · v0.8.0

**变更**：零破坏冻结 `v0.3.0` 主干数据与 `v0.7.0` `gemma-4-26b-a4b` 全套快模型标定，在 `gpu02`（2×RTX A6000 TP=2，vLLM）上完成 **`qwen3.8-27b-gpu02`**（Dense 27B 思考模型）全套 5 项平行真机标定，形成**三部署 / 双模型架构**（单卡慢思考 `local-qwen3-8-27b` + `gpu02` 高速 `qwen3.8-27b-gpu02` + `gpu02` MoE 快模型 `gemma-4-26b-a4b`）完整横向对照。

- **`qwen3.8-27b-gpu02` 全套 5 项真机实测结果**（隔离落盘于 `embeddings/calibration/models/qwen3.8-27b-gpu02/`，`max_tokens=8192`，`workers=8`）：
  - **Suite 1 (`main_300`, n=300, 零截断、零空输出)**：`plan` p50 **33,788.3 ms**（mean 36,062.6 ms），`resp` p50 **73,571.7 ms** / p95 159,468.8 ms（mean 83,384.7 ms），总耗时 p50 **109,335.4 ms** / mean **119,447.4 ms**（相对 `v0.3.0` 单卡 198.9 s 提速 **1.66×**），`token_total = 1,041,449`。
  - **Suite 2 (`branch_120`, n=120)**：全量 p50 **120,576.4 ms** vs 缓存命中 p50 **24,577.2 ms**（**净节省 79.62%**，优于 `gemma-4` 的 67.6%）。
  - **Suite 3 (`repair_40`, n=40, 30 变更)**：`local_rewrite` p50 **173,844.9 ms**，`dual_verify` p50 **34,356.2 ms**，`full_regen` p50 **139,910.9 ms**；**重要实证发现**：强思考模型作双校验器时若仅给文本文档不附 SQL 执行结果，会严格判定数值无文本依据导致 100% 触发回退，直接佐证 C3 在线双检必须同时注入 `act` 数值证据。
  - **Suite 4 (`plan_adapt_30`, n=30)**：`adapt_plan` p50 **52,056.0 ms** vs `full_plan` p50 **38,562.7 ms**，返工率 **83.33%**（进一步印证 `plan` 复用应采用结构化参数绑定或轻量适配模型）。
  - **Suite 5 (`concurrency`, 48 × 3 档)**：`c=1` p50 **57,334.0 ms**（mean 65.4 s）、`c=8` p50 **68,228.6 ms**（mean 72.5 s）、`c=16` p50 **70,756.0 ms**（mean 80.1 s，vLLM 批处理吞吐扩展良好）。
- `costs/writeback_model_suite.py`：新增 `--keep-fast-slot` 参数，保留 `gemma-4-26b-a4b` 作为 `P3` 快模型底座的同时，将 `qwen3.8-27b-gpu02` 写入 `costs/path_costs.csv`（232 行）、`costs/model_concurrency_costs.csv`（6 行）、`costs/model_comparison.json`（3 部署档案）及 `config/params.json::model_suites`。
- `tools/stage_motivation.py`：同步投影 `qwen3_gpu02_suite_summary.json` 至 `exp_motivation/data/`（共 20 个同源只读文件）。
- `verify/verify.py`：升版至 `0.8.0` 并增加双模型槽位完整性校验（**60 / 60 PASS**）。

## 2026-11-29 · v0.7.0

**变更**：零破坏冻结 `v0.3.0` 主干数据与 300 条 `qwen3.8-27b` 慢模型主标定，在公用 GPU 服务器 `gpu02`（2×RTX A6000 TP=2，vLLM `0.32.0+cu129`）上对 **`gemma-4-26b-a4b`** 一次性跑通全套 5 项真机模型标定并完成回填与多模型隔离落盘，使 **`P3_fast_modern_rag_prod_act` 达成模型 / RAG / ACT 三段 100% 真机 `measured`**，且为后续无缝切换 `Qwen3.8-27B` 预留即插即用多模型槽位。

- `tools/run_full_model_suite.py` + `costs/writeback_model_suite.py`：统一 5 套件断点续跑标定器与多模型回填器；所有模型明细隔离存于 `embeddings/calibration/models/<slot>/`（含 `main_300` / `branch_120` / `repair_40` / `plan_adapt_30` / `concurrency` 与 `suite_summary.json`），不覆盖既有 `qwen3.8-27b` 产物。
- **`gemma-4-26b-a4b` 全套 5 项真机实测结果**（`max_tokens=8192`，`workers=4`，零截断、零空输出）：
  - **Suite 1 (`main_300`, n=300)**：`plan` p50 3,077.0 ms / mean 3,104.2 ms，`resp` p50 3,966.9 ms / p95 7,644.8 ms / mean 4,140.8 ms，总耗时 p50 **7,163.1 ms** / p95 10,846.0 ms / mean **7,245.1 ms**，`token_total = 397,360`；同步落盘 `events/real_calibration_300_gemma-4-26b-a4b.csv`。
  - **Suite 2 (`branch_120`, n=120 全覆盖)**：全量 p50 **8,067.7 ms** vs 缓存命中 p50 **2,613.7 ms**（**节省 67.6%**）。
  - **Suite 3 (`repair_40`, n=40，30 条发生变更)**：`local_rewrite` p50 **3,639.1 ms**（mean 4,099.2 ms），`dual_verify` p50 **1,049.5 ms**（mean 1,045.2 ms），`full_regen` p50 **7,666.7 ms**（mean 7,536.7 ms）；**双校验通过率 66.67%**，**回退率 33.33%**（存在局部修复显著省时与回退反增耗时的真实分化样本）。
  - **Suite 4 (`plan_adapt_30`, n=30)**：`adapt_plan` p50 **3,308.4 ms**（mean 3,155.6 ms）vs `full_plan` p50 **3,275.2 ms**，**返工率 10.0%**；消除 `costs/fallback_costs.csv` 中 `plan_adapt_rework_fallback` 最后一条 `pending` 记录（全表 `measured=1`）。
  - **Suite 5 (`concurrency`, 48 reqs × 3 档)**：`c=1` p50 **2,164.6 ms**（p95 4,007.0 ms）、`c=8` p50 **4,081.9 ms**（p95 7,748.5 ms）、`c=16` p50 **5,396.1 ms**（p95 9,165.2 ms）；落盘 `costs/model_concurrency_costs.csv`。
- `costs/model_comparison.json` + `costs/deployment_profiles.json`：`P3_fast_modern_rag_prod_act` 三段全部 `measured`（`e2e = 12,426.2 ms`，**模型 59.92% / RAG 14.99% / ACT 25.09%**，`rag+act` 合计 **40.08%**）。
- `tools/stage_motivation.py` + `verify/verify.py`：动机实验同源输入扩至 17 个文件；断言由 59 项扩至 **60 项**（新增多模型全套件产物、`P3` 全段实测与零 `pending` 回退表校验）。

## 2026-11-28 · v0.6.0

**变更**：零破坏冻结 `v0.3.0` 主干数据与 300 条慢模型主标定，构建真实生产级 `act` 执行环境（133.7 万行压力分析库 + HTTP/JSON 只读工具网关 + 连接池并发排队压测）及硬件无关 `act` 价值硬证据，使 `P3` 画像达成 **RAG 与 ACT 双真机 `measured`**。

- `db/build_prod_scale.py` + `db/scale/meta.json`：确定性将 34 张事实表 + 6 张日志表扩容 100× 至 4,444,640 行（1.22 GB，含 `(*_key, date_key)` 组合索引，不进 Git 与顶层 MANIFEST，可一键重建），200 条 `gold_sql` 保持原样可执行。
- `costs/act_tool_server.py` + `costs/measure_act_prod.py` + `costs/act_prod_costs.csv` + `embeddings/calibration/act_prod_300.jsonl`：真实只读 HTTP/JSON 工具网关（RBAC 鉴权 + 有界连接池 `pool_size=4` + `request_queue_size=128` + 4 步工具链含 BI 分区/口径核验探查 + JSON 序列化），在 `c=1/8/16` 三档并发下全量实测 300 条请求（`c=1` mean 1.02 s、`c=8` mean 3.12 s / p95 5.54 s、`c=16` mean 5.10 s / p95 30.77 s，零 `sleep`，全部 `measured=1`）。
- `costs/analyze_act_value.py` + `costs/act_value_diagnostics.json`：实测快照数值漂移率（`v0→v1` 15.0%，全程 21.0%）、DB 查询削减上界（93.09%）、精确 `resp` 未命中时 `act` 残余命中率（85.84%）及下游支撑度 $d_i$ 分层。
- `costs/deployment_profiles.json`：`P2` 与 `P3` 的 `act_stage` 升级为 `c=8` 百万行网关真机 `measured`。
- `verify/verify.py`：断言由 58 项扩至 **59 项**（新增生产级 `act` 网关压测、100 万行门槛、高并发排队与价值诊断校验）。

## 2026-11-28 · v0.5.0

**变更**：零破坏冻结 `v0.3.0` 主干数据与 300 条慢模型主标定，按 2025–2026 顶会范式升级现代六阶段块级 RAG 流水线、4 步只读 `act` 工具链本地实测、50 条快模型标定通道与 P1–P4 多部署画像契约。

- `embeddings/chunk_embeddings.npz` + `tools/build_chunk_embeddings.py`：对 13,770 个版本块构建 Contextual Chunk Embeddings（`bge-small-zh-v1.5` ONNX，L2 归一化，确定性 ZIP）。
- `costs/rag_pipeline.py` + `costs/measure_rag_rerank.py` + `costs/rag_rerank_costs.csv` + `costs/rag_ir_eval.csv`：实现六阶段现代 RAG（RBAC `<=` 与 `sys_ver` 前置过滤 → Contextual BM25 + 实时 ONNX Dense → RRF $k=60$ → `bge-reranker-v2-m3` INT8 ONNX 交叉重排 + Per-Doc Cap=2 + `seed43` 校准动态截断 → Sides Repacking），300 条全实测并输出 4 组标准 IR 消融指标。
- `costs/measure_act_toolchain.py` + `costs/act_toolchain_costs.csv`：真实测量企业取数 4 步只读工具链（`schema_inspect` / `sql_validate` / `sql_execute` / `result_check`，全部 `measured=1`）；明确 `act_plan_pool.json` 的 `downstream_tools` 为下游支撑度特征 $d_i$。
- `events/build_fast_sample.py` + `events/fast_calibration_sample_50.jsonl` + `tools/run_fast_model_calibration.py`：50 条分层快模型样本与标定通道（`--dry-run` 验通，未真跑前严守 `pending`）。
- `costs/deployment_profiles.json` + `costs/build_deployment_profiles.py`：P1–P4 四档部署画像，每个分量独立标注 `measured` / `assumed`。
- `verify/verify.py`：断言由 54 项扩至 **58 项**（含 `v0.3.0` 主干冻结哈希守卫与 `v0.5.0` 全量产物校验）。

## 2026-11-28 · v0.4.0

**变更**：零破坏冻结 `v0.3.0` 主干数据（300 条 27B 主标定与 600 条句向量 100% 复用），通过契约升级与独立 sidecar 一次补齐动机实验（图 1-1 a/b/c）及 C1–C4 正式实验前置接口。

- `config/params.json`：`dataset_version=0.4.0`；`cache_capacity_tiers` 对齐论文 §1.4.4 / v5 改为 `[0.1, 0.25, 0.5]`；新增 `pool_working_set_ref`、`stream_splits`（`seed42` 主基准、`seed43` 验证流、`seed44–46` 独立测试流，动机 M2 跑 `seed42–46`）与 `repair_calibration` 块。
- `contracts/ONLINE_EVAL_SPLIT.json` + `common/io.py::strip_eval_fields()`：显式隔离在线可见字段与评测真值字段（`cluster_id`、`gold_doc_ids`、`gold_fact_spans`、`effective_at` 等在线禁用）。
- `contracts/PATH_AND_TIMING_SPEC.md`：固化路径触发条件/成本来源表（缺数返回 `UNRESOLVABLE`，禁补 0）与顺序事件回放时序表。
- `costs/measure_fallback.py` + `costs/fallback_costs.csv`：本地 `perf_counter` 实测四类本地回退探测开销（`measured=1`），`plan_adapt_rework_fallback` 保持 `mock=pending`。
- `events/build_update_impact.py` + `events/update_impact_summary.jsonl`：40 条更新事件的逐事件文档级/主张级影响面与局部/大改分层汇总（支撑图 1-1(c) 与 C3）。
- `events/build_repair_sample.py` + `events/repair_calibration_sample.jsonl` + `tools/run_repair_calibration.py`：确定性抽取 40 对先导样本（20 局部 / 10 大改 / 10 仅文档变，100% 绑定已有 300 条主标定旧回答）并提供 `--dry-run`/`--resume`/`--write-back` 标定通道，待接通模型后替换 `path_costs.csv` 中 `partial_repair/rewrite` 的 `plan` P50 代理值。
- `events/build_tool_failures.py` + `events/tool_failures.jsonl`：确定性工具失败重试 sidecar（显式标注 `assumed_synthetic`），供 M3/C4 远程工具画像回放。
- `tools/score_human_review.py`：60 条人工复核一致率与 Cohen's κ 自动计算脚本。
- `verify/verify.py`：断言由 48 项扩至 **54 项**（含 `v0.3.0` 主干冻结哈希守卫）。

**保留不变**：`db/`、`knowledge/docs.jsonl`、`tasks/tasks.jsonl`、`events/request_stream.jsonl`、`events/update_events.jsonl`、`events/real_calibration_300.csv`、`embeddings/query_embeddings.npz` 逐字节不变。

## 2026-11-26 · v0.3.0

**变更**：模型阶段成本实测回填，数据集由"模板 + pending"升级为"300 条真机标定"。

- `config/params.json`：`dataset_version=0.3.0`；`calibration` 块记录标定配置
  （max_tokens 32768 / 上下文 65536 / reasoning_effort=xhigh / temperature 0）、
  服务端型号 `qwen3.8-27b`、300 条请求 + 30 对分支、触顶 0 / 空输出 0、服务重启分界 259。
- `costs/path_costs.csv`：`partial_repair/rewrite`（plan p50=49,705.9 ms）与
  `full_regen/generate`（resp p50=98,627.4 ms）两行由 `mock=pending` 改为 `measured=backfill`，n=300。
  `api-large-placeholder` 两行仍为 `mock=pending`（未部署大模型）。
- `labels/branch_pairs.jsonl`：30 对回填 `t_model_full_ms` / `t_model_cache_ms`；
  full p50=160,337.7 ms，cache p50=86,715.7 ms。
- 模型列改名：`local-small-7b` → `local-qwen3-8-27b`（实际部署 27B 单卡，旧名误标参数量）。
  `tools/run_model_calibration.py` 的 `MODEL_ALIASES`、`default_alias` 与
  `tools/run_calibration_from_env.py` 的 `ALIASES` 同步更新。

**口径**：串行、单请求、`temperature=0`、启用思考（服务端默认，`reasoning_effort=xhigh`），
**无截断**（0/300 触顶），因此时延含完整生成。测量跨一次服务重启（第 260 条起），重启后已预热，
分位数按全 300 条与前 259 条两套给出，差异见 `DATASET_CARD.md`。

**未做**：模型段并发口径（1/8/32）仍未测；`api-large-placeholder` 未回填；act 级缓存收益未单独测。

## 2026-11-25 · v0.2.0

依据 `dataset/audit_v010_report.json` 的体检结论，做五组契约变更。

**1. 更新事件改为双时间戳（时钟语义消歧）**
- `schema/update_events.schema.json` 新增必填 `effective_at`（文档新版本生效时刻）与
  `notification_delay_s`（= timestamp − effective_at，秒）；`timestamp` 明确为“系统接收/通知时刻”。
- 原因：实测通知延迟 0.03–3.08 h（中位 1.64），若把两者混为一谈，1.4.1 的“过期复用必须为 0”
  无法区分“已知过期”与“通知窗口内静默过期”。方案 A（把 updated_at 对齐到事件时刻）会抹掉
  论文 1.3.2/1.4 明确要记录的“通知延迟”，故采用方案 B。

**2. 新增语义簇 `cluster_id`**
- `schema/tasks.schema.json` 与 `schema/request_stream.schema.json` 新增必填 `cluster_id`（`^cls_[a-z0-9_]+$`）。
- `config/params.json` 新增 `clusters: {count: 40, min_size: 3, max_size: 6}`。
- 原因：支撑 1.2.2 的簇内反馈借用；同时为同簇难负例（N1/N4/N6）提供构造基础——体检显示
  这三类负例与正例的相似度仅 0.28–0.38，过于容易区分。

**3. 主张数分布去退化**
- `config/params.json` 新增 `tasks.claims_per_task`（1–5 条，均值约 3.0）。
- 原因：体检显示每题恒为 2 条主张，导致 ρ 恒为 0.5，“局部修复 : 全量重生成”比例恒为 0:100，
  C3 实验无法分层。

**4. act/plan 异质性目标**
- 新增 `act_plan.min_nonempty_ratio: 0.65`、`min_distinct_downstream_buckets: 4`、
  `plan_completion_by_steps`（按步骤数分层的完成率区间）。
- 原因：实测 `downstream_tools` 非空仅 40%、plan 完成率与复杂度不单调（5 步 0.854 > 6 步 0.816）。
- 裁定：原拟的精确分布目标（30/30/25/15）改为**约束**（非空比例 + 档位数），因为 `downstream_tools`
  由血缘图推导后 3+ 档天然偏多；实际分布记录在 `DATASET_CARD.md`，不反过来用数据去凑参数。

**5. 句向量与标定通道**
- 新增 `embedding` 块（模型、维度、归一化方式、路径、`status: pending`）。
- 句向量落盘路径定为 `dataset/embeddings/query_embeddings.npz`（独立目录，由 agent-embed 独占写），
  不放 `events/`，避免与事件层写者冲突。
- 约定：未生成前 `query_emb` 保持 null，**禁止**用 TF-IDF 冒充语义向量写入 `query_embeddings.npz`。

**保留不变**：块 ID 跨版本稳定；6 条 `codebook_revision` 负对照保留；`verify.py` 断言只增不减。

## 2026-11-24 · v0.1.2

**变更**：请求流时间跨度由 12 小时改为 18 小时（`params.streams.time_span_hours = 18`）。

- 涉及：`config/params.json`、`contracts/CONTRACT.md` 时间轴表。
- 原因：快照 v2 在 12:00 生效，若流止于 12:00，则 `snapshot.index = v2` 的请求数为 0，
  实验 E 的结构变更与口径变更样本无法落位。扩到 18:00 后 v0/v1/v2 各覆盖 6 小时。
- 影响：TTL 档位按 18h 等比例换算后仍满足 `Short < 平均更新间隔 < Long`。
- 已通知：agent-events、agent-cost。

## 2026-11-24 · v0.1.1

**变更**：工具文档 ID 由两位改为三位，`tool_01` → `tool_001`，上限 100 篇。

- 涉及：`common/ids.py`（`tool_id` 与三条正则）、`schema/docs_versioned.schema.json`
  （`doc_id` 与 `chunk_id` 的 pattern）、`contracts/CONTRACT.md` 的 ID 示例。
- 原因：`config/params.json` 要求 `tools=100`，而两位 ID 只能表达 99，`ids.block_id("tool_100", 1)`
  直接抛 `ValueError`。属契约自相矛盾，按 schema > params 的顺序本应改需求，但工具卡总量参与
  `docs_total=2000` 的配平（1200+200+150+100+60+290），削到 99 会破坏配平，故改 ID 宽度。
- 影响：`wp_/metric_/note_` 已是三位，改后与之一致且可排序；`plan_` 保持两位（仅 60 篇）。
- 已通知：agent-knowledge（P2 阻塞方）。其他 agent 未使用 tool ID。
