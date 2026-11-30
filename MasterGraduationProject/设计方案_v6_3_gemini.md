# 第一章异质缓存设计方案优化调整计划书（v6.3 · 路线 B 原型开工规格书）

> **文档定位**：本计划书（`v6.3`）在 `v6.2`（路线 B 方向与贡献层级均已通过 Codex 审阅）的基础上，完成了全部 6 项执行层窄补丁（2 项 P0 编码定义 + 4 项 P1 字段对齐），是**直接交付 Codex 启动 Step 1 离散事件原型编码的最终开工规格书**。
>
> **本轮窄修订闭环（零新增模块、停止纸面迭代）**：
> 1. **路径族与真实请求类型绑死（P0-1）**：将 9 类路径模板与 `dataset-v0.3.0 / v0.7.0` 的 3 类真实 `obj_types`（`rag, resp` / `act, resp` / `plan, rag, act, resp`）精确映射，补齐未缓存正常执行阶段、Top-1 门控期望收益与三类请求完整路径样例；
> 2. **去重集合收益与净空间成本修正（P0-2）**：确立语义簇**固定代表规则**杜绝同簇重复计费，将同尺寸替换的空间机会成本修正为净增量 $\lambda_{\mathrm{resp}}\cdot\max(c_{\mathrm{new}}-c_{\mathrm{old}},0)$，并显式标明泊松首次到达近似假设；
> 3. **4 项 P1 字段对齐**：`ΔS_upper` 改名 `ΔS_est`、`JUDGE_DONE` 统一为仅写反馈不触发准入、补齐 C3 预热冻结协议与 `B_max` 实际硬上限、将 `verified` 细分为 `source_verified` 与 `per_request_estimated`。
>
> **保护红线**：论文 §1.0（绪论/相关工作预留素材）、已封版的 §1.1 以及参考文献 `[1]–[35]` 原编号顺序均保持不变；**本文档交付后不再开展纯纸面审阅循环，直接进入 Step 1 原型实现与 C3 配对实测**。

---

## 0. 科研主线（路线 B）、贡献层级与状态标记规范

> **核心科研主线（路线 B）**：在流式智能体中，异质缓存对象具有不同的复用前提，且上游回答短路与多对象互补依赖会改变下游残余需求。本文用 **AND-OR 路径级模型**统一描述路径互斥与互补重叠，在有限容量下通过集合边际调度四类缓存；对外部知识更新后的失效回答，先通过**三态重检**定位依赖，再在**按需、局部修复与完整重生成**之间进行带预算约束的成本—质量权衡；最终以构造负载与抽样配对实测验证各机制的真实适用边界。

### 0.1 贡献层级（克制版）

| 层级 | 模块内容 | 在论文中的角色与明确边界 |
| :--- | :--- | :--- |
| **核心主贡献 1** | **路径级异质缓存估值与有限容量集合调度**（§1.2 + §1.3.1） | 刻画上游短路与多对象互补，在固定四池容量下以集合边际替代单条目独立估值 |
| **核心主贡献 2** | **更新后的三态重检、局部修复与完整重生成选择**（§1.3.2） | 在显式计入双检、失败回退与版本条件提交的前提下，界定局部修复相对完整重生成和按需生成的条件性收益 |
| **核心支撑机制** | **语义回答候选的硬校验与版本感知风险门控**（§1.2） | 支撑当前复用（C1），保证语义复用与路径优化使用同一安全口径 |
| **方法工具层** | **AND-OR 路径 MILP** + **周期 LP 对偶预筛** + **Lyapunov 预算启发式** | 均为服务上述两项主问题的工具（非独立理论创新）：MILP 作模型内离线参照，LP 对偶作在线预筛信号，Lyapunov 作有条件的跨更新预算控制启发式 |
| **架构与工程边界** | **固定四类分池**（不优化池间配额）；**无锁单线程 5 事件离散队列**（不做 MVCC） | 守住应用层缓存策略研究边界，不滑向分布式数据库并发内核说明书 |
| **可选扩展** | `resp` 静态层、`act` 扇出修正、伪计数平滑、广义时延—费用加权目标 | 无独立消融收益时不进入主方法，不承担主贡献 |

### 0.2 状态标记词表与 v6.3 关键收敛点
全文采用 5 类精细状态标记：`source_verified`（有实测数据源）、`per_request_estimated`（当前请求由阶段/难度均值估计）、`model_only`（仅模型内成立）、`assumed`（明确假设，待实测）、`not_implemented`（原型尚未完成）。

---

## 1. 数据版本对齐与三层更新口径

1. **主数据版本唯一化**：全部原型开发与实验均基于当前冻结主干 **`dataset-v0.3.0`（`dataset/DATASET_CARD.md` 为 `v0.7.0`）**；旧版 `v0.1.0`（`u0023=602`、`u0019=68`）仅作历史归档，不再使用。
2. **当前核验的请求分布与更新统计（`source_verified`）**：
   * 请求流三类真实 `obj_types`（`dataset/events/README.md`）：`rag, resp`（1,076 条）、`act, resp`（970 条）、`plan, rag, act, resp`（954 条），共 3,000 条；
   * `update_impact_summary.jsonl` 第 19 行：`u0019` 为**文档级 180 条、主张级 58 条**；第 23 行：`u0023` 为**文档级 20 条、主张级 20 条**；
   * `dataset/events/README.md` 第 65 行：`805/1102` 为构造规则下的低主张影响比例，**不是局部修复成功率**；
   * `dataset/costs/path_costs.csv` 第 196 行：局部改写仍使用 `plan` P50 代理，须在 C3 正式结论前替换为同触发时点的配对实测。
3. **固定三层影响口径**：区分**文档级影响**（粗筛范围）、**主张级影响**（细粒度语义冲击）与**回答级维护集合 $A_{\mathrm{aff}}(t)$**（唯一进入 Algorithm 3 的对象集合：当前驻留 `resp` 池且经确定性重检判为 `AFFECTED` 的回答条目）。

---

## 2. 模型一：AND-OR 路径模型与周期 LP 对偶空间调度（§1.2–§1.3.1）

### 2.1 质量与风险硬前置过滤及 C1/MILP 同口径对齐
* 所有精确 `resp` 与中间缓存路径，必须通过当前版本图 $\mathcal{G}_t$ 下的硬校验（`HardValid`）；
* **语义回答路径 `P2_resp_sem` 的确定性期望口径**：仅考察 **Top-1 语义候选**（不枚举第 2、3 候选）；必须先满足与 C1 完全一致的样本下限（$n_i + m \ge N_{\min}$）与兼容后验风险 $\tilde{p}_{i,b}$ 计算规则（共享同一组 `N_min, δ, ε, rng_q` 语义）。设门控重算概率为 $r_{q, i}$，则进入 MILP/LP 的 `P2_resp_sem` 路径收益定义为**门控后的期望净节省**：
  $$
  \Delta R_{q, P2} = (1 - r_{q, i})\,\Delta R_{\mathrm{hit}}(q, i) - r_{q, i}\,c_{\mathrm{probe}}(q)
  $$
  其中 $c_{\mathrm{probe}}(q)$ 为语义检索与校验回退开销；未达 $N_{\min}$ 或门控后 $\Delta R_{q, P2} \le 0$ 者直接不入 $\mathcal{P}_q^{\mathrm{safe}}$。实验中同步报告门控导致的路径覆盖率下降，并联合汇报时延、费用、正确率与证据支持率。

### 2.2 首版 9 类路径模板与真实请求类型精确映射（解决 P0-1 & P1-4）

下表将 9 类模板严格绑定到 `dataset-v0.3.0` 的三类 `obj_types`，明确每条路径的已缓存依赖与**未缓存但仍需正常执行的阶段**，保证每条进入 $\mathcal{P}_q^{\mathrm{safe}}$ 的模板均为**完整可执行路径**：

| 路径模板 ID | 适用请求类型 (`obj_types`) | 依赖缓存条目 $\mathrm{Req}(p)$ | 未缓存但仍需正常执行的阶段 | 成本来源与缺数处理 | 状态标记 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `P0_nocache` | 全部三类 | $\emptyset$ | 该请求类型的全链路所有阶段 | `real_calibration_300.csv` 全链路/阶段均值拼接（兜底必可解，标 `EXPLICIT_EST`） | `source_verified` + `per_request_estimated` |
| `P1_resp_exact` | 全部三类 | $\{r_{\mathrm{exact}}\}$ | 无（仅本地精确查找与硬校验） | `path_costs.csv` 本地检查配对标定；缺返 `UNRESOLVABLE` | `source_verified` |
| `P2_resp_sem` | 全部三类 | $\{r_{\mathrm{sem}}\}$（仅 Top-1） | 概率 $1-r$ 无；概率 $r$ 回退全链路 | 按 §2.1 门控期望收益计算；不足 $N_{\min}$ 不入 $\mathcal{P}_q^{\mathrm{safe}}$ | `assumed` |
| `P3_rag_only` | `rag, resp`；`plan, rag, act, resp` | $\{g_1,\dots,g_m\}$（完整确定性证据集） | `rag, resp` 补执行**回答生成**；嵌套任务补执行 **`plan` + `act` + 回答生成** | 限同查询/配置/索引版本完整覆盖（覆盖不足判不可行，不枚举子集）；缺阶段标定返 `UNRESOLVABLE` | `model_only` |
| `P4_plan_only` | 仅 `plan, rag, act, resp` | $\{t_{\mathrm{plan}}\}$ | 补执行 **`rag` + `act` + 回答生成**（按互斥三分支含返工有符号差值） | 300 条规划+执行阶段配对标定；缺分支统计返 `UNRESOLVABLE` | `assumed` |
| `P5_act_only` | `act, resp`；`plan, rag, act, resp` | $\{a_1,\dots,a_l\}$（只读工具集） | `act, resp` 补执行**回答生成**；嵌套任务补执行 **`plan` + `rag` + 回答生成** | 工具跳过段 + 剩余阶段标定；缺返 `UNRESOLVABLE` | `assumed` |
| `P6_plan_rag` | 仅 `plan, rag, act, resp` | $\{t_{\mathrm{plan}}\} \cup \{g_j\}$ | 补执行 **`act` + 回答生成** | 仅计剩余 `act` + 生成阶段标定；缺返 `UNRESOLVABLE` | `model_only` |
| `P7_rag_act` | 仅 `plan, rag, act, resp` | $\{g_j\} \cup \{a_l\}$ | 补执行 **`plan` + 回答生成** | 仅计剩余 `plan` + 生成阶段标定；缺返 `UNRESOLVABLE` | `model_only` |
| `P8_plan_rag_act` | 仅 `plan, rag, act, resp` | $\{t_{\mathrm{plan}}\} \cup \{g_j\} \cup \{a_l\}$ | 补执行**最终综合回答生成** | 仅计最终综合生成阶段标定；缺返 `UNRESOLVABLE` | `model_only` |

**三类请求完整路径映射样例（验收对照）**：
* **样例 1（`rag, resp`）**：完整候选路径仅包含 `{P0_nocache, P1_resp_exact, P2_resp_sem, P3_rag_only}`（共 ≤4 条）；若 `P3` 证据集未完整命中，则直接判不可行并回落至 `P0_nocache`。
* **样例 2（`act, resp`）**：完整候选路径仅包含 `{P0_nocache, P1_resp_exact, P2_resp_sem, P5_act_only}`（共 ≤4 条）；`P5` 跳过只读工具调用但必执行回答生成。
* **样例 3（`plan, rag, act, resp`）**：完整候选路径覆盖 `{P0, P1, P2, P3, P4, P5, P6, P7, P8}`（共 ≤9 条）；例如 `P6_plan_rag` 明确对应“复用 `plan` 与完整 `rag` 证据集，正常执行 `act` 与最终回答生成”，与 `P0_nocache` 同为完整端到端路径。

* **路径收益口径与多步调用差值规范（做法 A）**：首版主目标采用端到端时延净节省 $\Delta T_{q, p} = T_0(q) - T(q, p)$，支持广义代价扩展 $\Delta \mathrm{Cost}_{q, p} = \Delta T_{q, p} + \gamma \cdot \Delta \mathrm{Fee}_{q, p}$。所有模型调用次数（$\Delta N_{q,p}^{\mathrm{llm}}$）、Token（$\Delta \mathrm{Tok}_{q,p}$）与检索/工具 API 次数（$\Delta N_{q,p}^{\mathrm{api}}$）均按无缓存路径 $p_0$ 到实际路径 $p$ 的**整条链路差值**统计（绝不硬假定“1 次命中只省 1 次模型调用”，`resp` 可省整条多步调用链，`plan` 顺利完成可省多轮规划/试错而返工可为负）。
* **`MILP-OPT` 诚实界定**：严格定义为“上述受限路径族 $\mathcal{P}_q^{\mathrm{safe}}$、给定成本模型与代表窗口 $Q_{\mathrm{rep}}$ 下的模型内最优参照”，原型必报路径覆盖率、实测 vs. 估计路径占比、变量/约束数与实际 HiGHS 求解耗时。

### 2.3 AND-OR 路径选择 MILP 形式化（模型内离线参照）

给定冻结的 $\mathcal{G}_t$、代表窗口 $Q_{\mathrm{rep}}$（权重 $w_q(H)$）及四池候选集 $\mathcal{I} = \bigcup_k \mathcal{I}_k$，决策变量 $x_i \in \{0,1\}$、$y_{q,p} \in \{0,1\}$（主口径 $\Delta R_{q,p} = \Delta T_{q,p}$，广义扩展 $\Delta R_{q,p} = \Delta \mathrm{Cost}_{q,p}$）：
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
*(局部非次模反例：证据块 A、B 必须同时存在才能省 800 ms 时 $f(\{B\}\mid\emptyset)=0 < f(\{B\}\mid\{A\})=800$，说明不能直接套用普通次模近似。)*

### 2.4 周期 LP 对偶空间预筛（启发式信号）+ 同条件候选感知淘汰（解决 P1-1）
* **定位声明（`model_only / heuristic`）**：对上述 MILP 做 LP 松弛（$x_i, y_{q,p} \in [0, 1]$）并对 (C3) 读取的对偶乘子 $\lambda_k \ge 0$ 仅作在线预筛启发式信号。
* **`ΔS_est` 明确定义（替换原 `ΔS_upper`）**：后台每 $W_{\mathrm{lp}}$ 条请求（或大更新后）用 `scipy.optimize.linprog` 刷新 $\lambda_k$。池满时，将候选 $i$ 临时加入清完死条目的 `M_no` 形成临时集合 `M_temp = (M_no \ forced_remove) ∪ {i}`，计算未淘汰前的边际估计 $\Delta S_{\mathrm{est}}(i) = \mathrm{EvalDelta}(M_{\mathrm{temp}}, M_{\mathrm{no}})$（**明确标为启发式初筛估计，不宣称是严格数学上界**）。若 $\Delta S_{\mathrm{est}}(i) / c_i \le \eta\,\lambda_k$ 则快速过滤；否则进入保护候选 $i$ 的逐轮密度淘汰，最终在可行集合上以 $\Delta S(M_{\mathrm{yes}}, M_{\mathrm{no}}) > 0$ 拍板。C2 实验必报预筛误拒率及其是否影响选择翻转。

### 2.5 四类对象专属特征建模（口径统一）
四类专属特征仅用于构造 §2.2 的 9 类路径代价估计，取消跨类总分 `V_final`：`resp` 按整条多步链路差值刻画模型调用/Token/API/时延；`rag` 冻结 $\mathcal{G}_t$ 限完整确定性证据集免检；`plan` 采用互斥三分支有符号差值；`act` 限只读与快照/最新状态校验（扇出 $d_i$ 仅作可选扩展）。

---

## 3. 模型二：分层预算维护——固定代表去重与 Lyapunov 预算启发式（§1.3.2）

### 3.1 两层顺序控制与净空间成本修正（解决 P0-2）
空间准入层（$\lambda_k$）与维护预算层（$Q(t)/V$）为**两个顺序控制层**（不宣称统一最优）。由于修复写回采用 `forced_remove = {i}`（以新条目替换旧条目 $i$），**净增空间仅为 $\Delta c_i = \max(c_{\mathrm{new}} - c_{\mathrm{old}},\, 0)$**（同尺寸替换净增空间为 0）。因此修复前空间机会成本预扣修正为：
$$
\widehat{G}_{i, a}^{\mathrm{net}}(t) = G_{i, a}(t) - \lambda_{\mathrm{resp}} \cdot \max(c_{\mathrm{new}} - c_{\mathrm{old}},\, 0)
$$
若 $\widehat{G}_{i, a}^{\mathrm{net}}(t) \le 0$（或对新尺寸膨胀条目的干跑准入不通过），则剪枝退回 $a = 0$（按需）。若提交时仍被空间池拒收，实耗全额入账 $Q(t)$、实现收益记 0、条目置 `DROPPED`。

### 3.2 `A_aff` 同簇固定代表去重与泊松首次到达假设（解决 P0-2）
为彻底消除覆盖同一语义簇的多个失效回答之间的收益重复计费，确立可执行去重协议：
1. **语义簇分组与固定代表规则**：将确认失效的回答集合 $A_{\mathrm{aff}}(t)$ 按 `cluster_id` 分组；在每个语义簇 $g$ 内，选取**历史相容有效复用次数最高**（平手取最近访问时间最新）的唯一条目 $i^*(g)$ 作为该簇**固定代表**承接簇级首次加速收益，同簇其余重叠失效条目收益置 $0$ 并直接释放为按需（`DropInvalid`），从而保证跨簇收益严格可加、簇内零重复计费；
2. **首次到达收益与泊松近似假设（`assumed`）**：对每簇代表条目 $i = i^*(g)$，动作 $a = 0$ 代价与收益均为 0；动作 $a \in \{1, 2\}$ 仅计入相对按需基线**缩短首次相容请求关键路径的前台预期收益**（后续重复命中已由按需基线入池覆盖）：
   $$
   G_{i, a}(t) = \bigl(1 - \hat{p}_{\mathrm{drop}}(i, a)\bigr) \cdot \mathbb{P}\!\left(N_g(H) \ge 1\right) \cdot \Delta T_{\mathrm{first}}(i), \qquad \mathbb{P}\!\left(N_g(H) \ge 1\right) \approx 1 - \exp(-\hat{\lambda}_g H)
   $$
   其中 $\hat{\lambda}_g$ 由该语义簇 $g$ 在近期滑动验证窗内的相容请求到达率估计，指数项明确标注为**泊松首次到达近似假设**（C3 将检验偏离泊松到达时的稳健性）；局部修复期望成本 $C_{i,1} = C_{\mathrm{revise}}(i) + C_{\mathrm{verify}}(i) + \hat{p}_{\mathrm{fb}}(i)(C_{\mathrm{regen}}^{\mathrm{fail}}(i) + C_{\mathrm{verify}}(i))$，完整重生成 $C_{i,2} = C_{\mathrm{regen}}(i) + C_{\mathrm{verify}}(i)$。

### 3.3 带实际硬上限 $B_{\max}$ 的 Lyapunov 预算内贪心启发式（解决 P1-3）
* 维护虚拟赤字队列 $Q(t+1) = \max(Q(t) + C_{\mathrm{actual}}(t) - \bar{B}_{\mathrm{bg}},\, 0)$，$\mu_{\mathrm{bg}}(t) = Q(t) / V$；
* 对各簇代表条目经 LP-支配剪枝后选 $a_i^* = \arg\max_{a}(\widehat{G}_{i,a}^{\mathrm{net}}(t) - \mu_{\mathrm{bg}}(t) C_{i,a})$，超过单轮硬上限 $B_{\max}$ 时按净性价比 $(\widehat{G}_{i,a^*}^{\mathrm{net}} - \mu_{\mathrm{bg}} C_{i,a^*}) / C_{i,a^*}$ 降序截断；
* **`B_max` 硬上限语义（实际后台消耗硬上限）**：不仅是启动前预计预算上限，更是**实际后台消耗硬上限**——局部修复失败拟触发回退重生成或二次 `DualVerify` 前，必须先检查剩余实际额度 `round_rem_cap`，不足则中止回退并安全退回 `DropInvalid`；
* **理论边界声明（`model_only`）**：带 $B_{\max}$ 截断为**预算内贪心启发式**（C3 配小规模离线精确背包对照量化贪心差距）；40 次更新仅报有限窗 $V$ 敏感性，不宣称验证渐近定理。

---

## 4. 离散事件时序合同、状态边界与三段伪代码（解决 P1-2 & P1-3）

### 4.1 无锁单线程 5 事件队列与 6 条对齐后的状态边界
事件按 `(event_time, priority, round_id, entry_id)` 确定性升序弹出（彻底消除同一时间戳多个 `REPAIR_DONE` 回调的不确定顺序）：

| 边界编号 | 触发场景 | 硬性处理规则 | 成本与状态归属 |
| :--- | :--- | :--- | :--- |
| **S1** | `JUDGE_DONE` 到达时，候选已被暂停、更新或淘汰 | 校验 `snapshot_version` 与条目仍驻留且未暂停；一致则写回反馈桶，任一不符则丢弃标注。**判官仅更新反馈，不触发新条目准入**（与 Alg.1 严格一致） | 判官开销照常计入后台总成本 |
| **S2** | C3 预热与 `A_aff` 初始状态 | 固定预热窗口（不覆盖目标评测更新）、固定初始 `resp` 容量与预热替换规则，预热后冻结初始缓存快照；**所有 C3 对照共享同一初始状态** | 保证各策略面对完全一致的 `A_aff` 起点 |
| **S3** | 多条 `REPAIR_DONE` 共享实际硬上限 `round_rem_cap` | `REPAIR_START` 预占期望成本；`REPAIR_DONE` 按实耗实时核销 `round_rem_cap`，**任何回退重生成或二次核验前均先检剩余实际额度，不足即中止** | 严守 $B_{\max}$ 实际硬上限 |
| **S4** | 修复过 `DualVerify` 但被空间池 `PrimalDualSetSchedule` 拒绝 | 丢弃修复结果，条目置 `DROPPED` | 实耗全额入账后台与 $Q(t)$，实现收益记 0 |
| **S5** | `PrimalDualSetSchedule` 同步执行耗时 | 显式计时，分报纯模型/检索前台时延与含本地调度的端到端总时延 | 不隐藏在线集合评分耗时 |
| **S6** | 周期 LP 刷新与 $Q(t)$ 更新耗时 | 每次调用均记录墙钟耗时与 LP 规模 | 全部计入系统总计算开销 |

### 4.2 路线 B 三段统一伪代码（可直接编码）

#### Algorithm 1：`OnlineReuse`（在线复用、同口径风险门控与异步判官）
```text
Algorithm 1: OnlineReuse(q, M, G_t, δ, ε, N_min, α_0, β_0, rng_q)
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
23: if IsActiveAndUnchanged(M.resp, c_snap.id, v_snap, G_t) then   // S1：仅写反馈，不触发准入
24:     UpdateFeedbackBucket(c_snap, EvaluateJudge(q, c_snap, EvidenceAt(G_t)))
```

#### Algorithm 2：`PrimalDualSetSchedule`（周期 LP 启发式预筛 `ΔS_est` + 同条件基准 + 候选感知淘汰）
```text
Algorithm 2: PrimalDualSetSchedule(pool_k, i, forced_remove, M, B_k, λ_k, Q_rep, G_t)
// 后台每 W_lp 条请求（或大更新后）在 P_q^safe 上解一次 LP 松弛刷新 λ_k，耗时计入总开销（S6）
1:  t0 ← Now()
2:  if c_i > B_k or not EntryAdmissible(i, G_t) then return False
3:  E_dead ← { j ∈ M[pool_k] : j.confirmed_dead }
4:  M_no ← M[pool_k] \ E_dead                              // 同条件不接纳基准
5:  M_yes ← (M_no \ forced_remove) ∪ { i }
6:
7:  // 1) 池满时用未淘汰前临时集合的启发式估计 ΔS_est 与 λ_k 快筛
8:  if UsedBudget(M_yes) > B_k and λ_k > 0 then
9:      (ΔS_est, ok) ← EvalDelta(M_yes, M_no, Q_rep, M, G_t)
10:     if not ok or (ΔS_est / c_i) ≤ η * λ_k then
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
25: RecordSchedTime(Now() - t0)                            // S5：显式记录同步调度耗时
26: if ok and ΔS > 0 and UsedBudget(M_yes) ≤ B_k then
27:     M[pool_k] ← M_yes; UpdateDependencyIndex(pool_k, M_yes); return True
28: ApplyDeadClean(M, pool_k, E_dead); return False
```

#### Algorithm 3：`LyapunovMaintenance`（三态重检 + 固定代表去重 + 净空间预判 + 实际硬上限结算）
```text
Algorithm 3: LyapunovMaintenance(u_t, M, B_resp, λ_resp, Q_bg, V, B_bar_bg, B_max, Q_rep, G_t)
1:  ApplyUpdate(G_t, u_t); v_map ← CaptureRelevantVersions(G_t, u_t)
2:  A ← SafeDomainOrFullResp(M.resp, u_t)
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
13: // 阶段 2：语义簇固定代表去重 + 净空间成本预扣 + Lyapunov 预算贪心启发式
14: μ_bg ← Q_bg / V; selected ← []
15: (reps, non_reps) ← SelectClusterRepresentatives(A_aff)   // 每簇仅选 1 条代表承接首次加速收益
16: for each i ∈ non_reps do DropInvalid(M.resp, i)
17: for each (i, new_topk, diff_ev) ∈ reps do
18:     G_i ← EstimateFirstHitPoissonGain(i, Q_rep, H, G_t)
19:     Δc_i ← max(EstNewSize(i) - c_i, 0)                 // 同尺寸替换净增空间为 0
20:     G_net ← { a: G_i[a] - (0 if a == 0 else λ_resp * Δc_i) for a in {0, 1, 2} }
21:     cand_actions ← PruneDominatedActions({0, 1, 2}, G_net, C_i)
22:     a_star ← argmax_{a ∈ cand_actions} (G_net[a] - μ_bg * C_i[a])
23:     if a_star == 0 or G_net[a_star] ≤ 0 then DropInvalid(M.resp, i)
24:     else
25:         score ← (G_net[a_star] - μ_bg * C_i[a_star]) / C_i[a_star]
26:         selected.append((score, i, a_star, new_topk, diff_ev))
27:
28: // 带 B_max 实际硬上限的降序贪心截断与预占（S3）
29: SortDescByScore(selected); round_rem_cap[u_t.id] ← B_max
30: for each (score, i, a_star, new_topk, diff_ev) in selected do
31:     if C_i[a_star] ≤ round_rem_cap[u_t.id] then
32:         round_rem_cap[u_t.id] ← round_rem_cap[u_t.id] - C_i[a_star]
33:         ScheduleEvent(REPAIR_START, t_now, payload=(u_t.id, i, a_star, C_i[a_star], new_topk, diff_ev, v_map))
34:     else DropInvalid(M.resp, i)
35:
36: // 阶段 3：REPAIR_DONE 确定性排序、回退前实额检查、版本提交与实耗结算（S3/S4）
37: OnEvent REPAIR_DONE(round_id, i, a, reserved_c, new_topk, diff_ev, v_map):
38:     req_items ← ExtractRequiredItemsFromQuery(i.query) // 必答项先从原请求提取，禁读金标
39:     avail_cap ← round_rem_cap[round_id] + reserved_c
40:     y_cand, ok, actual_cost ← RunRepairAndDualVerifyWithCap(i, a, req_items, new_topk, avail_cap)
41:         // 局部改写未过双检时，仅当剩余实际额度足以覆盖回退重生成+二次双检才执行回退，否则中止返 ok=False
42:     round_rem_cap[round_id] ← max(0, avail_cap - actual_cost)
43:     RecordRoundActualCost(round_id, actual_cost)
44:     if not ok or RelevantVersionsChanged(G_t, v_map) then
45:         DropInvalid(M.resp, i)
46:     else
47:         new_entry ← BuildEntryWithClaimDeps(y_cand, new_topk, v_map)
48:         if not PrimalDualSetSchedule(resp, new_entry, forced_remove={i}, M, B_resp, λ_resp, Q_rep, G_t) then
49:             DropInvalid(M.resp, i)                     // S4：空间拒收时实现收益记 0，实耗已入账
50:     if AllScheduledRepairsFinished(round_id) then
51:         Q_bg ← max(0, Q_bg + TotalRoundActualCost(round_id) - B_bar_bg)
```

---

## 5. 八条不变量与最小原型实验矩阵（C1–C4）

### 5.1 八条不可违背的算法不变量
1. 准入收益与清完死条目的同条件 `M_no` 比较（`105/100/102` 反例）；
2. 单条请求完整路径净节省严格只计一次，且每条进入 $\mathcal{P}_q^{\mathrm{safe}}$ 的路径必为完整可执行路径；
3. 语义路径须通过 C1 同口径硬校验与门控（按门控期望收益入 MILP），错答快速路径不可拿正收益；
4. 同语义簇多个失效回答仅由 1 条固定代表承接首次加速收益，同尺寸替换净空间成本为 0；
5. 版本已变化的修复结果在 `REPAIR_DONE` 必须丢弃；任何回退重生成前须检实际硬上限 `round_rem_cap`，全部实耗（含丢弃与空间拒收）均结算入 $Q(t)$；
6. `JUDGE_DONE` 仅写反馈不触发准入，候选状态已变则丢弃标注；
7. `DualVerify` 必答项先从原请求提取，删掉难修主张必判失败；
8. 校准集、验证集与测试集严格分离；C3 所有对照共享同一冻结预热初始 `resp` 池。

### 5.2 最小原型实验矩阵（基于 `v0.3.0 / v0.7.0`）

| 实验 | 核心对照与必须覆盖的正/反例 | 必报指标与证据边界 |
| :--- | :--- | :--- |
| **C1（当前复用与风险门控）** | ① 兼容供体充足 vs. 供体不足退化场景；② 开关同簇借用与伪计数平滑；③ 固定阈值与逐条目门控基线 | 实际可借比例、门控导致的覆盖率下降、全流误复用率、复用中误用率、相对无缓存正确率变化、旁路判官成本 |
| **C2（路径估值 + MILP 参照）** | ① 受限路径族 **离线 `MILP-OPT` 参照** vs. 本文 **周期 LP `ΔS_est` 预筛 + 候选感知淘汰** vs. 池内独立估值 vs. LRU/LFU/GDSF；② 下游估值是否感知 `resp` 短路消融；③ 广义代价（$\gamma > 0$）敏感性；④ ≥1 个**选择翻转**、≥1 个**不翻转**、≥1 个 **`UNRESOLVABLE` 缺数**案例 | 路径覆盖率、**实测路径 vs. 估计路径占比与估计偏差（MAPE）**、MILP 变量/约束数与实际求解耗时、相对 `MILP-OPT` 比例、预筛误拒率、按路径差值分报的节省 LLM 调用次数/Token/API 次数、本地调度耗时、正确率 |
| **C3（更新维护与修复权衡）** | 共享同一冻结预热 `resp` 池：① 同触发时点配对：**局部修复 vs. 完整重生成**（局部占优 / 回退不占优 / 大范围直接重生成三例）；② **Lyapunov 预算贪心 vs. 小规模离线精确背包 vs. 静态单次预算 MCKP vs. 惰性按需**（基于 `v0.3.0` 真实 `A_aff` 重选代表事件）；③ 有限窗 $V$ 敏感性与非泊松到达稳健性；④ ≥1 个**同簇双失效去重 + 同尺寸替换**与 ≥1 个**修复成功但空间拒收**单测案例 | 须先补配对实测替换 `path_costs.csv` 第 196 行；分报文档级/主张级/回答级 `A_aff` 负荷、前台时延、后台总成本（含回退与沉没）、贪心差距、事实正确率与必答覆盖率 |
| **C4（整体组合端到端）** | ① 无缓存基线；② **强组合基线**（四类对象 + 同口径硬校验与风险门控 + 池内独立估值 + 失效按需生成）；③ 本文路线 B 完整方案；④ 关键组件消融（去路径耦合 / 去 LP 预筛 / 去主动修复） | 按每条请求完整路径只计一次总收益；联合报告前台净节省、P95、正确率、证据支持率、总费用（含后台与调度开销）、总节省 LLM 调用次数/Token/API 次数及 goodput |

---

## 6. 论文 §1.2–§1.4 逐节口径替换映射（原型完成后执行）

*(注：严禁在原型结果产出前大改正文；保护 §1.0、已封版 §1.1 及 `[1]–[35]` 原编号顺序。)*

| 论文原位置（`第一章_改后初稿_第二版.md`） | 原表述（旧口径） | v6.3 路线 B 替换表述（新口径） | 改写前必须拿到的实测证据 |
| :--- | :--- | :--- | :--- |
| **§1.2.1 对象价值建模** | `V_base` 与跨类综合评分 `V_final`；`act` 扇出、`plan` 完成率、`resp` 静态层 | 四类专属特征仅用于构造 9 类完整路径模板代价；取消跨类 `V_final`，以 **AND-OR 路径集合净节省**（含多步调用差值与广义代价扩展）为统一估值基础；静态层与扇出降为可选扩展 | C2 路径覆盖率、实测/估计占比与选择翻转案例 |
| **§1.3.1 有限容量调度** | 按条目 `V_final` 排序淘汰与静态层提升 | **周期 LP 对偶预筛（`ΔS_est` 与 $\lambda_k$）+ 同条件基准 `M_no` + 候选感知逐轮密度淘汰**；离线以 `MILP-OPT` 作受限路径族参照 | C2 相对 `MILP-OPT`、预筛误拒率与独立估值对比 |
| **§1.3.2 更新后维护** | 单次触发的启发式修复规则 | **三态重检 → 语义簇固定代表去重与净空间预判 → Lyapunov 预算内贪心启发式（实际硬上限 $B_{\max}$）→ 原请求必答 `DualVerify` → 版本条件提交** | C3 真实 `A_aff` 负荷、配对实测（替换代理行）与小规模背包对照 |
| **§1.4.4–§1.4.6 实验设计与结果** | 仅按条目评分对比，未区分旧 `v0.1.0` 与实测边界 | 对齐 `v0.3.0 / v0.7.0`，按 §5.2 矩阵呈现 C1–C4 正反例、质量—时延—模型/API 调用联合指标与消融结果 | C1–C4 全部跑通后的真实测试集日志 |

---

## 7. 立刻开工顺序（正式终止纸面循环）

1. **Step 1（极简原型 + 8 条不变量单测）**：在 `dataset-v0.3.0 / v0.7.0` 上实现 5 事件确定性队列、9 类完整路径模板、Alg.1–3、`scipy.optimize.milp / linprog` 与小规模精确背包对照，先输出真实 40 次更新的 `A_aff` 分布、路径覆盖率、实测/估计占比与 MILP 求解耗时；
2. **Step 2（补齐 C3 配对实测 + 跑通 C1–C4）**：替换 `path_costs.csv` 第 196 行代理，产出 C2 翻转/不翻转、C3 局部占优/回退不占优及空间拒收结算日志；
3. **Step 3（按真实数据一次性定稿论文 §1.2–§1.4）**：按真实跑分决定可选扩展去留，依 §6 映射表一次性同步改写论文正文。

---

## 8. 核心参考文献出处（经典奠基 + 2024–2026 最新前沿）

### 8.1 价值建模、智能体中间缓存与离线/在线调度（§1.2–§1.3.1）
1. **AND-OR 执行图物化视图选择（经典奠基）**：H. Mistry, P. Roy, S. Sudarshan, and K. Ramamritham, *"Materialized View Selection and Maintenance Using Multi-Query Optimization,"* ACM SIGMOD 2001. ([PDF](https://www.cse.iitb.ac.in/~sudarsha/Pubs-dir/viewmaint-sigmod01.pdf))
2. **智能体中间推理步骤缓存（2026）**：*"Caching Reasoning, Not Just Responses, in Agentic Systems,"* Jan 2026. ([arXiv:2601.16286](https://arxiv.org/html/2601.16286v1))
3. **面向智能体的语义计划多步调用代价建模（2026）**：*"VexDB: An Agent-ready Cross-platform Multi-modal Data System,"* VLDB 2026 Workshop (DATAI-ADS). ([PDF](https://vldb.org/2026/Workshops/VLDB-Workshops-2026/DATAI-ADS/ADS26_15.pdf))
4. **语义缓存离线优化与在线适应框架（2025）**：*"Semantic Caching for Low-Cost LLM Serving: From Offline Learning to Online Adaptation,"* Aug 2025. ([arXiv:2508.07675](https://arxiv.org/abs/2508.07675))
5. **异质代价缓存的精确离线最优参照（2026）**：*"Caching for Dollars, Not Hits: An Exact Offline Reference for Cloud..."* (Cost-FOO), Jun 2026. ([arXiv:2606.20539](https://arxiv.org/html/2606.20539v1))
6. **未知权重加权分页的在线原始-对偶框架（2024）**：*"Online Weighted Paging with Unknown Weights"* (extending Bansal, Buchbinder & Naor, JACM'12), Oct 2024. ([arXiv:2410.21266](https://arxiv.org/html/2410.21266v1))
7. **非次模互补反例与传统次模缓存对照**：K. Shanmugam et al., *FemtoCaching* ([arXiv:1109.4179](https://arxiv.org/html/1109.4179v4))；S. Ioannidis & E. Yeh, SIGMETRICS'16 ([arXiv:1604.03175](https://arxiv.org/abs/1604.03175))；W. Bai & J. Bilmes, ICML'18 ([PMLR v80](http://proceedings.mlr.press/v80/bai18a/bai18a.pdf))。

### 8.2 安全复用、风险门控与时效性校验（Alg.1 & §2.1）
8. **权限/证据/版本失效与安全条件缓存路由（2026）**：*"Safety-Conditioned Cache Routing for LLM Response Reuse,"* Nov 2026. ([arXiv:2611.10418](https://arxiv.org/html/2611.10418v1))
9. **智能体检索架构中的语义覆盖缺失与过时风险门控（2026）**：*"Rethinking Web Retrieval Infrastructure for LLM Agents,"* Oct 2026. ([arXiv:2609.22486](https://arxiv.org/html/2609.22486v2))
10. **智能体 Plan-Execute 流水线中的时序语义缓存（2026）**：*"Evaluating Temporal Semantic Caching and Workflow Optimization in Agentic Plan-Execute Pipelines,"* May 2026. ([arXiv:2605.20630](https://arxiv.org/html/2605.20630v1))
11. **语义缓存新型淘汰策略（2026）**：*"From Exact Hits to Close Enough: Semantic Caching for LLM...,"* Feb 2026. ([arXiv:2603.03301](https://arxiv.org/html/2603.03301v1))
12. **RAG 层次化中间结果缓存（2026）**：*"Predictive Hierarchical Cache for RAG Applications on Mobile Devices,"* Oct 2026. ([arXiv:2601.11553](https://arxiv.org/html/2601.11553v2))

### 8.3 更新维护与 Lyapunov 预算启发式调度（§1.3.2）
13. **李雅普诺夫虚拟队列与漂移加惩罚（经典奠基）**：M. J. Neely, *"Queue Stability and Probability 1 Convergence via Lyapunov Optimization"* / *Stochastic Network Optimization*. ([arXiv:1008.3519](https://arxiv.org/html/1008.3519v2))
14. **长周期预算约束下的 Lyapunov 联合更新调度（2026）**：*"LYRA: Label-Free Structural Synchronization and Resource Allocation,"* Aug 2026. ([arXiv:2608.07392](https://arxiv.org/html/2608.07392v1))
15. **面向下游任务效用而非盲目新鲜度的更新决策（2026）**：*"Update for Decisions, Not Freshness: Goal-Oriented Status Updating,"* Sep 2026. ([arXiv:2609.01082](https://arxiv.org/html/2609.01082v1))
16. **长周期预算约束下的 Lyapunov 主动缓存（2025）**：*"Value-based Proactive Caching for Sensing Data in Vehicular Networks,"* Feb 2025. ([arXiv:2408.05996](https://arxiv.org/html/2408.05996v2))
17. **LLM 推理中的 Lyapunov 自适应调度（2026）**：*"GELATO: Generative Entropy- and Lyapunov-based Adaptive Token...,"* May 2026. ([arXiv:2605.10124](https://arxiv.org/html/2605.10124v1))
18. **对比参照（Whittle 指数与智能体留存租买策略，2025–2026）**：P. Ciblat & G. Caire (2025, [HAL](https://hal.science/hal-05172774v1/document))；*"A Hit Rate Is a Retention Policy: Prefix-Cache Reuse in Agentic Systems"* (2026, [PDF](https://lifeofresearch.com/preprints/122/files/124/a-hit-rate-is-a-retention-policy.pdf))。
