# 第一章数据集 v1.0 扩充与 Lyapunov 合理纳入方案 — Codex Cowork Verdict

| Field | Value |
|---|---|
| **Date** | `2026-12-07` |
| **Mode & Tier** | `co-design` + `critique-debate` · `Standard` (2 parallel Codex tracks + Coordinator) |
| **Domain Profile** | Academic & Research / Data System & Experimental Architecture |
| **Target Scope** | `dataset/` (`v0.9.0` → `v1_long` append-only expansion), `sim/` (`C1–C4` & `Lyapunov + MCKP`), `dataset/costs/repair_v2/`, `sim/results/*.json` |
| **Models & Reasoning** | Antigravity Coordinator × Codex `deepseek-v4.1-flash` (`reasoning_effort=max`, `read-only` sandbox) |
| **Rounds & Status** | `2` rounds · `PARTIAL (User Decision Required on D3 scale & D2 queue resource model)` |

---

## 1. Executive Verdict

**核心裁决**：**绝不能直接改造 `v0.3.0/v0.9.0` 冻结核心，也绝不能以“让方案效果显著”为目的去定向篡改数据；正确路径是「先修 7 处原型/指标/零泄漏缺陷（Phase A）→ 再构建契约严密、含强制负对照的外挂 `dataset/v1_long/` 长周期多模式数据集（Phase B）→ 最后在预注册 SLO 主终点下盲测 C1–C4 与 Lyapunov+MCKP（Phase C）」。**

本次双轨对抗辩论实现了两项决定性认知翻转：
1. **揪出了导致 Lyapunov 在旧指标下“数学上不可能赢 `lazy`”的根因**：原 `sim/c4_queue_and_runner.py` 在 C3 中关闭了排队（`use_queue_c4=False`）且主终点 `goodput = good / (fg + bg)` 未引入前台时延 `SLO` 阈值；在该口径下无论把更新流扩充到多少轮，主动维护都只增加分母。Lyapunov 合法且具物理收益的**充要前提**是：统一主终点为 **SLO-compliant goodput**（`accurate ∧ safe ∧ fg_e2e ≤ D_SLO` / 观测窗时长），后台维护运行于**低优先级可抢占/空闲间隙或预留后台配额**，且更新波峰与后续热点请求突发在时间上存在可抢修窗口。
2. **明确剥离了“数据饥饿”与“原型缺陷”**：`plan_hits = 0`、`Q_rep` 缺指数衰减致 `Azure 60×` 输给 `LRU`、在线路径残余读取 `gold_doc_ids` / `same_task` 反馈泄漏、以及 `act` 队列未用真实逐请求经验分布抽样，均属代码/指标缺陷，必须先于数据扩充修复；而“每题仅 3 个固定改写、40 次更新过于稀疏、跨查询中间层共享偏少”才是真正的数据集结构短板。

---

## 2. P0 / P1 Dispute Resolution Table

| ID | Sev | Issue | Initial Tension | Decisive Evidence / Reversal | Final Call & Status |
|---|---|---|---|---|---|
| `D1` | `P0` | 先修原型/指标/泄漏 vs. 直接扩数据 | Coordinator 初始只列了 4 项修复；Track A/B 深入审码发现更深层 P0 缺陷 | `sim/c4_queue_and_runner.py:356` 预读 `gold_doc_ids`、`:527,575` `is_good` 未对 miss 判真值正确率、`:576-583` `record_feedback` 用了 `eval_only`、`plan_hits=0`、`set_scheduler.py:278-352` `Q_rep` 无 aging 致 Azure 60× 输 LRU (`0.2897` vs `0.3063`) | **ADOPT（扩展至 7 项 P0 修复，必须先于数据扩充完成）** (`CONSENSUS`) |
| `D2` | `P0` | Lyapunov 跨轮次调度的物理成立条件与三模型动作空间 | Coordinator 原假设“解耦 `local_repair` 后，共享队列下 `full_regen` 也能靠 Lyapunov 赢 `lazy`”；Track B 给出最小反例击穿 | 反例：单次后续访问 + 共享 FIFO 忙碌期下，主动 `full_regen` 与 `lazy` 均耗 $T_{\mathrm{full}}$ 且挤占前台。仅当 **(1) 后台采用独立预留/低优先级可抢占/空闲间隙算力** 且 **(2) 后台在后续多请求突发前完成并维持有效** 时，Lyapunov 跨轮次平抑虚拟队列 $Z_{t+1}=[Z_t+b_t-\bar{B}]^+$ 才有严格正向 SLO 收益；`local_repair` 仍按配对 95% CI 下界 $>0$ 门控（`gpt-oss`/`Qwen` 自动禁用，仅做 `full_regen` 预算平滑） | **FALSIFIED 无条件命题 → SYNTHESIZED 严格双条件物理建模 + 零泄漏在线 hazard 估值 $U_i^{\mathrm{SLO}}$** (`CONSENSUS` on physics; queue mode is user choice) |
| `D3` | `P0` | `v1_long` 外挂扩充规模、真值闭环与改写防漂移 | Track A 主张 28 天 / 50k 请求 / 1,200–1,600 更新 / 28 快照；Coordinator 主张单 7 天 / 15k / 180–240 更新 / 8 快照；Track B 指出单 7 天只有 7 个日块且 168 轮对 Lyapunov 渐近收敛偏短 | 200 题 × 12 改写有效自由度是 200 任务簇 / 2,400 问法而非 15k 独立样本；单 7 天仅 7 个日块太粗；8 快照对 200 轮更新若不补版本化闭包会导致真值错位。**折中方案**：保留 6 个 `v0.3.0` 冻结核心零改动，采用 **4 独立 7 天种子（1 验证 + 3 测试，合计 28 天 / 672 轮 / 60k 请求）或单 21–28 天长流**；改写由 canonical 题面 + typed frame 生成并强制槽位与 SQL hash 校验，按任务簇与改写风格双重留出；强制预注册 5 类正/负对照波形 | **IRREDUCIBLE_TRADEOFF（规模档位由用户拍板；真值闭包、槽位校验、强制负对照与 cluster bootstrap 为硬性不变量）** (`IRREDUCIBLE_TRADEOFF`) |
| `D4` | `P1` | C4 队列样本外误差（Gemma `c=4` 15.07%、ACT `c=16` 17.53%）闭合 | Coordinator 原计划去 `gpu02` 补测 `c=12`；Track B 指出代码未做真实经验抽样且已有 4 档可做更稳的留一并发校验 | `c4_queue_and_runner.py:203-210` 重复单一难度均值而非逐请求实测阶段向量，且可能重复叠加 1.5× 竞争因子。改为**逐请求经验重尾抽样 + 现有 `{1, 4, 8, 16}` 留一并发度交叉验证（LOCO）+ 档内时间块留出**，无需额外上 `gpu02` | **ADOPT（纯本地修复重校准 + LOCO 验收 ≤15%）** (`CONSENSUS`) |

---

## 3. Actionable Next Steps（分三阶段落地蓝图）

### Phase A [P0 · 纯本地，1–2 天]：先修齐 7 项原型、指标与零泄漏缺陷
1. **彻底闭合零泄漏边界**：改造 `sim/c4_queue_and_runner.py`，在线缓存血缘仅来自在线检索器观测返回的 `(chunk_id, score)`（严禁从 `r_raw["gold_doc_ids"]` 预建 `req_chunks_list`）；在线 C1 风险反馈仅用合法观测/代理信号（严禁把 `eval_only` 的 `same_task/truth_ver` 喂回 `record_feedback`）；编写**翻转/删除全部 `eval_only` 字段后在线动作与队列轨迹逐字节不变**的拒绝单元测试。
2. **修复 `plan` 键对齐与 `Q_rep` 指数衰减**：统一 `plan` 规范键并补正例命中断言（根治 `plan_hits = 0`）；在 `sim/set_scheduler.py` 为 `Q_rep` 加入指数时间衰减（EWMA aging）与残差价值修正。
3. **统一 SLO 主终点与真值准确率口径**：逐请求独立记录 `accurate`（基于任务实测/SQL 正确率模型）、`safe`（离线双视角谓词）与 `fg_e2e <= D_SLO`；在独立 pilot 流预注册并哈希冻结 `D_SLO`；主终点改为观测窗内 **SLO-compliant goodput**，3% 质量约束改为配对 cluster bootstrap 单侧置信上界 `UCB(Δ_acc) ≤ 0.03`。
4. **C3 接入共享/预留后台算力队列 + 实现 Lyapunov + MCKP**：将 C3 后台维护任务真实接入 C4 队列（支持 `reserved_bg` 与 `preemptible_low_prio` 两种模式），实现跨轮次虚拟队列 $Z_{t+1} = \max(Z_t + b_t - \bar{B}, 0)$ 与零泄漏在线 rolling-origin hazard 估值 $U_i^{\mathrm{SLO}}$。
5. **修复 C4 队列校准（零 GPU）**：在 `sim/c4_queue_and_runner.py` 改为逐请求经验阶段耗时重采样（分离纯服务与池等待），跑通 `{1, 4, 8, 16}` 留一并发度（LOCO）与档内时间块留出验证，确保三模型与 ACT 误差全部 $\le 15\%$ 且策略排序一致。

### Phase B [P0 · 纯本地为主，2–3 天]：构建 `dataset/v1_long/` 外挂扩充数据集（零修改 6 个冻结核心）
严格满足 Track B 提出的 **5 条硬性验收不变量**，建立独立目录 `dataset/v1_long/`（带独立 `MANIFEST.json`、版本契约并统一 `ONLINE_EVAL_SPLIT.json` 版本号）：
1. **C1 改写多样性与难负例扩容**：基于 200 道原始题的 canonical 题面与 typed semantic frame，生成 **12 种冻结风格的安全等价改写**（2,400 唯一问法），强制通过“实体/日期/指标/状态码槽位守恒校验 + 各快照 `gold_sql` 规范化 hash 一致性校验”（不确定项留人工复核）；全部使用本地 `bge-small-zh-v1.5` ONNX 真实编码；测试时严格执行**任务簇 + 改写风格双重留出**，并保留同簇不同实体/时间窗/权限难负例。
2. **C2 跨查询中间层共享扩容**：在保持单轮只读 Plan-and-Execute 拓扑前提下，显式构造跨请求共享的证据子 Bundle（跨查询 chunk 重叠率 20%–40%，每 intent 2–5 个可复用口径/政策子块集）与共享只读 `act` 视图 / `plan` 结构模板，确保 `rag`/`act`/`plan` 具备独立于顶层 `resp` 的真实共享需求。
3. **C3 长周期多模式更新流与真值闭包扩容**：
   - 采用连续文档版本链（`v1..v12`，`old_ver + 1 = new_ver`，覆盖 modify/add/delete 及块对称差校验）+ 8 份确定性增量 SQLite 快照（`s0..s7`，每份真实执行 `gold_sql` 落盘客观 `value` 与 `value_hash`），每次更新确定性重算 `doc → chunk → claim → task` 闭包与真值哈希；
   - 保留真实双时间戳通知延迟 `timestamp >= effective_at`；
   - **强制预注册 5 类正/负对照工作模式（缺一不可）**：
     - 负对照 1：**15% 无关码表 placebo 更新**（检验误触发率为 0）；
     - 负对照 2：**平稳均匀更新流**（检验 Lyapunov 退化平滑、不劣于单轮 MCKP/令牌桶）；
     - 负对照 3：**冷对象 / 反热点更新流**（检验不盲目浪费后台维护算力）；
     - 压力模式 4：**日/周周期 ETL 脉冲 + 随后白天业务波峰**（检验空闲/低载抢修避免波峰 SLO 违约）；
     - 压力模式 5：**热点簇突发风暴 + 高 $\rho$ 大改混合流**（检验 Lyapunov 跨轮次借支削峰 + 门控阻断负收益局部修复）。

### Phase C [P0 · 预注册一次性盲测]：全基线同台评测与统计裁决
- 先冻结生成器代码、随机种子、任务/文档切分、`D_SLO` 阈值、基线矩阵与停止规则；
- 在未见测试种子上一次性跑完 `lazy_ondemand`、`token_bucket`、`single_round_MCKP`、`Lyapunov + MCKP` 及 C1/C2/C4 全部强基线（含 `gpt-oss-20b`/`Qwen3-27B` 局部修复负收益区的诚实呈现）；
- 统计统一采用**按任务簇 / 更新事件簇 / 时间块的 Cluster Bootstrap 95% CI + Holm 校正**；仅当 SLO 主终点相对最强简单基线 95% CI 下界 $>0$ 时才主张显著优势，否则如实划定适用边界。

---

## 4. Unresolved Trade-offs Requiring User Decision

1. **决策 A（`v1_long` 时域与规模档位）**：
   - **方案 1（推荐：4 × 7 天独立种子）**：生成 4 条独立 7 天轨迹（1 条验证锁参 + 3 条未见测试，每条 168 小时 / 15,000 请求 / 180–240 次更新，合计 **672 轮、60,000 请求、720–960 次更新实例**）。优点：天然具备 3 条独立测试轨迹、单条回放快、工程 2 天内可 100% 重算验证。
   - **方案 2（单条 28 天超长流）**：单条 28 天 672 轮连续流（50,000 请求 / 1,200 次更新）。优点：单条曲线更能直观画出 28 天长期虚拟队列平稳性；缺点：若需多未见种子复验则总计算与存储体积扩大 3–4 倍。
2. **决策 B（C3 后台维护与前台的算力隔离模式）**：
   - **方案 1（推荐：双模式并报，主口径用“低优先级可抢占空闲算力 + 长期平均预算 $\bar{B}$”）**：后台只在队列空闲/低载时抢修，一旦前台突发即让路/限流，由 Lyapunov 管长期平均后台配额；同时在附录/对照中汇报“固定独立预留配额 `C_bg`”和“无保护共享 FIFO（负对照）”。
   - **方案 2（仅用固定独立预留后台槽位 `C_bg`）**：建模更简单，但需额外解释为何不把 `C_bg` 直接拨给前台。
3. **决策 C（12 种安全等价改写的生成方式）**：
   - **方案 1（推荐：确定性槽位模板 + 句法多样性生成器，零 LLM 成本，100% 保证实体/时间窗/指标零漂移，再用真实 `bge-small-zh-v1.5` ONNX 编码验证余弦相似度分布贴近自然改写）**；
   - **方案 2（`gpu02` 上用 `Gemma-4` 生成自然中文改写候选 + 严格正则槽位与 SQL hash 过滤，耗时约 10–15 分钟，语言自然度最高，但需剔除漂移候选）**。

---

## 5. P2 Local Polish Appendix (Quarantined)

- `dataset/contracts/ONLINE_EVAL_SPLIT.json`: 版本号仍为 `0.4.0`，与 `params.json` (`0.9.0`) 不一致，须在 `verify.py` 增加版本一致性断言。
- `dataset/v1_long/`: 新增 `v1_long` 验证器须独立于 `verify.py --all` 的 6 核心 SHA 校验，作为增量 `--stage V1` 挂接。
- 论文口径：单轮 MCKP 严禁混称 Lyapunov；仅在引入跨轮次虚拟队列状态 $Z_t$、共享/预留资源队列与 SLO 约束后才使用 Lyapunov 命名。

---

## 6. Round-by-Round Audit Trail

- **Round 1 (Blind Divergence, Track A + Track B parallel, `reasoning_effort=max`)**：
  - Track A 诊断出 `plan_hits=0`、C1 仅 3 固定改写致机会饥饿、C2 缺跨查询共享与 `Azure 60×` 输 LRU、C3 缺 SLO 指标致主动维护无收益，提出 28 天 / 50k / 1,200–1,600 更新的外挂 `v1-long` 蓝图与 `SLO goodput` 重构。
  - Track B 红队审计直接点破 `sim/c4_queue_and_runner.py` 残余读取 `gold_doc_ids` 与 `eval_only` 反馈的零泄漏缺口、指出旧 `good/(fg+bg)` 下扩更新只会让 Lyapunov 输给 `lazy`、给出反 HARKing 负对照矩阵与 5 条硬性验收不变量。
- **Round 2 (Delta Debate on D1–D4, `reasoning_effort=max`)**：
  - `D1` 达成 `CONSENSUS` 并补齐 3 项深层代码漏洞（`is_good` 口径、零泄漏翻转不变性测试、`D_SLO` 预注册哈希冻结）；
  - `D2` 击穿无条件共享 FIFO 假设，收敛到 Lyapunov 成立的双物理前提与零泄漏在线 rolling-origin hazard 估值 $U_i^{\mathrm{SLO}}$；
  - `D3` 锁定为 `IRREDUCIBLE_TRADEOFF`（4×7 天 vs. 28 天规模权衡，以及 12 改写防漂移校验与 cluster bootstrap 口径）；
  - `D4` 达成 `CONSENSUS`（用真实逐请求经验抽样 + 现有 4 档 LOCO 替代 `gpu02` 补测 `c=12`）。
