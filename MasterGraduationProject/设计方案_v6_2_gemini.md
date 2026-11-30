# 第一章异质缓存设计方案优化调整计划书（v6.2 · 路线 B 原型前收敛规格书）

> **文档定位**：本计划书（`v6.2`）全面吸纳 Codex 对 `v6.1` 的审阅意见，正式确立**路线 B（系统/应用型论文）**为第一章最终演进方向，并作为**进入原型编码与配对实测前的最后一份纸面收敛规格书**。
>
> **本轮收敛原则（止损防空转）**：
> 1. **零新增数学模块**：不再引入新优化器或新定理，彻底撤销“封版”“双影子价格统一最优”“逼近离线最优”等超越当前证据的表述；
> 2. **全部事实对齐当前主数据**：废弃旧版 `dataset-v0.1.0` 的 `u0023=602` 等历史数字，统一对齐仓库当前主数据 `dataset-v0.3.0`（`DATASET_CARD.md` 为 `v0.7.0`）；
> 3. **显式标注每项状态**：全文关键设计按 `verified`（当前数据/实测支持）、`model_only`（仅模型内成立）、`assumed`（明确假设，待实测）、`not_implemented`（原型尚未完成）四类状态透明标记；
> 4. **后续推进方式**：本文档交付后**停止纯纸面审阅循环**，直接交由 Codex 启动离散事件原型与 C3 配对实测，待真实实验数据产出后再一次性改写论文 §1.2–§1.4 正文。
>
> **保护红线**：论文 §1.0（绪论/相关工作预留素材）、已封版的 §1.1 以及参考文献 `[1]–[35]` 原编号顺序均保持不变。

---

## 0. 科研主线（路线 B）、贡献层级与修订状态矩阵

> **核心科研主线（路线 B）**：在流式智能体中，异质缓存对象具有不同的复用前提，且上游回答短路与多对象互补依赖会改变下游残余需求。本文用 **AND-OR 路径级模型**统一描述路径互斥与互补重叠，在有限容量下通过集合边际调度四类缓存；对外部知识更新后的失效回答，先通过**三态重检**定位依赖，再在**按需、局部修复与完整重生成**之间进行带预算约束的成本—质量权衡；最终以构造负载与抽样配对实测验证各机制的真实适用边界。

### 0.1 贡献层级（克制版，杜绝五项创新并列）

| 层级 | 模块内容 | 在论文中的角色与明确边界 |
| :--- | :--- | :--- |
| **核心主贡献 1** | **路径级异质缓存估值与有限容量集合调度**（§1.2 + §1.3.1） | 刻画上游短路与多对象互补，在固定四池容量下以集合边际替代单条目独立估值 |
| **核心主贡献 2** | **更新后的三态重检、局部修复与完整重生成选择**（§1.3.2） | 在显式计入双检、失败回退与版本条件提交的前提下，界定局部修复相对完整重生成和按需生成的条件性收益 |
| **核心支撑机制** | **语义回答候选的硬校验与版本感知风险门控**（§1.2） | 支撑当前复用（C1），保证语义复用与路径优化使用同一安全口径 |
| **方法工具层** | **AND-OR 路径 MILP** + **周期 LP 对偶预筛** + **Lyapunov 预算启发式** | 均为服务上述两项主问题的工具（非独立理论创新）：MILP 作模型内离线参照，LP 对偶作在线预筛信号，Lyapunov 作有条件的跨更新预算控制启发式 |
| **架构与工程边界** | **固定四类分池**（不优化池间配额）；**无锁单线程 5 事件离散队列**（不做 MVCC） | 守住应用层缓存策略研究边界，不滑向分布式数据库并发内核说明书 |
| **可选扩展** | `resp` 静态层、`act` 扇出修正、伪计数平滑、广义时延—费用加权目标 | 无独立消融收益时不进入主方法，不承担主贡献 |

### 0.2 v6.1 → v6.2 带状态标记修订矩阵（回应 Codex §6.1）

| 原 v6.1 表述 | v6.2 收敛后的新表述 | 依据 / 校验来源 | 状态 | 对论文的影响 |
| :--- | :--- | :--- | :--- | :--- |
| `v6.1 封版` | 原型开发前的**路线 B 收敛规格书（v6.2）** | 待原型与 C1–C4 实测跑通后再定稿 | `not_implemented` | 不把未验证设计宣称为定论 |
| `u0023` 波及 602 条形成维护洪峰 | 废弃 `v0.1.0` 旧数；对齐当前 `v0.3.0 / v0.7.0`（`u0019` 180/58，`u0023` 20/20），统一以回答级 `A_aff` 重算负荷 | `update_impact_summary.jsonl` 第 19、23 行 + 原型重检统计 | `verified`（旧错已纠）/ `not_implemented`（`A_aff` 待跑） | 决定 C3 代表事件与预算量级 |
| `MILP-OPT` 是实际系统上界，毫秒至秒级求解 | 首版受限路径族 $\mathcal{P}_q$、给定成本模型与窗口 $Q_{\mathrm{rep}}$ 下的**模型内最优参照**；实测记录变量数、覆盖率与真实耗时 | §2.2 首版路径枚举表 + HiGHS 实测日志 | `model_only` | 决定 C2 逼近比的诚实解释边界 |
| 空间价格 $\lambda_k$ + 算力价格 $Q(t)/V$ 构成统一最优 | 两个**顺序控制层**的启发式定价信号（空间准入层 + 维护预算层）；修复前增加空间准入预判与拒收结算规则 | §3.1–§3.2 分层公式 + 拒收用例单测 | `assumed` | 去掉“大一统”包装，回归系统主线 |
| Lyapunov 闭式最优并验证 $[O(1/V), O(V)]$ 定理 | 无上限闭式推导作设计动机；带 $B_{\max}$ 为**预算内贪心启发式**（配小规模离线对照），40 次更新仅报有限窗 $V$ 敏感性 | §3.3 启发式定义 + 小规模背包对照 + $V$ 曲线 | `model_only` | 守住理论边界，避免渐近外推 |
| `C4` 风险约束为 MILP 可选扩展 | **质量/风险硬前置**：构造 $\mathcal{P}_q$ 前先经 C1 同一套硬校验与风险门控过滤，时延与正确率全程联合报告 | §2.1 前置过滤规则 + 错答反例单测 | `assumed` | 杜绝“快但错”的路径拿正收益 |
| 局部修复显著更便宜 | 计入双检、失败回退与版本丢弃后的**条件性权衡结论**（同时报告局部占优与回退不占优场景） | 待补配对实测（替换 `path_costs.csv` 第 196 行 `plan` P50 代理） | `not_implemented` | 决定 C3 核心实验结论 |

---

## 1. 数据版本对齐与三层更新口径（解决 P0-1）

1. **主数据版本唯一化**：所有原型开发、预算标定与论文实验均以仓库当前冻结主干 **`dataset-v0.3.0`（`dataset/DATASET_CARD.md` 为 `v0.7.0`）** 为唯一依据；早期 `dataset-v0.1.0`（`audit_v010_report.json`）中的 `u0023=602`、`u0019=68` 仅作历史审计归档，**严禁再用于描述当前更新负载**。
2. **当前核验的更新统计事实（`verified`）**：
   * `update_impact_summary.jsonl` 第 19 行：`u0019` 为**文档级 180 条、主张级 58 条**；
   * `update_impact_summary.jsonl` 第 23 行：`u0023` 为**文档级 20 条、主张级 20 条**；
   * `dataset/events/README.md` 第 65 行：`805/1102` 为构造规则下的低主张影响比例，**不是局部修复成功率**；
   * `dataset/costs/path_costs.csv` 第 196 行：局部改写仍使用 `plan` P50 代理，必须在 C3 正式结论前替换为同触发时点的配对实测。
3. **固定三层影响口径（正文与实验严禁混用）**：
   * **文档级影响（Doc-level）**：更新文档命中的检索候选请求数（决定重检粗筛范围）；
   * **主张级影响（Claim-level）**：引用被改写/失效具体事实主张的请求数（刻画真实语义冲击面）；
   * **回答级维护集合 $A_{\mathrm{aff}}(t)$（Entry-level，唯一进入 Algorithm 3 的口径）**：第 $t$ 次更新到达时，**当前实际驻留 `resp` 池、且经确定性重检判为 `AFFECTED` 的回答条目集合**。
4. **预算参数量级待原型锚定（`not_implemented`）**：C3 代表事件、长期平均预算速率 $\bar{B}_{\mathrm{bg}}$、单轮突发上限 $B_{\max}$ 与权衡系数 $V$ 均须在原型运行于 `v0.3.0` 验证集并输出 40 次更新的真实 $A_{\mathrm{aff}}(t)$ 分布（含通知前/通知后差异）后再行确定。

---

## 2. 模型一：AND-OR 路径模型与周期 LP 对偶空间调度（§1.2–§1.3.1）

### 2.1 质量与风险硬前置过滤（解决 P0-5）
在为代表性请求 $q \in Q_{\mathrm{rep}}$ 构造可行路径集合 $\mathcal{P}_q$ 之前，**质量与安全门控作为硬前置过滤条件**，而非可选的平均风险约束：
* 任何精确 `resp` 或中间缓存路径，必须通过当前版本图 $\mathcal{G}_t$ 下的硬校验（`HardValid`）；
* 任何语义 `resp` 路径，必须满足与 C1 完全同口径的样本数下限（$n_i + m \ge N_{\min}$）与经验风险门控资格（采用候选—相似度桶兼容后验风险 $\tilde{p}_{i, b}$）；未达标者**直接从 $\mathcal{P}_q$ 中剔除**，不得进入 MILP 目标函数；
* 评估口径对齐：C2 与 C4 必须联合报告前台时延净节省、总费用、事实正确率与证据支持率；若某方案导致正确率显著下降，不能仅凭更高的 $\Delta T$ 判定其更优。

### 2.2 首版路径族枚举表、多步调用差值与广义路径代价口径（解决 P0-2 & §6.2）
为防止 `P_mid_cache` 定义模糊导致 $\mathcal{P}_q$ 遗漏或不可枚举，首版将单条请求的可行路径族严格限定在以下 **9 类显式路径模板**内（每个请求最多枚举 9 条候选路径，按当时可见状态即时判定是否可行）：

| 路径模板 ID | 依赖缓存条目 $\mathrm{Req}(p)$ | 触发条件与可见输入 | 成本来源 | 缺数 / 不可解处理 | 当前状态 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `P0_nocache` | $\emptyset$ | 兜底无缓存全链路执行 | `real_calibration_300.csv` 全链路标定 | 按难度/阶段均值显式估计并标 `EXPLICIT_EST` | `verified`（300 条标定存在） |
| `P1_resp_exact` | $\{r_{\mathrm{exact}}\}$ | 精确键命中、未暂停、过 `HardValid` | `path_costs.csv` 本地检查配对标定 | 缺则返回 `UNRESOLVABLE` | `verified` |
| `P2_resp_sem` | $\{r_{\mathrm{sem}}\}$ | Top-1 语义命中、过 `HardValid` 与 C1 风险门控 | 向量检索+校验标定；若采样探测回退计入重算差 | 兼容标注不足 $N_{\min}$ 时不入 $\mathcal{P}_q$ | `assumed`（待原型实测回退率） |
| `P3_rag_only` | $\{g_1, \dots, g_m\}$ | `resp` 未用；首版限同查询/同检索配置/同索引版本免全检 | 本地命中段 + 300 条生成阶段标定 | 缺阶段标定返 `UNRESOLVABLE`（绝不填 0） | `model_only` |
| `P4_plan_only` | $\{t_{\mathrm{plan}}\}$ | `resp` 未用；匹配规划模板，按互斥三分支有符号时差估值 | 300 条规划+执行阶段配对标定 | 缺分支统计返 `UNRESOLVABLE` | `assumed` |
| `P5_act_only` | $\{a_1, \dots, a_l\}$ | `resp` 未用；只读工具签名与快照/最新状态校验通过 | 工具跳过段 + 其余阶段标定 | 缺工具耗时标定返 `UNRESOLVABLE` | `assumed` |
| `P6_plan_rag` | $\{t_{\mathrm{plan}}\} \cup \{g_j\}$ | 同时满足 `P4` 与 `P3` 触发条件 | 仅计剩余未跳过阶段（如工具+生成） | 任一残余阶段缺数返 `UNRESOLVABLE` | `model_only` |
| `P7_rag_act` | $\{g_j\} \cup \{a_l\}$ | 同时满足 `P3` 与 `P5` 触发条件 | 仅计剩余未跳过阶段（如规划+生成） | 同上 | `model_only` |
| `P8_plan_rag_act` | $\{t_{\mathrm{plan}}\} \cup \{g_j\} \cup \{a_l\}$ | 同时满足 `P4`、`P3`、`P5` 触发条件 | 仅计最终综合生成阶段耗时 | 同上 | `model_only` |

* **路径收益口径与多步调用差值规范（做法 A）**：
  1. **主口径与广义代价扩展**：首版主目标采用端到端前台时延净节省 $\Delta T_{q, p} = T_0(q) - T(q, p)$；同时支持广义路径综合代价扩展 $\Delta \mathrm{Cost}_{q, p} = \Delta T_{q, p} + \gamma \cdot \Delta \mathrm{Fee}_{q, p}$（$\gamma \ge 0$ 为费用—时延权衡系数，$\Delta \mathrm{Fee}_{q, p} = \mathrm{Fee}_0(q) - \mathrm{Fee}(q, p)$ 涵盖整条路径的 LLM Token 费用与外部检索/工具 API 调用费用）。该口径在保持单一标量目标、不破坏 MILP 与固定四池结构的同时，自然吸收四类对象的专属资源成本（且同池内部可精准区分“高代价调用”与“低代价调用”）；
  2. **多步调用差值记账（严禁硬假定“1 次命中 = 省 1 次调用”）**：所有资源节省指标均按无缓存基线路径 $p_0$ 与实际执行路径 $p$ 的**整条链路差值**统计：
     $$
     \Delta N_{q, p}^{\mathrm{llm}} = N_0^{\mathrm{llm}}(q) - N^{\mathrm{llm}}(q, p), \qquad
     \Delta \mathrm{Tok}_{q, p} = \mathrm{Tok}_0(q) - \mathrm{Tok}(q, p), \qquad
     \Delta N_{q, p}^{\mathrm{api}} = N_0^{\mathrm{api}}(q) - N^{\mathrm{api}}(q, p)
     $$
     - **一次 `resp` 命中**省掉的是整条智能体多步链路上的**全部模型调用**（规划、工具参数生成、多轮反思/重规划、最终综合生成，实际 $\Delta N_{q,p}^{\mathrm{llm}}$ 可大于 1）以及沿途全部检索与工具 API 调用；
     - **一次 `plan` 命中**在顺利完成分支中不仅省去初始规划调用，还可能避免后续试错与重规划引发的多轮额外模型调用；在返工/超时分支中则可能倒增模型调用（即 $\Delta N_{q,p}^{\mathrm{llm}}$ 为**有符号路径差值**）；
     - **`rag` 与 `act` 命中**按路径差值分别反映省下的检索/重排 API 调用与只读外部工具 API 调用。
* **路径覆盖率与 `MILP-OPT` 诚实定义**：原型运行时必须统计实际请求流中被上述 9 类模板覆盖的比例（路径覆盖率）；`MILP-OPT` 严格定义为“上述受限路径族 $\mathcal{P}_q$、给定成本模型与窗口 $Q_{\mathrm{rep}}$ 下的模型内最优参照”，并如实记录实际变量数、约束数与 HiGHS 求解时间（删除“毫秒至秒级”无实测推测）。

### 2.3 AND-OR 路径选择 MILP 形式化（模型内离线参照）

给定冻结的 $\mathcal{G}_t$、代表性请求窗口 $Q_{\mathrm{rep}}$（权重 $w_q(H)$ 为窗口 $H$ 内预计请求量，同簇按代表样本均分）及四池候选集 $\mathcal{I} = \bigcup_k \mathcal{I}_k$：
* **决策变量**：$x_i \in \{0, 1\}\;(\forall i \in \mathcal{I})$，$y_{q, p} \in \{0, 1\}\;(\forall q \in Q_{\mathrm{rep}},\; \forall p \in \mathcal{P}_q^{\mathrm{safe}})$；
* **优化模型**（主实验令 $\Delta R_{q, p} = \Delta T_{q, p}$；广义代价扩展令 $\Delta R_{q, p} = \Delta \mathrm{Cost}_{q, p} = \Delta T_{q, p} + \gamma \cdot \Delta \mathrm{Fee}_{q, p}$，全部约束结构保持不变）：
  $$
  \max_{x, y} \; \sum_{q \in Q_{\mathrm{rep}}} w_q(H) \sum_{p \in \mathcal{P}_q^{\mathrm{safe}}} y_{q, p}\,\Delta R_{q, p}
  $$
  $$
  \begin{aligned}
  \text{s.t.}\quad & \text{(C1) OR-路径互斥：} && \sum_{p \in \mathcal{P}_q^{\mathrm{safe}}} y_{q, p} = 1, && \forall q \in Q_{\mathrm{rep}} \\
  & \text{(C2) AND-互补依赖：} && y_{q, p} \le x_i, && \forall q \in Q_{\mathrm{rep}},\;\forall p \in \mathcal{P}_q^{\mathrm{safe}},\;\forall i \in \mathrm{Req}(p) \\
  & \text{(C3) 四池固定容量：} && \sum_{i \in \mathcal{I}_k} c_i\,x_i \le B_k, && \forall k \in \{\mathrm{resp},\mathrm{rag},\mathrm{act},\mathrm{plan}\}
  \end{aligned}
  $$
* **局部非次模反例（`model_only`，数学成立）**：当某 `rag` 路径需证据块 $A$ 与 $B$ 同时命中才能省 800 ms、单存任一块省 0 ms 时，$f(\{B\}\mid\emptyset) = 0 < f(\{B\}\mid\{A\}) = 800\text{ ms}$，破坏普通次模缓存假设（[FemtoCaching](https://arxiv.org/html/1109.4179v4)、[Ioannidis & Yeh](https://arxiv.org/abs/1604.03175)），说明不能不加论证直接套用次模近似；约束 (C1)+(C2) 对应数据库经典 AND-OR 视图选择表达（[Mistry et al., SIGMOD'01](https://www.cse.iitb.ac.in/~sudarsha/Pubs-dir/viewmaint-sigmod01.pdf)）。

### 2.4 周期 LP 对偶空间预筛（启发式信号）+ 同条件候选感知淘汰
* **定位声明（`model_only / heuristic`）**：对上述 MILP 做 LP 松弛（$x_i, y_{q,p} \in [0, 1]$）并对 (C3) 提取的对偶乘子 $\lambda_k \ge 0$，**仅作为池满时的在线启发式快速预筛信号**，不宣称构成整数缓存的在线最优保证。
* **运行规则**：
  1. 后台每 $W_{\mathrm{lp}}$ 条请求（验证集选定，如 100–200 条）或大更新后，在 $Q_{\mathrm{rep}}$ 上用 `scipy.optimize.linprog` 解一次 LP 松弛，直接读取四池容量约束的对偶变量 $\lambda_k$（零步长超参，求解耗时计入系统总开销）；
  2. 前台准入（Alg.2）池满时，先以 $\Delta S_{\mathrm{upper}}(i) / c_i \le \eta\,\lambda_k$（$\eta \in (0, 1]$ 在验证集选定）快速过滤明显低效候选；通过预筛后，在**清完死条目的同条件基准 `M_no`** 上执行**候选感知逐轮密度淘汰**（保护新候选 $i$，解决 `18→19` 反例），最终严格以 $\Delta S(M_{\mathrm{yes}}, M_{\mathrm{no}}) > 0$ 拍板提交。

### 2.5 四类对象专属特征建模（口径统一）
四类专属特征仅用于构造 §2.2 的路径代价估计与初筛，不再存在跨类排序总分 `V_final`：
1. **`resp`**：在线分簇均分簇权重，按整条多步链路差值刻画省下的全部模型调用、Token、检索/工具 API 与端到端时延；路径分布与前台成本均不变时边际增量为 0；
2. **`rag`**：冻结 $\mathcal{G}_t$，首版在可验证前提下区分免检/补检/全检，按路径差值计入省下的检索/重排 API 调用与时延，不先全检再算省掉；
3. **`plan`**：互斥三分支（未进执行 / 顺利完成 / 返工或超时），使用有符号路径差值（反映顺利复用省去的多轮规划/试错调用，以及返工倒增的额外调用），$q_i$ 分母为进入执行次数；
4. **`act`**：限只读、区分固定快照与最新状态，按路径差值计入省下的外部工具 API 调用与时延；扇出 $d_i$ 仅作可选排序特征，不乘进毫秒收益。

---

## 3. 模型二：分层预算维护——Lyapunov 预算内贪心启发式（§1.3.2）

### 3.1 明确采用“两层顺序控制架构”（解决 P0-3）
本方案诚实采用**两个顺序决策层**（空间准入层 + 更新维护预算层），**不再宣称“双影子价格统一最优”**。为修补两层之间的脱节风险（花后台算力修复后却被空间池拒收），引入以下硬衔接规则：
1. **修复前空间准入预判**：在 `LyapunovMaintenance` 为失效条目 $i \in A_{\mathrm{aff}}(t)$ 计算主动维护动作（$a \in \{1, 2\}$）的净收益前，先执行一次轻量**空间机会成本扣除 / 干跑准入检查**：
   $$
   \widehat{G}_{i, a}^{\mathrm{net}}(t) = G_{i, a}(t) - \lambda_{\mathrm{resp}} \cdot c_i
   $$
   若 $\widehat{G}_{i, a}^{\mathrm{net}}(t) \le 0$（或干跑 `EvalDelta(M_yes, M_no) ≤ 0`），说明即使修好也难以在 `resp` 池中留存，直接将该动作剪枝，退回 $a = 0$（留待按需）；
2. **提交时被拒的明确结算**：若修复前通过预判、但等到 `REPAIR_DONE` 时因期间新热条目入池导致 `PrimalDualSetSchedule` 拒绝写回，则：① 实际消耗的修复与核验成本**全额计入后台总成本并结算进虚拟队列 $Q(t)$**；② 该次修复的已实现前台收益**严格记为 0**；③ 条目状态置为 `DROPPED`。

### 3.2 $G_{i,a}(t)$ 的显式可计算定义与去重聚合（解决 P0-3 & P0-4）
避免对服务同一请求/同一语义簇的多个受影响回答重复计费，将动作 $a \in \{0, 1, 2\}$ 相对“按需生成并准入”基线的预期前台收益 $G_{i,a}(t)$ 定义为**可计算的去重集合边际**：
* 设 $Q_{\mathrm{compat}}(i, H)$ 为滑动窗预测在未来规划窗 $H$ 内会命中条目 $i$ 且版本/权限相容的预计请求集合，每个请求 $q$ 的预计到达量为 $\hat{w}_q(H)$；若 $A_{\mathrm{aff}}(t)$ 中多个条目覆盖同一语义簇，**按主代表条目或集合边际增量划分，绝不重复叠加同一请求的首次加速收益**；
* 对动作 $a = 0$（留待按需）：$C_{i,0} = 0,\; G_{i,0}(t) = 0$；
* 对动作 $a = 1$（主动局部修复）：
  $$
  C_{i, 1} = C_{\mathrm{revise}}(i) + C_{\mathrm{verify}}(i) + \hat{p}_{\mathrm{fb}}(i)\bigl(C_{\mathrm{regen}}^{\mathrm{fail}}(i) + C_{\mathrm{verify}}(i)\bigr)
  $$
  $$
  G_{i, 1}(t) = \bigl(1 - \hat{p}_{\mathrm{drop}}(i, 1)\bigr) \cdot \mathbb{P}\!\left(N_i(H) \ge 1\right) \cdot \Delta T_{\mathrm{first}}(i)
  $$
  其中 $\mathbb{P}(N_i(H) \ge 1) = 1 - \exp(-\hat{\lambda}_i H)$ 为窗口 $H$ 内至少到达一次相容请求的概率，$\Delta T_{\mathrm{first}}(i)$ 为相对按需路径缩短首次相容请求关键路径的前台时延节省（绝不记成省两次生成），$\hat{p}_{\mathrm{drop}}(i, 1)$ 为因核验失败且预算不足或期间版本再变而丢弃的估计概率；
* 对动作 $a = 2$（主动完整重生成）：$C_{i, 2} = C_{\mathrm{regen}}(i) + C_{\mathrm{verify}}(i)$，$G_{i, 2}(t) = (1 - \hat{p}_{\mathrm{drop}}(i, 2)) \cdot \mathbb{P}(N_i(H) \ge 1) \cdot \Delta T_{\mathrm{first}}(i)$。

### 3.3 Lyapunov 价格引导的预算内贪心启发式与理论边界（解决 P0-4）
* **虚拟预算赤字队列**：维护 $Q(t+1) = \max(Q(t) + C_{\mathrm{actual}}(t) - \bar{B}_{\mathrm{bg}},\, 0)$，令算力调节系数 $\mu_{\mathrm{bg}}(t) = Q(t) / V$。
* **两阶段决策规则**：
  1. 对每个 $i \in A_{\mathrm{aff}}(t)$ 做 LP-支配剪枝与空间准入预判后，计算单条目倾向动作 $a_i^* = \arg\max_{a \in \{0,1,2\}}(\widehat{G}_{i,a}^{\mathrm{net}}(t) - \mu_{\mathrm{bg}}(t) \cdot C_{i,a})$；
  2. **突发硬上限 $B_{\max}$ 截断（明确标为启发式）**：若选中主动修复的总预计成本超过 $B_{\max}$，则按净性价比 $(\widehat{G}_{i,a^*}^{\mathrm{net}}(t) - \mu_{\mathrm{bg}}(t) C_{i,a^*}) / C_{i,a^*}$ 降序贪心截断至 $B_{\max}$ 以内，其余退回 $a = 0$。
* **理论边界诚实声明（`model_only`）**：
  1. **非逐项精确最优**：引入硬上限 $\sum C_{i,a} \le B_{\max}$ 后，单轮子问题变为带容量约束的离散选择，降序截断仅为**Lyapunov 价格引导的预算内贪心启发式**；原型将在 C3 中加入小规模精确背包/穷举对照，实测报告贪心差距；
  2. **不宣称验证渐近定理**：Neely 的 $[O(1/V), O(V)]$ 权衡（[arXiv:1008.3519](https://arxiv.org/html/1008.3519v2)）依赖平稳/遍历更新、有界二阶矩与 Slater 严格可行性；当前 40 次更新仅作**有限窗口的 $V$ 敏感性实验**，若原型证实 $G_{i,a}$ 估计噪声过大导致 Lyapunov 无稳定收益，则将其降级为可选扩展，不强行作为主结论。

---

## 4. 离散事件时序合同、6 个状态边界与三段伪代码（解决 P1-2）

### 4.1 单线程 5 事件异步队列与 6 个显式状态边界（回应 Codex P1-2）
系统采用无锁单线程离散事件队列按时间戳升序弹出 `REQ_ARRIVE`、`UPD_ARRIVE`、`REPAIR_START`、`REPAIR_DONE`、`JUDGE_DONE`。针对 Codex P1-2 指出的 6 个边界状态，作如下硬性规定：

| 边界编号 | 触发场景 | 硬性处理规则 | 成本与状态归属 |
| :--- | :--- | :--- | :--- |
| **S1** | `JUDGE_DONE` 到达时，候选已被暂停、更新或淘汰 | 核对 `snapshot_version` 与条目仍驻留且未暂停；任一不符则**丢弃标注，不写入反馈桶** | 判官开销照常计入后台总成本 |
| **S2** | `JUDGE_DONE` 触发候选准入前 | 重新调用 `EntryAdmissible(obj, G_t)` 检查当前最新已知版本图 $\mathcal{G}_t$ | 版本不符则放弃准入 |
| **S3** | 同一更新轮次多个 `REPAIR_DONE` 并发回调共享 `round_rem_cap` | `REPAIR_START` 时按期望成本预占额度；`REPAIR_DONE` 时按真实消耗与预占差额实时调整 `round_rem_cap`，回退重生成前必须先检剩余额度 | 严防多回调超支突破 $B_{\max}$ |
| **S4** | 修复通过 `DualVerify` 但被 `PrimalDualSetSchedule` 拒绝 | 丢弃修复结果，条目置 `DROPPED` | 实耗全额计入后台总成本与 $Q(t)$，实现收益记 0 |
| **S5** | `PrimalDualSetSchedule` 同步执行耗时 | 显式计时；实验口径分别报告**纯模型/检索前台时延**与**含本地调度开销的端到端总时延** | 绝不隐藏在线集合评分的本地耗时 |
| **S6** | 周期 LP 刷新与 $Q(t)$ 队列更新耗时 | 每次调用均记录实际墙钟耗时与求解规模 | 全部计入系统总计算开销 |

*(重检三态 `UNCHANGED / AFFECTED / UNCERTAIN`、新增文档保守覆盖、以及必答项先从原请求提取的 `DualVerify` 规则完整继承 `v6.1` §3.3。)*

### 4.2 路线 B 三段统一伪代码

#### Algorithm 1：`OnlineReuse`（在线复用、同口径风险门控与异步判官边界）
```text
Algorithm 1: OnlineReuse(q, M, G_t, δ, ε, N_min, α_0, β_0, rng_q)
// 成对比较时按 (q_id, decision_point) 绑定确定性随机抽样
1:  c_exact ← LookupExactResp(M.resp, q)
2:  if c_exact ≠ ∅ and not c_exact.suspended and HardValid(c_exact, q, G_t) then
3:      return (c_exact.resp, TraceExactHit(c_exact))
4:
5:  c_sem ← Top1SemanticResp(M.resp, q)
6:  valid_sem ← (c_sem ≠ ∅ and not c_sem.suspended and HardValid(c_sem, q, G_t))
7:  if valid_sem then
8:      b ← SimBucket(sim(q, c_sem))
9:      (e_i, n_i, p_c, m) ← FetchCompatFeedback(c_sem, b, q.perm, q.time_window, G_t)
10:     if n_i + m ≥ N_min then
11:         p_tilde ← (e_i + m * p_c + α_0) / (n_i + m + α_0 + β_0)
12:         r ← ε if p_tilde ≤ δ else max(ε, 1 - δ / p_tilde)
13:         if rng_q.draw("resp_gate") > r then
14:             return (c_sem.resp, TraceSemHit(c_sem))
15:
16: (y, new_objs, trace) ← ExecuteRequiredPath(q, M, G_t)
17: if valid_sem then
18:     ScheduleEvent(JUDGE_DONE, t_now + d_judge, payload=(q, Snapshot(c_sem), CaptureVersions(G_t, c_sem)))
19: for each (pool_k, obj) in new_objs do
20:     PrimalDualSetSchedule(pool_k, obj, forced_remove=∅, M, B[pool_k], λ[pool_k], Q_rep, G_t)
21: return (y, trace)

OnEvent JUDGE_DONE(q, c_snap, v_snap):
22: RecordBgCost(judge_cost)
23: if IsActiveAndUnchanged(M.resp, c_snap.id, v_snap, G_t) then   // 状态边界 S1/S2
24:     UpdateFeedbackBucket(c_snap, EvaluateJudge(q, c_snap, EvidenceAt(G_t)))
```

#### Algorithm 2：`PrimalDualSetSchedule`（周期 LP 启发式预筛 + 同条件基准 + 候选感知淘汰）
```text
Algorithm 2: PrimalDualSetSchedule(pool_k, i, forced_remove, M, B_k, λ_k, Q_rep, G_t)
// 后台每 W_lp 条请求（或大更新后）在安全过滤后的 P_q^safe 上解一次 LP 松弛刷新 λ_k，计时计入总开销（S6）
1:  t0 ← Now()
2:  if c_i > B_k or not EntryAdmissible(i, G_t) then return False
3:  E_dead ← { j ∈ M[pool_k] : j.confirmed_dead }
4:  M_no ← M[pool_k] \ E_dead                              // 同条件不接纳基准
5:  M_yes ← (M_no \ forced_remove) ∪ { i }
6:
7:  // 1) 池满时以周期 LP 空间价格 λ_k 做启发式快筛
8:  if UsedBudget(M_yes) > B_k and λ_k > 0 then
9:      (ΔS_upper, ok) ← EvalDelta(M_yes, M_no, Q_rep, M, G_t)
10:     if not ok or (ΔS_upper / c_i) ≤ η * λ_k then
11:         ApplyDeadClean(M, pool_k, E_dead); RecordSchedTime(Now() - t0); return False
12:
13: // 2) 候选感知逐轮密度淘汰（保护新候选 i，解决 18→19 反例）
14: while UsedBudget(M_yes) > B_k do
15:     best_j ← None; best_density ← +∞
16:     for each j ∈ M_yes \ { i } do
17:         (loss_j, ok) ← EvalDelta(M_yes, M_yes \ { j }, Q_rep, M, G_t)
18:         if not ok then ApplyDeadClean(M, pool_k, E_dead); RecordSchedTime(Now() - t0); return False
19:         if (loss_j / c_j) < best_density then
20:             best_density ← loss_j / c_j; best_j ← j
21:     M_yes ← M_yes \ { best_j }
22:
23: // 3) 同条件最终验证 ΔS > 0（解决 105/100/102 反例）
24: (ΔS, ok) ← EvalDelta(M_yes, M_no, Q_rep, M, G_t)
25: RecordSchedTime(Now() - t0)                            // 状态边界 S5：显式记录调度耗时
26: if ok and ΔS > 0 and UsedBudget(M_yes) ≤ B_k then
27:     M[pool_k] ← M_yes; UpdateDependencyIndex(pool_k, M_yes); return True
28: ApplyDeadClean(M, pool_k, E_dead); return False
```

#### Algorithm 3：`LyapunovMaintenance`（三态重检 + 空间预判 + 预算内贪心启发式 + 实耗结算）
```text
Algorithm 3: LyapunovMaintenance(u_t, M, B_resp, λ_resp, Q_bg, V, B_bar_bg, B_max, Q_rep, G_t)
1:  ApplyUpdate(G_t, u_t); v_map ← CaptureRelevantVersions(G_t, u_t)
2:  A ← SafeDomainOrFullResp(M.resp, u_t)                  // 保守覆盖防新增文档漏检
3:  SuspendReuse(A)
4:
5:  // 阶段 1：确定性重检三态判定，得到回答级 A_aff
6:  A_aff ← ∅
7:  for each i ∈ A do
8:      state, new_topk, diff_ev ← DeterministicReRetrieveTriState(i.query, G_t)
9:      if state == UNCHANGED then ResumeAndRefreshMeta(i, new_topk, G_t)
10:     else if state == UNCERTAIN then KeepSuspended(i)
11:     else MarkConfirmedInvalid(i); A_aff ← A_aff ∪ {(i, new_topk, diff_ev)}
12:
13: // 阶段 2：去重集合收益 G_i,a + 空间准入预判 + Lyapunov 预算内贪心启发式
14: μ_bg ← Q_bg / V; selected ← []
15: G_map ← EstimateDeduplicatedClusterGain(A_aff, Q_rep, H, G_t)
16: for each (i, new_topk, diff_ev) ∈ A_aff do
17:     G_net ← { a: G_map[i][a] - (0 if a == 0 else λ_resp * c_i) for a in {0, 1, 2} }   // 空间机会成本预扣
18:     cand_actions ← PruneDominatedActions({0, 1, 2}, G_net, C_i)
19:     a_star ← argmax_{a ∈ cand_actions} (G_net[a] - μ_bg * C_i[a])
20:     if a_star == 0 or G_net[a_star] ≤ 0 then DropInvalid(M.resp, i)
21:     else
22:         score ← (G_net[a_star] - μ_bg * C_i[a_star]) / C_i[a_star]
23:         selected.append((score, i, a_star, new_topk, diff_ev))
24:
25: // 带 B_max 突发上限的降序贪心截断 + 额度预占（状态边界 S3）
26: SortDescByScore(selected); round_rem_cap[u_t.id] ← B_max
27: for each (score, i, a_star, new_topk, diff_ev) in selected do
28:     if C_i[a_star] ≤ round_rem_cap[u_t.id] then
29:         round_rem_cap[u_t.id] ← round_rem_cap[u_t.id] - C_i[a_star]
30:         ScheduleEvent(REPAIR_START, t_now, payload=(u_t.id, i, a_star, C_i[a_star], new_topk, diff_ev, v_map))
31:     else DropInvalid(M.resp, i)
32:
33: // 阶段 3：REPAIR_DONE 双检、回退额度核销、版本条件提交与实耗结算（S3/S4）
34: OnEvent REPAIR_DONE(round_id, i, a, reserved_c, new_topk, diff_ev, v_map):
35:     req_items ← ExtractRequiredItemsFromQuery(i.query) // 必答项先从原请求提取，禁读金标
36:     y_cand, ok, actual_cost ← RunRepairAndDualVerify(i, a, req_items, new_topk, round_rem_cap[round_id] + reserved_c)
37:     round_rem_cap[round_id] ← max(0, round_rem_cap[round_id] + reserved_c - actual_cost)
38:     RecordRoundActualCost(round_id, actual_cost)
39:     if not ok or RelevantVersionsChanged(G_t, v_map) then
40:         DropInvalid(M.resp, i)                         // 版本已变或核验失败：丢弃，实耗照常入账
41:     else
42:         new_entry ← BuildEntryWithClaimDeps(y_cand, new_topk, v_map)
43:         if not PrimalDualSetSchedule(resp, new_entry, forced_remove={i}, M, B_resp, λ_resp, Q_rep, G_t) then
44:             DropInvalid(M.resp, i)                     // S4：空间拒收时实现收益记 0，实耗已入账
45:     if AllScheduledRepairsFinished(round_id) then
46:         Q_bg ← max(0, Q_bg + TotalRoundActualCost(round_id) - B_bar_bg)
```

---

## 5. 八条不变量与最小原型实验矩阵（C1–C4，回应 §6.2）

### 5.1 八条不可违背的算法不变量
1. 准入收益必须与清完死条目的同条件 `M_no` 比较（`105/100/102` 反例）；
2. 单条请求完整路径净节省严格只计一次，不跨池重复相加；
3. 语义路径必须先通过 C1 同一套硬校验与风险门控才可进入 $\mathcal{P}_q$（错答快速路径不可拿正收益）；
4. 版本已变化的修复结果在 `REPAIR_DONE` 必须丢弃，不写回缓存；
5. 局部修复失败回退前须核查 `round_rem_cap`，全部实耗（含丢弃与空间拒收的沉没成本）必须据实结算入 $Q(t)$；
6. `JUDGE_DONE` 到达时若候选已暂停/更新/替换，绝不污染反馈桶；
7. `DualVerify` 必答项先从原请求提取，删掉难修主张必判失败（“原问 A+B 只答 A”用例）；
8. 校准集（标定成本）、验证集（定 $W_{\mathrm{lp}}, \eta, V, \bar{B}_{\mathrm{bg}}, B_{\max}$）与测试集（报告最终结果）严格分离。

### 5.2 最小原型实验矩阵（基于 `v0.3.0 / v0.7.0`）

| 实验 | 核心对照与必须覆盖的正/反例 | 必报指标与证据边界 |
| :--- | :--- | :--- |
| **C1（当前复用与风险门控）** | ① 兼容供体充足 vs. 供体不足退化场景；② 开关同簇借用与伪计数平滑；③ 固定阈值与逐条目门控基线 | 实际可借比例、更新后恢复过程、全流误复用率、复用中误用率、相对无缓存正确率变化、旁路判官成本 |
| **C2（路径估值 + MILP 参照）** | ① 受限路径族 **离线 `MILP-OPT` 参照** vs. 本文 **周期 LP 预筛 + 候选感知淘汰** vs. 池内独立估值 vs. LRU/LFU/GDSF；② 下游估值是否感知 `resp` 短路消融；③ 广义综合代价（$\gamma > 0$）扩展敏感性；④ 必报 ≥1 个**选择翻转**、≥1 个**不翻转**、≥1 个 **`UNRESOLVABLE` 缺数**案例 | 路径覆盖率、MILP 变量/约束数与实际求解耗时、相对 `MILP-OPT` 比例、选择变化率、端到端与纯模型净节省、**按路径差值分报的节省 LLM 调用次数 / Token 数 / RAG 与 Act API 调用次数**、本地调度耗时、正确率 |
| **C3（更新维护与修复权衡）** | ① 同触发时点配对：**局部修复 vs. 完整重生成**（覆盖局部占优、回退不占优、大范围直接重生成三例）；② **Lyapunov 预算贪心 vs. 小规模离线精确背包 vs. 静态单次预算 MCKP vs. 惰性按需**（用 `v0.3.0` 真实 `A_aff` 重选代表事件）；③ 有限窗 $V$ 敏感性扫描；④ ≥1 个**修复成功但空间拒收**的结算验证案例 | 须先补配对实测替换 `path_costs.csv` 第 196 行；分报文档级/主张级/回答级 `A_aff` 负荷、前台时延、后台总成本（含回退与沉没）、贪心差距、事实正确率与必答覆盖率 |
| **C4（整体组合端到端）** | ① 无缓存基线；② **强组合基线**（四类对象 + 相同硬校验与风险门控 + 池内独立估值 + 失效后按需生成）；③ 本文路线 B 完整方案；④ 关键组件消融（去路径耦合 / 去 LP 预筛 / 去主动修复） | 按每条请求完整路径只计一次总收益；联合报告前台净节省、P95、正确率、证据支持率、总费用（含后台与调度开销）、**总节省 LLM 调用次数 / Token 数 / 检索与工具 API 次数**及 goodput |

---

## 6. 论文 §1.2–§1.4 逐节口径替换映射（解决 P1-3 & §6.3）

*(注：本表为原型跑通后的正文改写蓝图；**严禁在原型结果产出前提前大改正文**，保护 §1.0、已封版 §1.1 及 `[1]–[35]` 编号顺序。)*

| 论文原位置（`第一章_改后初稿_第二版.md`） | 原表述（旧口径） | v6.2 路线 B 替换表述（新口径） | 改写前必须拿到的实测证据 |
| :--- | :--- | :--- | :--- |
| **§1.2.1 对象价值建模** | `V_base` 与跨类综合评分 `V_final`；`act` 扇出修正、`plan` 完成率修正、`resp` 静态层 | 四类对象专属特征仅用于构造 9 类路径模板代价；取消跨类 `V_final`，以 **AND-OR 路径集合净节省**（支持时延主口径与广义综合代价扩展，按路径差值计多步 LLM/API 节省）为统一估值基础；静态层与扇出降为可选扩展 | C2 路径覆盖率与选择翻转案例 |
| **§1.3.1 有限容量调度** | 按条目 `V_final` 排序淘汰与静态层提升 | **周期 LP 对偶空间预筛 $\lambda_k$ + 同条件基准 `M_no` + 候选感知逐轮密度淘汰**；离线以 `MILP-OPT` 作受限路径族参照 | C2 相对 `MILP-OPT` 与独立估值的实测对比 |
| **§1.3.2 更新后维护** | 单次触发的启发式修复规则 | **三态重检 → 去重集合收益与空间准入预判 → Lyapunov 预算内贪心启发式 → 原请求必答 `DualVerify` → 版本条件提交** | C3 真实 `A_aff` 负荷与配对实测（替换代理行） |
| **§1.4.4–§1.4.6 实验设计与结果** | 仅按条目评分对比，未区分旧 `v0.1.0` 统计与实测边界 | 对齐 `v0.3.0/v0.7.0` 数据口径，按 §5.2 矩阵完整呈现 C1–C4 正反例、质量—时延—模型/API 调用联合指标与消融结果 | C1–C4 全部跑通后的真实测试集日志 |

---

## 7. 原型开工准入与后续止损规则（回应 Codex §7–§8）

1. **停止纸面迭代**：不再为文字表述发起 `v6.3` 审阅循环；直接以本文档为规范交由 Codex 启动 Step 1 编码。
2. **三步落地顺序**：
   * **Step 1（极简原型 + 8 条不变量单测）**：在 `dataset-v0.3.0 / v0.7.0` 上实现 5 事件队列、9 类路径模板、Alg.1–3、`scipy.optimize.milp / linprog` 与小规模精确背包对照，先输出真实 40 次更新的 `A_aff` 分布与 MILP 实际求解耗时；
   * **Step 2（补齐 C3 配对实测 + 跑通 C1–C4）**：替换 `path_costs.csv` 第 196 行代理，产出 C2 翻转/不翻转案例与 C3 局部占优/回退不占优案例；
   * **Step 3（按真实数据一次性定稿论文 §1.2–§1.4）**：根据实测结果决定 Lyapunov、静态层等可选组件的最终保留形态，按 §6 映射表一次性同步改写论文正文。

---

## 8. 核心参考文献出处（供 §1.2–§1.3 与相关工作引用）

1. **AND-OR 执行图与数据库物化视图选择**：H. Mistry, P. Roy, S. Sudarshan, and K. Ramamritham, *"Materialized View Selection and Maintenance Using Multi-Query Optimization,"* ACM SIGMOD 2001. ([PDF](https://www.cse.iitb.ac.in/~sudarsha/Pubs-dir/viewmaint-sigmod01.pdf))
2. **次模缓存优化经典基准（非次模反例参照）**：K. Shanmugam et al., *"FemtoCaching: Wireless Content Delivery Through Distributed Caching Helpers,"* IEEE Trans. Information Theory, 2013. ([arXiv:1109.4179](https://arxiv.org/html/1109.4179v4))
3. **网络缓存自适应近似保障**：S. Ioannidis and E. Yeh, *"Adaptive Caching Networks with Optimality Guarantees,"* ACM SIGMETRICS 2016. ([arXiv:1604.03175](https://arxiv.org/abs/1604.03175))
4. **次模+超模（BP）组合优化不可近似性**：W. Bai and J. Bilmes, *"Greed is Still Good: Maximizing Monotone Submodular+Supermodular (BP) Functions,"* ICML 2018. ([PMLR v80](http://proceedings.mlr.press/v80/bai18a/bai18a.pdf))
5. **在线凸优化与非平稳流式缓存**：G. S. Paschos, A. Destounis, L. Vigneri, and G. Iosifidis, *"Online Convex Optimization for Caching Networks"* (extended from IEEE INFOCOM 2019). ([arXiv:2001.06351](https://arxiv.org/html/2001.06351v1))
6. **对抗流与含更新代价的在线缓存网络**：C. Li et al., *"Online Caching Networks with Adversarial Guarantees,"* ACM SIGMETRICS 2022. ([PDF](https://ece.northeastern.edu/fac-ece/ioannidis/static/pdf/2022/C_Li_Online_Cache_Sigmetrics_2022.pdf))
7. **变长对象缓存最小费用流离线最优界（FOO / Cost-FOO）**：D. S. Berger, N. Beckmann, and M. Harchol-Balter, *"Practical Bounds on Optimal Caching with Variable Object Sizes,"* ACM SIGMETRICS 2018 ([arXiv:1711.03709](https://arxiv.org/abs/1711.03709))；以及 *Caching for Dollars, Not Hits* ([arXiv:2606.20539](https://arxiv.org/html/2606.20539v1))。
8. **加权分页在线原始-对偶框架**：N. Bansal, N. Buchbinder, and J. Naor (JACM'12) 及未知权重扩展 ([arXiv:2410.21266](https://arxiv.org/html/2410.21266v1))。
9. **学习增强在线缓存的稳健护栏**：T. Lykouris and S. Vassilvitskii (ICML'18 / JACM'21) 及简化黑盒组合分析 ([DROPS APPROX/RANDOM 2020](https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.APPROX/RANDOM.2020.60))。
10. **李雅普诺夫漂移加惩罚随机网络优化**：M. J. Neely ([arXiv:1008.3519](https://arxiv.org/html/1008.3519v2))；长周期预算主动缓存 ([arXiv:2408.05996](https://arxiv.org/html/2408.05996v2))；动态陈旧度控制 ([PDF](https://qianpiao.github.io/files/Dynamic_Staleness_Control_for_Asynchronous_Federated_Learning_in_Decentralized_Topology.pdf))。
11. **信息年龄与 Whittle 指数缓存更新（对比参照）**：K. Avrachenkov and V. Borkar ([arXiv:1503.08558](https://arxiv.org/abs/1503.08558))；P. Ciblat and G. Caire, 2025 ([HAL](https://hal.science/hal-05172774v1/document))。
12. **在线租买 / 滑雪租借对比**：*"A Hit Rate Is a Retention Policy: Prefix-Cache Reuse in Agentic Systems"* ([PDF](https://lifeofresearch.com/preprints/122/files/124/a-hit-rate-is-a-retention-policy.pdf))；USENIX ATC'25 *Greyhound* ([PDF](https://www.usenix.org/system/files/atc25-wu-tianyuan.pdf))。