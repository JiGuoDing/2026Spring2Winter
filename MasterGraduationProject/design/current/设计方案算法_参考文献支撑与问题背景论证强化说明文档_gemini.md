# 参考文献支撑与问题背景论证强化说明文档（适配 v6.3 路线 B）

> **文档目的**：本文档集中回答两个核心问题：
> 1. **彻底打消方法选型疑虑**：结合 2023–2026 年顶会/前沿文献与经典系统工作，逐条论证 v6.3 中“AND-OR 路径 MILP + 周期 LP 对偶空间价格 + 局部修复与双检 + Lyapunov 虚拟队列”的合理性、前置动机与差异化切入点；
> 2. **提供可直接复用的 §1.1 学术表述素材**：从核验过的文献中提炼克制、严谨的中文学术段落，按你第一章 §1.1 的四个核心难点分组，方便按需点睛强化背景论证（**同时遵守保护红线：不打乱原 `[1]–[35]` 编号，新增文献顺延追加在末尾**）。

---

## 一、直面四个核心疑虑：为什么这套研究故事完全说得通？

### 疑虑 1：文档更新了，为什么要做“局部修复 + 双检”，而不是直接扔掉或全量重生成？

* **现有文献的直接佐证（两大互补谱系）**：
  1. **缓存失效后的“预算约束局部修复”已是 2025–2026 年系统前沿焦点**：
     - [Budgeted Repair of Stale KV Caches After Document Edits (2026)](https://arxiv.org/html/2609.17983v1) 明确指出，现有 RAG 缓存（如 [RAGCache (2024)](https://arxiv.org/html/2404.12457v2)）普遍默认源文档静止不变；一旦事实记录被修正、政策被修订或工作记忆更新，原有缓存就会返回过期错误答案，因此必须在预算约束下研究“局部修复 vs. 全量重算”。
     - [RelaxKV (2026)](https://arxiv.org/html/2609.33503v1) 正式将缓存操作划分为三种标准状态：**直接复用（Full Reuse）、全量重算（Full Recompute）与选择性修复（Selective Repair）**；[Cache-Craft (2025)](https://arxiv.org/html/2502.15734v1) 与 [CacheBlend (2024/2025)](https://arxiv.org/abs/2405.16444) 同样证实选择性局部重算能在保证准确度的同时大幅压降冗余计算。
  2. **应用层自然语言回答的“后编辑局部改写 + 证据双检”有顶会实证支撑**：
     - [RARR (Gao et al., ACL 2023)](https://aclanthology.org/2023.acl-long.910.pdf)（开源代码：`github.com/anthonywchen/RARR`）在开放域问答中实证：面对新证据冲突，通过“检索证据 + 局部后编辑（Post-hoc Editing）”平均只需改动 **10%–20%** 的原文即可显著提升事实归因准确度并保留绝大多数未受影响文本，同时设置“编辑幅度过大即拒收”的安全护栏。
     - [Enhancing Post-Hoc Attributions in Long Document Comprehension (EMNLP 2024)](https://aclanthology.org/2024.emnlp-main.985.pdf) 证明，结合**原问题上下文**进行回答分解与归因核验显著优于脱离原问题的纯文本比对；[EVAR (EMNLP 2026)](https://aclanthology.org/2026.emnlp-main.577.pdf) 进一步将预算感知的证据校验引入回答状态更新；[Attribution Techniques Survey (2026)](https://arxiv.org/pdf/2601.19927) 系统总结了 RAG 中基于证据核验的响应修正（Response Correction）闭环。
* **你的研究切入点与诚实边界**：
  - 上述缓存修复论文集中在**模型推理层（KV Cache）**，而 NLP 后编辑论文（如 RARR）未考虑**流式缓存生命周期、并发版本演化与后台预算分配**；你的工作把“选择性局部修复 + 原请求必答双检（`DualVerify`）+ 版本条件提交”落到**应用层 `rag → resp` 回答缓存**，逻辑上自然衔接两条前沿线。
  - **成本与收益口径绝不虚夸**：前置 `rag` 三态重检是三种动作共同的沉没开销，不重复计入修复增量成本；修复增量成本 $C_{i,a}$ 是后台额外消耗的模型调用费用/算力；相对“按需生成并入池”基线，主动修复核心赚取的是**首次相容请求的前台等待时间节省**（只有当局部改写 + 双检 + 回退期望比按需全链路更轻时，才附带净省部分调用费用）。

---

### 疑虑 2：为什么不能全部留待按需重算，而要引入“后台主动刷新 + Lyapunov 虚拟队列”？

* **经典系统与开源实践的动机**：
  - 在分布式缓存与数据库领域，热点键失效后若完全依赖前台按需重算，会让用户直接承受高尾延迟甚至引发缓存击穿（Cache Stampede）。因此工业界发展出 **Stale-While-Revalidate（RFC 5861）** 与 **XFetch 概率提前刷新**（VLDB 2015，开源实现如 [xfetch-rs](https://github.com/kanru/xfetch-rs)），把昂贵的重建工作从用户前台挪到后台。
  - **智能体场景的新矛盾**：传统网页缓存允许“先返回略过期的旧页面、后台慢慢刷”，但在事实问答里返回过期旧答案是**不可接受的事实错误**；同时大模型修复成本高昂，无法对所有失效回答一律主动重算。因此必须**“先原子暂停防错答 → 再在有限长期预算内只挑高价值热条目主动修 → 冷门退回按需”**。
* **为什么用 Lyapunov 虚拟队列管这份预算（2025–2026 直接应用）**：
  - [LYRA (2026)](https://arxiv.org/html/2608.07392v1) 与 [Value-based Proactive Caching (2025)](https://arxiv.org/html/2408.05996v2) 直接采用 **Lyapunov 虚拟队列**（奠基理论：[Neely](https://arxiv.org/html/1008.3519v2)）将跨时段的长期资源预算约束转化为逐轮轻量决策；[GELATO (2026)](https://arxiv.org/html/2605.10124v1) 将 Lyapunov 调度直接应用于 LLM 推理系统；[Update for Decisions, Not Freshness (2026)](https://arxiv.org/html/2609.01082v1) 则从第一性原理论证：**缓存更新不应以盲目新鲜度（固定 TTL/AoI）为目标，而应由下游任务实际效用驱动**。
  - 在你的数据集里，40 次更新波及面极不均衡（如 `u0019` 影响 58 条主张、`u0023` 影响 20 条、部分更新影响 0 条），静态单次背包（MCKP）缺乏跨更新弹性；Lyapunov 虚拟队列 $Q(t)$ 只需 15 行代码就能实现跨更新削峰填谷，并诚实配合单轮硬上限 $B_{\max}$ 与小规模离线精确背包对照。

---

### 疑虑 3：为什么路径建模与空间调度要用“AND-OR 路径 MILP + 周期 LP 对偶空间价格”？

* **智能体多阶段缓存与多步调用代价（2026 最新共识）**：
  - [Caching Reasoning, Not Just Responses, in Agentic Systems (2026)](https://arxiv.org/html/2601.16286v1) 明确论证：智能体系统不能只缓存最终回答，必须缓存中间推理与执行步骤；[Evaluating Temporal Semantic Caching in Agentic Plan-Execute Pipelines (2026)](https://arxiv.org/html/2605.20630v1) 研究了 Plan-Execute 流水线的时序语义缓存；[VexDB (VLDB 2026 Workshop)](https://vldb.org/2026/Workshops/VLDB-Workshops-2026/DATAI-ADS/ADS26_15.pdf) 指出语义执行计划的核心成本来自**多步模型调用次数与输入/输出规模的乘积**——直接印证了你的“多步调用差值 + 广义路径代价口径”。
* **为什么必须用 AND-OR MILP 而非传统次模优化或单对象最小费用流？**
  - 数据库经典 [Mistry et al. (ACM SIGMOD 2001)](https://www.cse.iitb.ac.in/~sudarsha/Pubs-dir/viewmaint-sigmod01.pdf) 确立了用 **AND-OR DAG** 刻画“多候选执行路径互斥（OR）+ 多中间结果协同依赖（AND）”的范式；
  - 传统无线/网络缓存（[FemtoCaching](https://arxiv.org/html/1109.4179v4)、[Ioannidis & Yeh, SIGMETRICS'16](https://arxiv.org/abs/1604.03175)）依赖目标函数次模性，而多证据块互补依赖会破坏次模性（[Bai & Bilmes, ICML'18](http://proceedings.mlr.press/v80/bai18a/bai18a.pdf) 证明一般次模+超模组合无常数近似比）；单类变长缓存的离线最优流界（[FOO, SIGMETRICS'18](https://arxiv.org/abs/1711.03709)、[Cost-FOO, 2026](https://arxiv.org/html/2606.20539v1)）则无法表达跨池短路。
  - 因此，用 **AND-OR 路径 MILP** 作为受限路径族内的模型最优参照，再结合 [Semantic Caching: From Offline Learning to Online Adaptation (2025)](https://arxiv.org/abs/2508.07675) 与 [Online Weighted Paging with Unknown Weights (2024)](https://arxiv.org/html/2410.21266v1) 的“离线参照 + 在线原始-对偶定价”范式，以周期 LP 对偶空间价格 $\lambda_k$ 做在线快筛并用同条件淘汰兜底，是理论上最严密、工程上免调步长超参的务实选型。

---

### 疑虑 4：为什么不能仅靠相似度阈值做语义复用，而必须硬校验 + 风险门控前置？

* [Safety-Conditioned Cache Routing for LLM Response Reuse (2026)](https://arxiv.org/html/2611.10418v1) 系统指出：查询语义相似并不保证旧回答可安全复用，**权限状态、支持证据、来源版本或工具上下文的变化**都会使相似命中失效，且固定相似度阈值在不同问题上误用率极不均匀，必须结合条件校验与 Verifier 机制；
* [Rethinking Web Retrieval Infrastructure for LLM Agents (2026)](https://arxiv.org/html/2609.22486v2) 进一步提出“语义覆盖缺失（Semantic Coverage Miss）”与按过时风险门控缓存复用（如 FreshCache）；
* [From Exact Hits to Close Enough (2026)](https://arxiv.org/html/2603.03301v1) 与 [Predictive Hierarchical Cache for RAG (2026)](https://arxiv.org/html/2601.11553v2) 补充了语义与层次化 RAG 缓存中的新型淘汰与复用挑战。这直接支撑了你在 MILP 路径构造前就将硬校验与 C1 风险门控作为**硬前置过滤**的设计。

---

## 二、全景对照表：算法 / 机制 × 核心文献 × 可直接引用的事实论点

| 你的设计模块 | 核心文献与开源工作 | 可直接引用的具体论点（不夸大、不外推） |
| :--- | :--- | :--- |
| **多阶段缓存与多步调用代价** | [Caching Reasoning (2026)](https://arxiv.org/html/2601.16286v1)；[VexDB (VLDB'26)](https://vldb.org/2026/Workshops/VLDB-Workshops-2026/DATAI-ADS/ADS26_15.pdf)；[Temporal Semantic Caching (2026)](https://arxiv.org/html/2605.20630v1) | 智能体应缓存中间推理/计划步骤而非仅缓存最终回答；语义计划成本取决于模型调用次数及预期输入输出规模 |
| **AND-OR 路径 MILP 与非次模动机** | [Mistry et al. (SIGMOD'01)](https://www.cse.iitb.ac.in/~sudarsha/Pubs-dir/viewmaint-sigmod01.pdf)；[FemtoCaching](https://arxiv.org/html/1109.4179v4)；[Bai & Bilmes (ICML'18)](http://proceedings.mlr.press/v80/bai18a/bai18a.pdf)；[Cost-FOO (2026)](https://arxiv.org/html/2606.20539v1) | AND-OR 图刻画多路径互斥与共享依赖；互补特征破坏次模假设；异质代价缓存需要离线最优参照衡量在线策略差距 |
| **周期 LP 对偶空间价格 $\lambda_k$** | [Semantic Caching: Offline to Online (2025)](https://arxiv.org/abs/2508.07675)；[Online Weighted Paging (2024)](https://arxiv.org/html/2410.21266v1)；[DROPS 2020](https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.APPROX/RANDOM.2020.60) | 离线优化到在线适应的语义缓存框架；未知代价下的原始-对偶在线缓存；全局指导 + 确定性护栏的稳健组合范式 |
| **安全门控与前置过滤** | [Safety-Conditioned Cache Routing (2026)](https://arxiv.org/html/2611.10418v1)；[Rethinking Web Retrieval (2026)](https://arxiv.org/html/2609.22486v2) | 权限、支持证据与来源版本变化会导致语义命中失效；固定相似度阈值误用率不均，需按过时/失效风险门控复用 |
| **局部修复 + 原请求双检（`DualVerify`）** | [Budgeted Repair of Stale KV Caches (2026)](https://arxiv.org/html/2609.17983v1)；[RelaxKV (2026)](https://arxiv.org/html/2609.33503v1)；[RARR (ACL'23)](https://aclanthology.org/2023.acl-long.910.pdf)；[EMNLP'24](https://aclanthology.org/2024.emnlp-main.985.pdf)；[EVAR (EMNLP'26)](https://aclanthology.org/2026.emnlp-main.577.pdf) | 源文档编辑使缓存过期，预算内选择性修复优于盲目全量重算；文本后编辑改动 10%–20% 即可修正事实归因；结合原问题分解的证据核验精度更高 |
| **后台主动维护 + Lyapunov 预算调度** | [XFetch / xfetch-rs (VLDB'15)](https://github.com/kanru/xfetch-rs)；[Neely](https://arxiv.org/html/1008.3519v2)；[LYRA (2026)](https://arxiv.org/html/2608.07392v1)；[Update for Decisions (2026)](https://arxiv.org/html/2609.01082v1)；[Proactive Caching (2025)](https://arxiv.org/html/2408.05996v2) | 后台主动刷新可消除热点失效带来的前台尾延迟；更新决策应由下游任务效用而非盲目新鲜度驱动；Lyapunov 虚拟队列可将长期预算约束解耦为逐轮轻量调度 |

---

## 三、可直接复用的「问题背景与分析（§1.1）」学术表述素材

> **使用建议**：你当前的 §1.1 篇幅（~2,200 字 + 图 1-1 占位）已经非常匹配课题组论文标准，**不需要大幅扩写**。下面按你 §1.1 的五个段落位置分别提供 **1–2 句克制、高密度的学术增补句**，你只需挑选最契合的 2–4 处轻轻嵌进去（或留到 §1.0 相关工作），新增引文顺延排在 `[35]` 之后即可。

### 1. 强化「§1.1 开篇：多阶段中间缓存与多步调用代价」
* **可复用表述**：
  > 近期面向智能体系统的研究进一步指出，仅在终端缓存最终回答难以覆盖复杂工作流中的阶段性重复计算，缓存中间推理与计划步骤具有显著的通用加速潜力（[Caching Reasoning, 2026](https://arxiv.org/html/2601.16286v1)；[Temporal Semantic Caching, 2026](https://arxiv.org/html/2605.20630v1)）。同时，面向智能体语义查询的代价建模表明，执行计划的主要开销由多步模型调用次数及其输入输出规模共同决定（[VexDB, VLDB'26](https://vldb.org/2026/Workshops/VLDB-Workshops-2026/DATAI-ADS/ADS26_15.pdf)），这使得一次完整回答或可靠计划模板的复用往往对应多轮模型与外部接口调用的联合节省，而非单次调用的简单替换。
* **建议落位**：§1.1 第 1–2 段（表 1-1 之前）。

### 2. 强化「§1.1 难点一：当前复用的隐性开销与语义风险」
* **可复用表述**：
  > 近期关于大模型语义缓存安全性的研究表明，查询文本的语义相似并不等价于回答的可复用性：当权限状态、支持证据、来源版本或工具上下文发生变化时，语义命中仍可能返回失效或不安全的旧回答；此外，单一固定的相似度阈值在不同查询分布下的误用率极不均匀，仅靠排序相关性难以支撑可靠放行（[Safety-Conditioned Cache Routing, 2026](https://arxiv.org/html/2611.10418v1)）。在动态检索场景中，即使向量检索总能返回 Top-$k$ 结果，仍可能因新证据未覆盖而产生语义覆盖缺失，需基于过时或失配风险对复用实施显式门控（[Rethinking Web Retrieval, 2026](https://arxiv.org/html/2609.22486v2)）。
* **建议落位**：§1.1「当前复用的隐性开销与语义风险」段末。

### 3. 强化「§1.1 难点二：依赖更新与单一决策信号的局限」
* **可复用表述**：
  > 这一局限与近期目标导向更新研究的结论一致：信息新鲜度本身并不等同于缓存状态对当前任务的正确性，单纯依赖条目年龄（如固定 TTL）既可能持续复用已失真的旧结果，也可能对未受下游任务影响的条目执行无谓刷新（[Update for Decisions, Not Freshness, 2026](https://arxiv.org/html/2609.01082v1)）。
* **建议落位**：§1.1「依赖更新与单一决策信号的局限」中 00:00 分区反例之后。

### 4. 强化「§1.1 难点三：有限容量下的集合边际收益」
* **可复用表述**：
  > 与传统以命中率为单一目标的等代价缓存不同，云端与大模型服务中各类对象的重建代价高度异质，以命中率导向的策略（如 LRU）往往严重偏离真实成本最优（[Cost-FOO, 2026](https://arxiv.org/html/2606.20539v1)；[Semantic Caching: Offline to Online, 2025](https://arxiv.org/abs/2508.07675)）。更关键的是，智能体多阶段路径同时存在“上游短路互斥”与“多证据块互补依赖”，类似数据库多查询优化中的 AND-OR 执行结构（[Mistry et al., SIGMOD'01](https://www.cse.iitb.ac.in/~sudarsha/Pubs-dir/viewmaint-sigmod01.pdf)）：当多块证据缺一不可时，缓存集合收益不再满足传统网络缓存依赖的次模性假设（[FemtoCaching](https://arxiv.org/html/1109.4179v4)），因此按单条目独立估值排序不仅会重复计费，还容易遗漏高价值的互补组合。
* **建议落位**：§1.1「有限容量下的集合边际收益」后半段（引出路径级集合边际估值）。

### 5. 强化「§1.1 难点四：外部更新引发的依赖维护与修复权衡」
* **可复用表述**：
  > 近期研究已开始关注源文档编辑后的过期缓存修复问题：在推理层，[Budgeted Repair of Stale KV Caches (2026)](https://arxiv.org/html/2609.17983v1) 与 [RelaxKV (2026)](https://arxiv.org/html/2609.33503v1) 将缓存处理划分为直接复用、全量重算与预算约束下的选择性修复；而在应用层自然语言回答中，基于证据的后编辑研究（[RARR, ACL'23](https://aclanthology.org/2023.acl-long.910.pdf)）表明，针对局部事实冲突往往只需修订 10%–20% 的文本即可恢复事实归因，但仍需结合原问题上下文进行逐主张核验以防止漏答或幻觉（[EMNLP'24](https://aclanthology.org/2024.emnlp-main.985.pdf)；[EVAR, EMNLP'26](https://aclanthology.org/2026.emnlp-main.577.pdf)）。与此同时，与允许返回短暂旧数据的传统 Web 后台刷新（如 Stale-While-Revalidate）不同，事实型智能体回答在更新后必须先阻断过期复用，并在跨更新不均衡负载与有限后台算力预算下，审慎权衡按需重算、局部修复与完整重生成。
* **建议落位**：§1.1「外部更新引发的依赖维护与修复权衡」段中/段末。

---

## 四、答辩高频追问 30 秒应答参考

1. **追问：“已经有 `Budgeted Repair of Stale KV Caches` 和 `RARR` 了，你的更新维护区别在哪？”**
   * **应答**：`arXiv:2609.17983` 和 `RelaxKV` 修的是模型内部推理层的 **KV Cache 张量**，无法直接替代应用层的检索/回答逻辑；`RARR` 做的是单条静态文本的后编辑，没有考虑流式更新下的**版本竞态防写回**和**跨更新后台预算调度**。我们的工作把这两条线在**应用层 `rag → resp` 回答缓存**里闭环结合：先三态重检定位受影响条目，再在长期预算下用 Lyapunov 启发式决定按需/局部修/重生成，修完用原请求必答 `DualVerify` 质检并按版本条件提交。
2. **追问：“后台主动修真的比等用户来按需重算更省钱吗？”**
   * **应答**：我们不夸大“一定更省钱”。对**完整重生成**来说，后台修 1 次、前台少算 1 次，总调用次数并不净省，核心赚的是**消除了首次前台用户的等待时间**；对**局部改写**来说，只有当“局部改写 + 双检 + 失败回退期望”确实低于按需全链路、且该条目在窗口内大概率再被访问时，才能同时省前台时间和部分调用费用——这正是 C3 配对实测要定量界定的适用边界。
3. **追问：“为什么用 MILP、LP 价格和 Lyapunov，而不是全用简单启发式？”**
   * **应答**：三个工具分别解决一个具体痛点且代码极轻：**AND-OR MILP** 只在离线跑，解决多块互补破坏次模性后的模型最优参照问题；**周期 LP 空间价格 $\lambda_k$** 免调步长超参，帮在线池满时快速拦掉低价值噪音；**Lyapunov 虚拟队列**只用一行加减法记账，解决 40 次更新波及面忽大忽小时静态背包预算僵化的问题。
