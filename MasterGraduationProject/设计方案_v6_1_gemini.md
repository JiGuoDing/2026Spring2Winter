# 第一章异质缓存设计方案优化调整计划书（v6.1 封版 · AND-OR 路径 MILP 与双影子价格统一架构）

> **文档定位**：本计划书（`v6.1 封版`）确立了第一章算法的最终定型架构——**“双资源—双价格”统一在线调度框架**（空间影子价格 $\lambda_k$ + 算力影子价格 $Q(t)/V$）：
> 1. **§1.2–§1.3.1（保留并正名升级 MILP，精简在线对偶）**：将离线基准模型明确定位为 **AND-OR 执行图路径选择混合整数线性规划（Path-Selection MILP）**，论证互补依赖为何破坏传统次模假设；在线部分砍掉冗余的逐请求次梯度步长微调，只保留**“周期轻量 LP 松弛刷新四池空间影子价格 $\lambda_k$ + 预筛 + 同条件候选感知密度淘汰”**的直线闭环，免调步长超参且数值稳定；
> 2. **§1.3.2（以 Lyapunov 替代静态 MCKP）**：针对流式知识更新波及规模极度不均衡、跨更新预算强耦合的痛点，用**李雅普诺夫漂移加惩罚（Lyapunov Drift-plus-Penalty）与虚拟预算赤字队列 $Q(t)$** 替代静态单次背包 MCKP，将每轮更新维护解耦为 $O(|A_{\mathrm{aff}}|)$ 闭式逐项决策，静态 MCKP 降级为 C3 实验消融基线；
> 3. **工程与实验闭环全面继承**：完整保留 `v5`/`v6` 已收敛的**固定四类分池架构**、**无锁单线程简化异步离散事件时序合同**、**首版路径可计算性表**、**重检三态与原请求必答 `DualVerify`** 以及**校准/验证/测试三集分离原则**。
>
> **状态声明**：本文档为原型实现前的最终封版设计计划书；所有理论推导、数值推演与反例检查均基于纸面建模与 `dataset-v0.1.0` 已知统计特征，尚未运行完整原型代码或改写论文 §1.2–§1.4 正文。论文 §1.0（预留素材）、已封版的 §1.1 以及参考文献 `[1]–[35]` 编号顺序均保持不变。

---

## 0. 科研主线与贡献层级（防偏离红线）

> **核心科研主线（30 秒电梯陈述）**：流式智能体异质缓存本质上在管理**两种稀缺资源**——前台有限的**四类缓存空间**与更新后的**后台修复算力**。本文建立**“AND-OR 路径选择 MILP + 双影子价格（周期 LP 空间价格 $\lambda_k$ + Lyapunov 算力价格 $Q(t)/V$）”**统一框架：离线由 MILP 给出 `MILP-OPT` 理论上界，在线以空间价格 $\lambda_k$ 调度四类异质缓存集合、以算力价格 $Q(t)/V$ 跨更新弹性调度分级维护，在质量与风险约束下实现逼近离线最优的端到端净收益。

| 层级 | 模块内容 | 论文角色与明确边界 |
| :--- | :--- | :--- |
| **核心主贡献 1** | **AND-OR 执行图路径选择 MILP + 周期 LP 对偶空间定价（Primal-Dual）**（§1.2 + §1.3.1） | 精确刻画路径互斥（OR 短路）与多对象互补（AND 依赖），打破传统次模假设；离线求 `MILP-OPT` 上界，在线周期解 LP 刷新空间影子价格 $\lambda_k$，驱动预筛与同条件候选感知淘汰 |
| **核心主贡献 2** | **基于 Lyapunov 漂移加惩罚的跨更新分级维护 + 在线必答双检与版本条件提交**（§1.3.2） | 用虚拟算力赤字队列 $Q(t)$ 解决跨更新突发负载的长周期预算耦合，以 $O(\lvert A_{\mathrm{aff}}\rvert)$ 闭式规则决策 `{按需, 局部修复, 全量重算}`，自带 $[O(1/V), O(V)]$ 理论权衡保证 |
| **核心支撑机制** | **四类对象专属特征建模 + 版本感知簇内反馈借用风险门控**（§1.2） | 为路径代价模型提供四类异质对象的差异化参数估计，支撑语义回答稀疏反馈下的可控风险复用 |
| **架构与工程边界** | **固定四类分池**（不跨类硬换算配额）；**单线程简化异步离散事件队列**（拒绝 MVCC 多版本并发锁） | 严守“流式智能体异质缓存算法”科研主线，不滑向分布式数据库并发内核说明书 |
| **可选扩展** | `resp` 静态层双层提升、`act` 扇出排序特征、广义时延—费用加权、伪计数平滑 | 明确归为消融或扩展，不作为首版核心理论主张 |

---

## 1. 数学模型一：AND-OR 路径选择 MILP 与周期 LP 对偶空间定价（§1.2–§1.3.1）

### 1.1 理论选型论证：为何保留 MILP 并正名为 AND-OR 路径缓存？

流式智能体异质缓存包含三个刚性数学结构：① **路径互斥（OR 节点）**：同一请求只能沿一条完整路径执行（例如命中 `resp` 将直接短路下游的 `rag`/`act`/`plan`）；② **多对象互补（AND 节点）**：一条中间缓存复用路径往往要求多个缓存条目同时存在且版本有效（例如 RAG 多证据块协同或 `plan` + `act` 联合命中）；③ **离散不可分与四池独立预算**：文本/计划对象无法像流媒体那样做分数级纠删码切分，且四池容量 $B_k$ 相互独立。

下表对比了缓存与数据库优化领域的 5 类代表性方法，阐明为何必须保留 MILP 并将其正名为 **AND-OR 执行图路径选择 MILP**：

| 候选算法族 | 代表性权威文献 | 核心数学假设与优势 | 在本课题中的结构性失配与局限 | 选型决策 |
| :--- | :--- | :--- | :--- | :--- |
| **次模最大化 + 连续贪心 / Pipage 取整** | Shanmugam et al., *FemtoCaching* ([arXiv:1109.4179](https://arxiv.org/html/1109.4179v4))；Ioannidis & Yeh, SIGMETRICS'16 ([arXiv:1604.03175](https://arxiv.org/abs/1604.03175)) | 假设目标函数单调次模（边际收益递减），离线可得 $(1-1/e)$ 常数近似比 | **互补依赖直接破坏次模性**：多块证据缺一不可时呈现**超模跳变**（见下文反例），次模近似保证完全失效 | **不替代**（将“非次模性证明”写入 §1.2 作为引入 MILP 的核心动机） |
| **次模+超模（BP 函数）最大化** | Bai & Bilmes, ICML'18 ([PMLR v80](http://proceedings.mlr.press/v80/bai18a/bai18a.pdf)) | 允许目标分解为次模函数加超模函数之和 | 该文献已证明一般 BP 最大化在多项式时间内**不存在任何正的常数近似比**，且难以直接嵌入路径互斥与多池背包约束 | **不替代** |
| **在线凸优化（OCO / FTRL / 镜像下降）** | Paschos et al., INFOCOM'19 ([arXiv:2001.06351](https://arxiv.org/html/2001.06351v1))；Li et al., SIGMETRICS'22 ([PDF](https://ece.northeastern.edu/fac-ece/ioannidis/static/pdf/2022/C_Li_Online_Cache_Sigmetrics_2022.pdf)) | 对非平稳/对抗请求流具有 $O(\sqrt{T})$ 无悔（No-Regret）理论保证 | 原问题直接操作连续分数变量 $x_i \in [0,1]$，离散对象落地需随机取整，在互补路径下会引发高频换入换出抖动 | **不替代**（写入相关工作对比连续分数缓存与离散路径缓存） |
| **最小费用流（FOO / Cost-FOO）** | Berger et al., SIGMETRICS'18 ([arXiv:1711.03709](https://arxiv.org/abs/1711.03709))；Cost-FOO ([arXiv:2606.20539](https://arxiv.org/html/2606.20539v1)) | 变长、异质缺失代价单类对象缓存的最紧离线时序界（误差仅 0.3%–4%） | 依赖单对象沿时间轴的区间流结构，**无法表达跨类型路径短路与单路径多对象联合命中** | **不替代**（写入相关工作，对比单对象 FOO 与多阶段路径 MILP 的边界） |
| **AND-OR DAG 物化视图选择** | Mistry et al., SIGMOD'01 ([PDF](https://www.cse.iitb.ac.in/~sudarsha/Pubs-dir/viewmaint-sigmod01.pdf)) | 数据库领域经典范式，精准刻画“多候选执行计划（OR）+ 共享中间依赖（AND）” | 经典算法以贪心启发式为主，缺乏精确离线最优界与在线对偶定价 | **理论正名融合**：将 MILP 严格锚定为 **AND-OR 执行图路径缓存问题** |

**【实例证明：为何多对象互补性破坏次模性？】**
设某请求 $q$ 的无缓存耗时 $T_0(q) = 2000\text{ ms}$，若 `rag` 池同时缓存证据块 $A$ 与 $B$，则可免除检索与重排，走复用路径 $p_{AB}$ 耗时 $1200\text{ ms}$（净节省 $\Delta T = 800\text{ ms}$）；若只缓存其中任意一块，仍需触发完整检索，净节省为 $0\text{ ms}$。此时缓存集合函数 $f(S)$ 满足：
$$
f(\{B\} \mid \emptyset) = f(\{B\}) - f(\emptyset) = 0\text{ ms} \;<\; f(\{B\} \mid \{A\}) = f(\{A, B\}) - f(\{A\}) = 800\text{ ms}
$$
这直接违背了次模函数定义 $f(\{B\} \mid \emptyset) \ge f(\{B\} \mid \{A\})$。因此，直接套用 FemtoCaching 或 Ioannidis–Yeh 的次模连续贪心在数学上不成立，而 MILP 仅需两条线性不等式 $y_{q, p_{AB}} \le x_A,\; y_{q, p_{AB}} \le x_B$ 即可精确刻画这种互补关系。

### 1.2 AND-OR 路径选择 MILP 形式化定义

给定冻结的当前已知版本图 $\mathcal{G}_t$、固定在线复用规则 $\pi$、滑动代表性请求窗口 $Q_{\mathrm{rep}}$（权重 $w_q(H)$ 表示未来规划窗 $H$ 内该代表请求的预计到达量，同簇预计量按代表样本均分），以及四类候选缓存条目全集 $\mathcal{I} = \bigcup_{k \in \{\mathrm{resp},\mathrm{rag},\mathrm{act},\mathrm{plan}\}} \mathcal{I}_k$。

对每个请求 $q \in Q_{\mathrm{rep}}$，构建其 **AND-OR 执行子图**：
* **OR 分支集合** $\mathcal{P}_q$：请求 $q$ 的全部可行执行路径（包含无缓存路径 $p_0$、精确/语义 `resp` 短路路径、中间缓存组合路径等），每条路径 $p \in \mathcal{P}_q$ 的前台时延净节省为 $\Delta T_{q,p} = T_0(q) - T(q, p)$（由只读 `EvalPath` 计算，其中 $\Delta T_{q, p_0} = 0$）；
* **AND 依赖集合** $\mathrm{Req}(p) \subseteq \mathcal{I}$：激活路径 $p$ 必须同时驻留且有效的缓存条目集合（$\mathrm{Req}(p_0) = \emptyset$）。

**决策变量**：
* $x_i \in \{0, 1\},\; \forall i \in \mathcal{I}$：条目 $i$ 是否保留在其所属子池中；
* $y_{q, p} \in \{0, 1\},\; \forall q \in Q_{\mathrm{rep}},\; \forall p \in \mathcal{P}_q$：请求 $q$ 是否选择执行路径 $p$。

**目标函数与约束**：
$$
\max_{x, y} \; \sum_{q \in Q_{\mathrm{rep}}} w_q(H) \sum_{p \in \mathcal{P}_q} y_{q, p}\,\Delta T_{q, p}
$$
$$
\begin{aligned}
\text{s.t.}\quad & \text{(C1) OR-路径互斥约束（根除跨池重复计费）：} && \sum_{p \in \mathcal{P}_q} y_{q, p} = 1, && \forall q \in Q_{\mathrm{rep}} \\
& \text{(C2) AND-依赖互补约束（线性化组合命中与短路）：} && y_{q, p} \le x_i, && \forall q \in Q_{\mathrm{rep}},\;\forall p \in \mathcal{P}_q,\;\forall i \in \mathrm{Req}(p) \\
& \text{(C3) 四类固定子池活跃逻辑容量约束：} && \sum_{i \in \mathcal{I}_k} c_i\,x_i \le B_k, && \forall k \in \{\mathrm{resp},\mathrm{rag},\mathrm{act},\mathrm{plan}\} \\
& \text{(C4) 联合经验风险预算（可选扩展约束）：} && \sum_{q \in Q_{\mathrm{rep}}} w_q(H)\sum_{p \in \mathcal{P}_q^{\mathrm{sem}}} y_{q, p}\,\tilde{p}_{q, p} \le \delta \sum_{q \in Q_{\mathrm{rep}}} w_q(H)
\end{aligned}
$$

**核心理论性质（用于 §1.2 理论分析）**：
1. **NP-hard 性证明**：当每个请求仅有一条单条目缓存路径（$|\mathrm{Req}(p)| = 1$）且各路径所需条目两两不相交时，(C1)–(C3) 精确规约为经典 **0–1 背包问题**，故一般 AND-OR 路径选择问题为 NP-hard。
2. **自然消除跨类重复计费与短路残余需求耦合**：若某请求同时存在 `resp` 路径 $p_{\mathrm{resp}}$（省 $1800\text{ ms}$）与中间路径 $p_{\mathrm{mid}}$（依赖 `rag` 块 $r_1$ 与 `plan` 模板 $t_1$，省 $900\text{ ms}$），约束 (C1) 强制 $y_{q, p_{\mathrm{resp}}} + y_{q, p_{\mathrm{mid}}} + y_{q, p_0} = 1$。一旦 $x_{\mathrm{resp}} = 1$ 使 $y_{q, p_{\mathrm{resp}}} = 1$，则 $y_{q, p_{\mathrm{mid}}}$ 自动被迫为 $0$——$r_1$ 与 $t_1$ 不会再从该请求上虚增任何重复收益，残余需求耦合由数学约束自动完成。
3. **离线理论上界（`MILP-OPT`）**：在 `dataset-v0.1.0` 的窗口规模（数百代表请求、千级候选条目）下，调用开源 HiGHS 求解器（`scipy.optimize.milp`）可在毫秒至秒级求得精确整数解，为 C2 实验提供权威的离线最优参照。

**【数值推演实例：MILP 如何避免重复计费并选出互补组合？】**
考虑两个代表请求 $q_1$（预计量 $w_1 = 5$）和 $q_2$（预计量 $w_2 = 5$），其中：
* $q_1$ 可走 `resp` 路径 $p_{1,\mathrm{resp}}$（需 $x_{r_1}$，省 $1800\text{ ms}$），或走中间路径 $p_{1,\mathrm{mid}}$（需 `rag` 块 $x_{g_1}$ 与 `act` 结果 $x_{a_1}$，省 $900\text{ ms}$）；
* $q_2$ 无 `resp` 命中，但可走中间路径 $p_{2,\mathrm{mid}}$（需 `rag` 块 $x_{g_1}$ 与 $x_{g_2}$，省 $1000\text{ ms}$）。

若 `rag` 池容量仅够放 2 块（$B_{\mathrm{rag}} = 2$），而此前已有独立热度很高的旧块 $g_{\mathrm{old}}$（单独省 $300\text{ ms} \times 4 = 1200\text{ ms}$）：
* **独立单条目估值**会认为单独保留 $g_1$ 或 $g_2$ 收益为 0（因为互补未凑齐），从而错误保留 $g_{\mathrm{old}}$；
* **未感知短路的估值**会把 $q_1$ 的 $900 \times 5 = 4500\text{ ms}$ 重复记在 $g_1$ 头上，即使 $r_1$ 已经短路了 $q_1$；
* **AND-OR 路径 MILP** 自动令 $y_{q_1, p_{1,\mathrm{resp}}} = 1$（$q_1$ 收益 $9000\text{ ms}$，残余中间需求为 0），同时在 `rag` 池中联合选入 $(g_1, g_2)$ 激活 $y_{q_2, p_{2,\mathrm{mid}}} = 1$（收益 $5000\text{ ms} > 1200\text{ ms}$），总收益严格达到最优 $14000\text{ ms}$。

### 1.3 周期 LP 对偶空间定价（Primal-Dual，精简无步长超参版）

线上请求逐条到达时无法实时求解 MILP。参考加权分页的原始-对偶在线框架（Bansal, Buchbinder & Naor, JACM'12；见 [arXiv:2410.21266](https://arxiv.org/html/2410.21266v1)），我们对上述 MILP 做 **LP 松弛**（$x_i, y_{q,p} \in [0, 1]$）并对四类子池容量约束 (C3) 引入**拉格朗日对偶乘子（空间影子价格 $\lambda_k \ge 0$）**：

$$
\mathcal{L}(x, y, \boldsymbol{\lambda}) = \sum_{q \in Q_{\mathrm{rep}}} w_q(H) \sum_{p \in \mathcal{P}_q} y_{q, p}\,\Delta T_{q, p} + \sum_{k \in \{\mathrm{resp},\mathrm{rag},\mathrm{act},\mathrm{plan}\}} \lambda_k \left(B_k - \sum_{i \in \mathcal{I}_k} c_i\,x_i\right)
$$

* **空间影子价格 $\lambda_k$ 的物理与经济学含义**：$\lambda_k$ 表示子池 $k$ 每单位活跃逻辑容量的**边际机会成本（单位：ms / 逻辑单位）**。池内竞争越激烈，$\lambda_k$ 越高；池子未满时，由互补松弛条件 $\lambda_k(B_k - \sum c_i x_i) = 0$ 得 $\lambda_k = 0$。
* **直线型在线调度机制（免调步长超参、职责干净）**：
  1. **后台周期 LP 松弛刷新 $\lambda_k$**：后台每 $W_{\mathrm{lp}}$ 条请求（如 100–200 条）或大更新事件结束后，在当前滑动窗口 $Q_{\mathrm{rep}}$ 上调用一次 `scipy.optimize.linprog`（HiGHS 毫秒级求解），直接读取 4 个容量约束的对偶影子价格 $\lambda_k$。**刻意不引入逐请求次梯度步长微调**，避免 4 个步长超参 $\alpha_k$ 在 3,000 条非平稳流上引发数值震荡；
  2. **前台确定性预筛 + 同条件候选感知淘汰（Alg.2）**：新候选 $i \in \mathcal{I}_k$ 到达且池满时，先以空间价格门槛 $\Delta S_{\mathrm{upper}}(i) / c_i > \eta\,\lambda_k$ 做快速预筛（剔除明显低于全局门槛的噪声条目）；通过预筛后，在**同条件基准 `M_no`**（清完已确认死条目 `E_dead`）上执行**候选感知逐轮密度淘汰**（保护新候选 $i$，彻底解决 `18→19` 直接替代反例），最终以严格净收益 $\Delta S(M_{\mathrm{yes}}, M_{\mathrm{no}}) > 0$ 拍板提交。该结构符合学习增强在线缓存的“全局指导 + 稳健护栏”范式（Lykouris & Vassilvitskii; [DROPS 2020](https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.APPROX/RANDOM.2020.60)）：即使 $\lambda_k$ 在两次刷新间存在轻微滞后，最终 `EvalDelta > 0` 护栏仍保证单步替换绝不劣化集合收益。

### 1.4 四类子池专属特征建模与正文口径统一

统一论文 §1.2.1 与本计划书口径：**四类对象专属特征仅用于构造路径代价估计与初筛，池内最终准入/淘汰严格由路径选择 MILP 的对偶与集合边际决定**（不再声称存在跨类打分总表 `V_final`）：
1. **`resp`（回答池）**：在线分簇并均分簇权重；若路径分布与前台成本均未变则边际增量为 0（注：不同请求的正负时差抵消亦可能使总差为 0）。
2. **`rag`（检索证据池）**：冻结当前 $\mathcal{G}_t$，首版在可验证前提（同查询/同检索配置/同索引版本）下区分免检索 / 补检 / 全检，绝不先完整检索确认覆盖再将其算作节省。
3. **`plan`（规划模板池）**：严格拆分为互斥三分支（未进入执行 / 进入顺利完成 / 进入返工或超时），使用相对正常路径的有符号时差，$q_i$ 分母严格为进入执行次数；无返工但答错单独计入质量指标。
4. **`act`（工具结果池）**：限定只读调用，区分固定快照与最新状态调用；扇出 $d_i$ 仅作待验需求/排序特征，不乘进毫秒收益。

---

## 2. 数学模型二：基于李雅普诺夫漂移加惩罚（Lyapunov Drift-plus-Penalty）的跨更新分级维护（§1.3.2）

### 2.1 为何用 Lyapunov 替代静态 MCKP？

`v6` 原方案将每次知识更新后的维护建模为单次静态多选背包（MCKP），但在流式智能体真实负载下存在一个**根本性结构错配**：
* **真实数据集实证（`dataset-v0.1.0`）**：在 18 小时共 40 次更新事件（`update_events.jsonl`）中，波及规模极度不均衡——`u0023` 单次波及 **602 条**文档级请求、`u0019` 波及 **68 条**（含 32 条事后请求），而 6 次 `codebook_revision` 更新波及 **0 条**。
* **静态 MCKP 的硬伤**：如果为每次更新分配固定单次预算 $B_{\mathrm{bg}}$，必然导致“闲时预算闲置浪费、忙时（如 `u0023`）预算骤然见底而被迫放弃高价值热条目修复”。

下表对比了面向动态更新维护的 4 类代表性算法：

| 候选算法 | 代表性权威文献 | 核心机制 | 相对静态 MCKP 的优势与适配度 | 选型决策 |
| :--- | :--- | :--- | :--- | :--- |
| **李雅普诺夫漂移加惩罚（Lyapunov Drift-plus-Penalty）** | Neely ([arXiv:1008.3519](https://arxiv.org/html/1008.3519v2))；车联网主动缓存 ([arXiv:2408.05996](https://arxiv.org/html/2408.05996v2))；动态陈旧度控制 ([PDF](https://qianpiao.github.io/files/Dynamic_Staleness_Control_for_Asynchronous_Federated_Learning_in_Decentralized_Topology.pdf)) | 构造虚拟预算赤字队列 $Q(t)$，每轮最小化漂移加惩罚上界 | **全面占优**：① 原生解决跨更新事件的长期平均预算约束，自动削峰填谷；② 天然支持三元动作与异质 Token 代价；③ 将每轮组合优化**解耦为 $O(\lvert A_{\mathrm{aff}}\rvert)$ 闭式逐项决策**（仅约 15 行代码，无需求解器）；④ 自带 $[O(1/V), O(V)]$ 理论权衡定理；⑤ 与 §1.3.1 形成双影子价格大一统 | **正式采纳（替代静态 MCKP）** |
| **静态多选背包（MCKP）** | Kellerer et al., *Knapsack Problems*（`v6` 原方案） | 每次更新孤立求解单次预算 $B_{\mathrm{bg}}$ 下的 0–1 整数规划 | 无法跨更新事件平滑预算；面对 `u0023` 等突发更新缺乏弹性 | **降级为 C3 实验消融基线**（证明跨更新弹性调度的净收益） |
| **躁动多臂老虎机与 Whittle 指数（RMAB）** | Avrachenkov & Borkar ([arXiv:1503.08558](https://arxiv.org/abs/1503.08558))；Ciblat & Caire, 2025 ([HAL](https://hal.science/hal-05172774v1/document)) | 面向信息年龄（AoI）周期性挑选 Top-$K$ 臂主动刷新 | **结构错配**：标准 Whittle 指数假设**二元动作（刷新/等待）+ 同质单步代价 + 周期盲拉**；本课题为**事件驱动 + 三元动作 + 异质代价**，难以证明 Indexability | **不采纳** |
| **在线租买 / 滑雪租借（Ski-Rental）** | Agent 前缀留存策略 ([PDF](https://lifeofresearch.com/preprints/122/files/124/a-hit-rate-is-a-retention-policy.pdf))；Greyhound, USENIX ATC'25 ([PDF](https://www.usenix.org/system/files/atc25-wu-tianyuan.pdf)) | 单条目权衡“立刻买断修复”与“按需租用重算”的盈亏平衡点 | 仅解决**单条目无共享预算约束**的独立决策，无法在 `u0023` 同时波及数百条目时分配共享后台算力 | **不单独替代**（仅用于理解单条目按需阈值直觉） |

### 2.2 跨更新长期随机优化建模与虚拟预算赤字队列

将更新事件流记为离散轮次 $t = 1, 2, \dots, T_{\mathrm{upd}}$。在第 $t$ 次更新事件 $u_t$ 到达并经确定性重检三态判定后，得到确认失效的回答集合 $A_{\mathrm{aff}}(t)$。对每个 $i \in A_{\mathrm{aff}}(t)$，系统从 **3 个互斥维护动作**中择一执行（$z_{i, a}(t) \in \{0, 1\},\; \sum_{a=0}^2 z_{i, a}(t) = 1$）：
* $a = 0$：**留待按需（On-Demand）**——立即释放失效占位，后台代价 $C_{i,0} = 0$，相对按需基线的前台预期增量收益 $G_{i,0}(t) = 0$；
* $a = 1$：**主动局部修复（Local Repair）**——包含改写、在线双检及失败回退重生成与二次核验的期望后台成本：
  $$
  C_{i, 1} = C_{\mathrm{revise}}(i) + C_{\mathrm{verify}}(i) + \hat{p}_{\mathrm{fb}}(i)\bigl(C_{\mathrm{regen}}^{\mathrm{fail}}(i) + C_{\mathrm{verify}}(i)\bigr)
  $$
  （共同重检成本不重复计入，失败重生成成本从失败子集口径标定），预期前台时延节省记为 $G_{i, 1}(t)$（仅计缩短首次相容请求关键路径的预期收益）；
* $a = 2$：**主动完整重生成（Full Regen）**——期望后台成本 $C_{i, 2} = C_{\mathrm{regen}}(i) + C_{\mathrm{verify}}(i)$，预期前台时延节省记为 $G_{i, 2}(t)$。

**长期随机优化目标**（在满足长期平均后台维护预算速率 $\bar{B}_{\mathrm{bg}}$ 与单次突发硬上限 $B_{\max}$ 的前提下，最大化跨更新总前台预期收益）：
$$
\max_{\{z(t)\}} \; \lim_{T \to \infty} \frac{1}{T} \sum_{t=1}^{T} \mathbb{E}\!\left[\sum_{i \in A_{\mathrm{aff}}(t)} \sum_{a=0}^{2} G_{i, a}(t)\,z_{i, a}(t)\right]
$$
$$
\text{s.t.}\quad \lim_{T \to \infty} \frac{1}{T} \sum_{t=1}^{T} \mathbb{E}\!\left[\sum_{i \in A_{\mathrm{aff}}(t)} \sum_{a=0}^{2} C_{i, a}\,z_{i, a}(t)\right] \le \bar{B}_{\mathrm{bg}}, \qquad \sum_{i \in A_{\mathrm{aff}}(t)} \sum_{a=0}^{2} C_{i, a}\,z_{i, a}(t) \le B_{\max}\;(\forall t)
$$

**构造后台算力虚拟赤字队列（Virtual Budget-Deficit Queue）** $Q(t)$（初始 $Q(1) = 0$）：
$$
Q(t+1) = \max\!\left(Q(t) + C_{\mathrm{actual}}(t) - \bar{B}_{\mathrm{bg}},\; 0\right)
$$
其中 $C_{\mathrm{actual}}(t)$ 是第 $t$ 轮更新实际消耗的后台总成本（含局部修复、双检与所有实际触发的回退重生成及二次核验费用）。由随机网络优化理论（Neely, [arXiv:1008.3519](https://arxiv.org/html/1008.3519v2)），只要虚拟队列 $Q(t)$ 满足均率稳定（$\lim_{T\to\infty}\mathbb{E}[Q(T)]/T = 0$），长期平均预算约束即必然严格成立。

### 2.3 漂移加惩罚推导、闭式 $O(|A_{\mathrm{aff}}|)$ 决策与理论保证

定义二次李雅普诺夫函数 $L(Q(t)) = \frac{1}{2} Q(t)^2$ 及其单步条件漂移 $\Delta(Q(t)) = \mathbb{E}[L(Q(t+1)) - L(Q(t)) \mid Q(t)]$。利用不等式 $[\max(Q + C - \bar{B}, 0)]^2 \le Q^2 + (C - \bar{B})^2 + 2Q(C - \bar{B})$，引入非负权衡控制参数 $V > 0$，构造漂移加惩罚（Drift-plus-Penalty）上界：
$$
\Delta(Q(t)) - V \cdot \mathbb{E}\!\left[\sum_{i \in A_{\mathrm{aff}}(t)} \sum_{a=0}^{2} G_{i, a}(t)\,z_{i, a}(t) \;\middle|\; Q(t)\right]
\le D_{\max} - Q(t)\,\bar{B}_{\mathrm{bg}} - \mathbb{E}\!\left[\sum_{i \in A_{\mathrm{aff}}(t)} \sum_{a=0}^{2} \Bigl(V \cdot G_{i, a}(t) - Q(t) \cdot C_{i, a}\Bigr) z_{i, a}(t) \;\middle|\; Q(t)\right]
$$
其中 $D_{\max} = \frac{1}{2}\max(B_{\max}^2, \bar{B}_{\mathrm{bg}}^2)$ 为常数上界。

**最小化上述上界直接导出极简的在线闭式最优决策规则**：
1. **LP-支配预剪枝**：若某条目 $i$ 满足 $C_{i,1} \ge C_{i,2}$ 且 $G_{i,1}(t) \le G_{i,2}(t)$，则局部修复被完整重生成严格支配，直接剔除动作 $a=1$；
2. **闭式逐项最优选择（无需背包求解器，复杂度 $O(|A_{\mathrm{aff}}(t)|)$）**：对每个受影响条目 $i \in A_{\mathrm{aff}}(t)$ 独立选择：
   $$
   a_i^*(t) = \arg\max_{a \in \{0, 1, 2\}} \Bigl(V \cdot G_{i, a}(t) - Q(t) \cdot C_{i, a}\Bigr)
   \iff
   \arg\max_{a \in \{0, 1, 2\}} \Bigl(G_{i, a}(t) - \mu_{\mathrm{bg}}(t) \cdot C_{i, a}\Bigr),
   \quad \mu_{\mathrm{bg}}(t) \triangleq \frac{Q(t)}{V}
   $$
3. **突发安全护栏（Hard Burst Cap $B_{\max}$）**：若选中主动修复的总预计成本超过单轮突发硬上限 $B_{\max}$，则仅对已选中条目按 Lyapunov 净得分 $(V \cdot G_{i, a^*} - Q(t) \cdot C_{i, a^*}) / C_{i, a^*}$ 降序截断至 $B_{\max}$ 以内，其余条目退回 $a = 0$（按需）。

**核心理论定理（$[O(1/V), O(V)]$ 性能—预算积压权衡）**：
在常规有界二阶矩与 Slater 严格可行性条件下，Lyapunov 漂移加惩罚在线策略满足（Neely, [arXiv:1008.3519](https://arxiv.org/html/1008.3519v2)）：
$$
\bar{G}_{\mathrm{Lyap}} \ge \bar{G}_{\mathrm{OPT}} - \frac{D_{\max}}{V}, \qquad \bar{Q}_{\mathrm{Lyap}} \le \frac{D_{\max} + V \cdot G_{\max}}{\epsilon}
$$
* **物理含义**：增大 $V$ 可使长期平均前台收益以 $O(1/V)$ 速率任意逼近跨更新离线最优 $\bar{G}_{\mathrm{OPT}}$，代价仅是虚拟预算赤字队列的均值以 $O(V)$ 线性增长（即允许更大的短期弹性透支幅度）。这一解析定理可在 C3 实验中直接通过扫描 $V$ 画出“收益 vs. 预算波动”帕累托前沿加以实证验证。

**【数值推演实例：Lyapunov 如何优雅应对 `u0019` 与 `u0023` 的极端负载差异？】**
设每轮长期平均后台预算 $\bar{B}_{\mathrm{bg}} = 10$（单位：标准化算力点），控制参数 $V = 10$，突发硬上限 $B_{\max} = 50$：
* **场景 A（平稳期 / `u0019` 类似中等更新）**：此前经历数次 0 影响的 `codebook_revision`，队列已清空 $Q(t) = 2$，此时算力影子价格极低 $\mu_{\mathrm{bg}}(t) = Q(t)/V = 0.2$（ms/算力点）。对于一条中等热度失效回答 $i$，若局部修复收益 $G_{i,1} = 300\text{ ms}$、代价 $C_{i,1} = 1.5$，其净分 $300 - 0.2 \times 1.5 = +299.7 > 0$，**系统果断选择主动局部修复**；
* **场景 B（突发洪峰 / `u0023` 波及 602 条更新）**：大量高价值条目被修后，实际结算使 $Q(t)$ 迅速攀升至 $Q(t) = 120$，算力影子价格自动抬升至 $\mu_{\mathrm{bg}}(t) = 12.0$。此时：
  - 低热度条目（$G_{j,1} = 15\text{ ms}, C_{j,1} = 1.5$）净分 $15 - 12.0 \times 1.5 = -3 < 0$ $\rightarrow$ **自动退回 $a=0$（留待按需）**；
  - 极高热度条目（$G_{h,1} = 800\text{ ms}, C_{h,1} = 1.5$）净分 $800 - 12.0 \times 1.5 = +782 > 0$ $\rightarrow$ **依然优先获准局部修复**；
* **场景 C（峰后回落）**：后续平稳期无大修消耗，$Q(t)$ 每轮按 $-\bar{B}_{\mathrm{bg}}$ 自然回落至 0，全程无需人工硬拍每轮静态预算 $B_{\mathrm{bg}}$，实现跨 40 次更新的自适应削峰填谷。

### 2.4 全章数学大一统：空间与算力的双影子价格体系

将 §1.3.1 与 §1.3.2 并置观察，整章算法彻底收敛为一套高度对称、免调步长超参的**双资源—双影子价格（Dual Shadow-Price）在线控制架构**：

| 控制维度 | 对应章节 | 稀缺约束 | 影子价格变量 | 物理单位 | 刷新机制 | 闭式决策判据 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **空间维度（缓存准入与淘汰）** | §1.2 + §1.3.1 | 四类子池活跃容量 $B_k$ | **拉格朗日乘子 $\lambda_k$** | $\text{ms} / \text{逻辑单位}$ | 后台每 $W_{\mathrm{lp}}$ 条请求（或大更新后）解一次轻量 LP 松弛直接读取 | $\Delta S_{\mathrm{upper}} / c_i > \eta\,\lambda_k$ 快筛 + 同条件 `M_no` 候选感知淘汰验证 $\Delta S > 0$ |
| **算力维度（更新后分级维护）** | §1.3.2 | 跨更新长期平均后台算力 $\bar{B}_{\mathrm{bg}}$ | **归一化虚拟队列 $\mu_{\mathrm{bg}}(t) = Q(t)/V$** | $\text{ms} / \text{算力单位}$ | 每轮按实际结算成本 $C_{\mathrm{actual}}(t)$ 迭代 $Q(t+1)$ | $\arg\max_{a \in \{0,1,2\}}\bigl(G_{i,a}(t) - \frac{Q(t)}{V} C_{i,a}\bigr)$ |

---

## 3. 工程闭合合同（完整继承 Codex v5 四项 P0 修复）

### 3.1 简化异步离散事件时序合同（P0-2 · 无锁、无 MVCC）
系统采用单线程离散事件队列（Discrete-Event Simulation）统一所有时间点，彻底消除“顺序推进”与“修复期间收到新版本”的逻辑冲突：
* **五类离散事件**：`REQ_ARRIVE(t)`、`UPD_ARRIVE(t)`、`REPAIR_START(t)`、`REPAIR_DONE(t)`、`JUDGE_DONE(t)`，按时间戳 $t$ 严格升序弹出。
* **四条硬性可见性规则**：
  1. **不阻塞前台请求**：`REQ_ARRIVE(t)` 仅读取 $t$ 时刻已提交缓存状态与已知版本图 $\mathcal{G}_t$，绝不等待进行中的后台修复，也不读未提交结果；
  2. **原子暂停屏障**：`UPD_ARRIVE(t)` 弹出时同步推进版本图（用来源版本映射表 `v_map` 刻画多来源版本，不用单一无语义标量）并立即挂起待筛查回答的暂停标志；
  3. **版本条件提交与实耗结算**：`REPAIR_DONE(t_done)` 弹出时核对 `v_map` 是否仍与 $\mathcal{G}_{t_{\mathrm{done}}}$ 一致；若期间已弹出新更新，则丢弃旧修复结果不写回，但**实际消耗的修复与核验成本照常计入后台总成本并结算进虚拟队列 $Q(t)$**；
  4. **判官与准入时点**：异步判官通过 `JUDGE_DONE(t + d_judge)` 写回标注并触发准入，耗时不计前台、成本计后台；同步判官则计前台且不在后台重复扣除。

**交错时序推演样例**：

| 时刻 | 事件类型 | 系统动作与状态变化 | 成本与虚拟队列归属 |
| :--- | :--- | :--- | :--- |
| `0 ms` | `UPD_ARRIVE(u1)` | 更新文档 D1 至 `v2`，暂停受筛查回答 `r1`，经 Lyapunov 选中局部修复并安排 `REPAIR_START(r1, v2)` | 筛查计后台 |
| `5 ms` | `REQ_ARRIVE(q1)` | 命中 `r1` 但见暂停标志 $\rightarrow$ 不等待、直接走正常/中间缓存路径返回 `v2` 新答 | 前台计 `q1` 实际路径 |
| `20 ms` | `UPD_ARRIVE(u2)` | 更新文档 D1 至 `v3`，标记 `r1` 最新依赖版本为 `v3` | 筛查计后台 |
| `40 ms` | `REPAIR_DONE(r1, v2)` | 校验发现 `v3 ≠ v2` $\rightarrow$ **丢弃 `v2` 修复结果**，不写回缓存 | `v2` 实耗计后台沉没成本并记入 $Q(t)$ |

### 3.2 首版路径可计算性表（P0-1）

| 支持路径 | 触发条件 | 当时策略可见输入 | 成本来源 | 缺数 / 不可解处理 |
| :--- | :--- | :--- | :--- | :--- |
| `P_resp_exact` | 精确键命中、未暂停、过硬校验 | 规范化请求键、$\mathcal{G}_t$ | 本地检查配对标定（`path_costs.csv`） | 缺则返回 `UNRESOLVABLE` |
| `P_resp_sem` | 语义 Top-1 命中、过硬校验与风险门控 | 向量相似度、同簇/同桶兼容标注、$\mathcal{G}_t$ | 检索+校验标定；回退计入重算差 | 兼容样本数不足 $N_{\min}$ 时路径不可走 |
| `P_mid_cache` | `resp` 未用，至少一项 `plan`/`rag`/`act` 命中 | 残余需求、`rag`（首版限同查询/配置/索引版本）、`act` 签名、`plan` 模板 | 本地段标定 + 300 条模型阶段标定 | 某阶段无配对标定且无显式估计时返回 `UNRESOLVABLE` 跳过准入（绝不填 0） |
| `P_full_nocache` | 全部未命中或校验/门控未通过 | 请求自身、$\mathcal{G}_t$ | 300 条全链路标定（`real_calibration_300.csv`） | 按难度/阶段均值显式估计并标 `EXPLICIT_EST` |
| `P_repair` | 更新确认受影响且 Lyapunov 选中主动修 | 原问题、旧回答、新 Top-k 证据、当前 $Q(t)$ | **待补配对实测**（局部改写、双检、完整重生成、失败回退） | 未补实测前仅作敏感性分析，不作正式结论 |

### 3.3 重检三态与在线双检核验规范（P0-3）
* **重检三态**：确定性重检输出三态——① `UNCHANGED`（确认未变）恢复复用并刷新元数据；② `AFFECTED`（确认受影响）标记失效进入 Lyapunov 维护决策；③ `UNCERTAIN`（不能确认）保持暂停，不误删低热度条目且不标为“已确认答错”。对新增文档、修改旧 Top-k 外文档或索引切换，一律保守走安全域/完整重检，杜绝“新文档 D2 排第一但 D1 分数未变”的漏检。
* **在线可执行 `DualVerify`**：必答项**必须先从原请求显式要求的实体、字段与时间范围提取**（严禁从新版证据反推，严禁读取题库 `gold_fact_spans`）；再逐项核验：① 忠实性（修改与保留主张均有新版证据支持）；② 完整性（原请求必答项均被覆盖，若新版证据本身缺项须显式声明证据不足而非静默删掉）。在线核验器与离线正确性裁判严格解耦。

---

## 4. 封版后的三段统一伪代码（AND-OR 双影子价格架构）

### Algorithm 1：`OnlineReuse`（在线复用与版本感知风险门控）
```text
Algorithm 1: OnlineReuse(q, M, G_t, δ, ε, N_min, α_0, β_0, rng_q)
// 注：成对比较时按 (q_id, decision_point) 绑定确定性随机抽样，不共享漂移的全局 RNG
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
18:     ScheduleEvent(JUDGE_DONE, t_now + d_judge, payload=(q, Snapshot(c_sem), EvidenceAt(G_t)))
19: for each (pool_k, obj) in new_objs do
20:     PrimalDualSetSchedule(pool_k, obj, forced_remove=∅, M, B[pool_k], λ[pool_k], Q_rep, G_t)
21: return (y, trace)
```

### Algorithm 2：`PrimalDualSetSchedule`（周期 LP 空间价格 $\lambda_k$ 预筛 + 同条件基准 + 候选感知淘汰）
```text
Algorithm 2: PrimalDualSetSchedule(pool_k, i, forced_remove, M, B_k, λ_k, Q_rep, G_t)
// 后台每 W_lp 条请求（或大更新后）在 Q_rep 上解一次 AND-OR Path-Selection LP 松弛，直接刷新四池 λ_k（无步长超参）
1:  if c_i > B_k or not EntryAdmissible(i, G_t) then return False
2:  E_dead ← { j ∈ M[pool_k] : j.confirmed_dead }
3:  M_no ← M[pool_k] \ E_dead                              // 同条件不接纳基准
4:  M_yes ← (M_no \ forced_remove) ∪ { i }
5:
6:  // 1) 池满时以周期 LP 导出的空间影子价格 λ_k 做快速门槛预筛
7:  if UsedBudget(M_yes) > B_k and λ_k > 0 then
8:      (ΔS_upper, ok) ← EvalDelta(M_yes, M_no, Q_rep, M, G_t)
9:      if not ok or (ΔS_upper / c_i) ≤ η * λ_k then
10:         ApplyDeadClean(M, pool_k, E_dead); return False
11:
12: // 2) 候选感知逐轮密度淘汰（保护新候选 i，解决 18→19 直接替代反例）
13: while UsedBudget(M_yes) > B_k do
14:     best_j ← None; best_density ← +∞
15:     for each j ∈ M_yes \ { i } do
16:         (loss_j, ok) ← EvalDelta(M_yes, M_yes \ { j }, Q_rep, M, G_t)
17:         if not ok then ApplyDeadClean(M, pool_k, E_dead); return False
18:         if (loss_j / c_j) < best_density then
19:             best_density ← loss_j / c_j; best_j ← j
20:     M_yes ← M_yes \ { best_j }
21:
22: // 3) 同条件最终验证 ΔS > 0（解决 105/100/102 清理收益混算反例）
23: (ΔS, ok) ← EvalDelta(M_yes, M_no, Q_rep, M, G_t)
24: if ok and ΔS > 0 and UsedBudget(M_yes) ≤ B_k then
25:     M[pool_k] ← M_yes; UpdateDependencyIndex(pool_k, M_yes)
26:     return True
27: ApplyDeadClean(M, pool_k, E_dead); return False
```

### Algorithm 3：`LyapunovMaintenance`（三态重检 + 虚拟队列算力定价 $Q(t)/V$ + 双检与版本提交）
```text
Algorithm 3: LyapunovMaintenance(u_t, M, B_resp, Q_bg, V, B_bar_bg, B_max, Q_rep, G_t)
1:  ApplyUpdate(G_t, u_t); v_map ← CaptureRelevantVersions(G_t, u_t)
2:  A ← SafeDomainOrFullResp(M.resp, u_t)     // 新增/修改/索引变化保守覆盖，防 D2 排第一漏检
3:  SuspendReuse(A)
4:
5:  // 阶段 1：确定性重检三态判定（UNCHANGED / AFFECTED / UNCERTAIN）
6:  A_aff ← ∅
7:  for each i ∈ A do
8:      state, new_topk, diff_ev ← DeterministicReRetrieveTriState(i.query, G_t)
9:      if state == UNCHANGED then ResumeAndRefreshMeta(i, new_topk, G_t)
10:     else if state == UNCERTAIN then KeepSuspended(i)
11:     else MarkConfirmedInvalid(i); A_aff ← A_aff ∪ {(i, new_topk, diff_ev)}
12:
13: // 阶段 2：Lyapunov 漂移加惩罚闭式逐项决策（算力影子价格 μ_bg = Q_bg / V）
14: μ_bg ← Q_bg / V
15: selected ← []
16: for each (i, new_topk, diff_ev) ∈ A_aff do
17:     cand_actions ← PruneDominatedActions({0, 1, 2}, G_i, C_i)
18:     a_star ← argmax_{a ∈ cand_actions} (G_i[a] - μ_bg * C_i[a])
19:     if a_star == 0 then DropInvalid(M.resp, i)
20:     else
21:         score ← (G_i[a_star] - μ_bg * C_i[a_star]) / C_i[a_star]
22:         selected.append((score, i, a_star, new_topk, diff_ev))
23:
24: // 单轮突发硬上限 B_max 护栏（按 Lyapunov 净性价比降序截断）
25: SortDescByScore(selected); planned_cost ← 0; round_rem_cap ← B_max
26: for each (score, i, a_star, new_topk, diff_ev) in selected do
27:     if planned_cost + C_i[a_star] ≤ B_max then
28:         planned_cost ← planned_cost + C_i[a_star]
29:         ScheduleEvent(REPAIR_START, t_now, payload=(u_t.id, i, a_star, new_topk, diff_ev, v_map))
30:     else DropInvalid(M.resp, i)
31:
32: // 阶段 3：REPAIR_DONE 核验、回退硬上限检查、实耗记账与版本条件提交
33: OnEvent REPAIR_DONE(round_id, i, a, new_topk, diff_ev, v_map):
34:     req_items ← ExtractRequiredItemsFromQuery(i.query)       // 必答项先从原请求提取，禁读金标
35:     y_cand, ok, actual_cost ← RunRepairAndDualVerify(i, a, req_items, new_topk, round_rem_cap)
36:         // 局部修复未过 DualVerify 且 round_rem_cap 足够时回退完整重生成 + 二次 DualVerify 并扣减；
37:         // 突发额度不足或仍未通过则 ok = False
38:     RecordRoundActualCost(round_id, actual_cost)
39:     if not ok or RelevantVersionsChanged(G_t, v_map) then
40:         DropInvalid(M.resp, i)                               // 版本已变或核验失败：丢弃，实耗照常入账
41:     else
42:         new_entry ← BuildEntryWithClaimDeps(y_cand, new_topk, v_map)
43:         if not PrimalDualSetSchedule(resp, new_entry, forced_remove={i}, M, B_resp, λ[resp], Q_rep, G_t) then
44:             DropInvalid(M.resp, i)
45:     if AllScheduledRepairsFinished(round_id) then
46:         Q_bg ← max(0, Q_bg + TotalRoundActualCost(round_id) - B_bar_bg)  // 实耗结算更新虚拟队列
```

---

## 5. 核心不变量与最小原型实验矩阵（防循环论证）

### 5.1 八条不可违背的算法不变量
1. 准入收益必须与同样清完死条目的 `M_no` 比较，绝不把死条目清理收益算给候选（`105/100/102` 用例）；
2. 单条请求的完整路径净节省严格只计一次，不跨池重复相加；
3. 语义回答复用必须经过硬校验与经验风险门控，不将旁路样本错误率直接等同全流误用率；
4. 版本已变化的修复结果在 `REPAIR_DONE` 必须丢弃，绝不写回；
5. 局部修复失败回退完整重生成及二次核验前须检查并扣除本轮突发上限 `round_rem_cap`，且**全部实际消耗（含丢弃的沉没成本）必须据实结算进虚拟队列 $Q(t)$**；
6. 虚拟队列 $Q(t)$ 仅反映长期预算赤字，绝不反向篡改前台路径耗时口径；
7. `DualVerify` 必答项先从原请求提取，删掉难修主张必须判失败（“原问 A+B 只答 A”用例）；
8. 校准集（标定成本）、验证集（选参、定 $V$ 与刷新周期 $W_{\mathrm{lp}}$）与测试集（报告最终结果）严格分离。

### 5.2 最小原型实验矩阵（C1–C4，全面覆盖双影子价格与消融对比）

| 实验 | 必须覆盖的正/反例与核心对照 | 必报指标与证据边界 |
| :--- | :--- | :--- |
| **C1（当前复用与风险门控）** | ① 兼容供体充足 vs. 供体不足退化场景；② 开关同簇借用、开关伪计数平滑；③ 固定阈值与逐条目门控基线 | 实际可借比例、更新后恢复过程、全流误复用率、复用中误用率、相对无缓存正确率变化、旁路判官成本 |
| **C2（AND-OR MILP + 空间影子价格）** | ① **离线 `MILP-OPT` 理论上界** vs. 本文 **周期 LP Primal-Dual 在线算法** vs. 池内独立估值 vs. LRU/LFU/GDSF；② 下游估值是否感知 `resp` 短路消融；③ 至少 1 个**选择翻转**、1 个**不翻转**、1 个 **`UNRESOLVABLE` 缺数**案例 | 逼近 `MILP-OPT` 比例、明确各池 10%/25%/50% 分母、选择变化与净节省分开报、在线评分与 LP 刷新耗时计入总成本 |
| **C3（Lyapunov 跨更新维护 vs. 静态 MCKP）** | 三组配对对照：① 同一触发时点下**局部修复 vs. 完整重生成**（覆盖局部占优、回退不占优、大更新直接重生成三例）；② **本文 Lyapunov 虚拟队列 vs. 静态单次预算 MCKP vs. 离线跨更新全局最优 vs. 惰性按需**（重点剖析 `u0019` 与 `u0023`）；③ **参数 $V$ 敏感性扫描**（验证 $[O(1/V), O(V)]$ 权衡曲线） | 须先补配对实测（替换 `path_costs.csv` 第 196 行 `plan` P50 代理）；分报前台时延、后台总成本（含回退与沉没）、虚拟队列 $Q(t)$ 演化曲线、事实正确率与必答覆盖率 |
| **C4（整体组合端到端）** | 无缓存 vs. 强组合基线（四类对象 + 相同硬校验 + 独立估值 + 失效按需）vs. `v6`（MILP + 静态 MCKP）vs. `v6.1`（MILP + 双影子价格 Lyapunov） | 按每条请求完整路径只计一次总收益；分报前台净节省、P95、正确率、总费用（含后台）与 goodput（不解释为服务吞吐上限） |

---

## 6. 落地执行顺序与论文改写映射

1. **Step 1（搭建极简离散事件原型 + 跑通 8 条不变量单测）**：实现 5 事件异步队列、`EvalPath` 路径表、Alg.1–3（含 `scipy.optimize.milp` 离线 `MILP-OPT`、`scipy.optimize.linprog` 周期 LP 刷新、静态 MCKP 基线与 Lyapunov 虚拟队列维护），先确保全部 8 条不变量与反例单测全绿。
2. **Step 2（补齐 C3 局部改写/双检/回退配对实测并运行 C1–C4）**：替换 `path_costs.csv` 代理行，产出 `MILP-OPT` 逼近比、Lyapunov 相对静态 MCKP 在 `u0023` 突发更新下的削峰收益以及 $V$ 敏感性权衡曲线。
3. **Step 3（统一口径改写论文 §1.2–§1.4 正文）**：
   * 严守红线：不动已封版的 §1.1、不动 §1.0 预留素材、不打乱原 `[1]–[35]` 文献编号（新增文献顺延追加在末尾）；
   * §1.2 写入“AND-OR 执行图路径选择 MILP + 非次模性反例证明 + 四类对象特征建模”；
   * §1.3.1 写入“周期 LP 对偶空间影子价格 $\lambda_k$ 与同条件候选感知集合调度”；
   * §1.3.2 写入“Lyapunov 虚拟算力赤字队列 $Q(t)$ 与算力影子价格 $Q(t)/V$ 分级维护”，并在 §1.3 末尾用一段点题总结“空间—算力双影子价格统一视角”。

---

## 7. 核心参考文献出处（供 §1.2–§1.3 与相关工作引用）

1. **AND-OR 执行图与数据库物化视图选择**：H. Mistry, P. Roy, S. Sudarshan, and K. Ramamritham, *"Materialized View Selection and Maintenance Using Multi-Query Optimization,"* ACM SIGMOD 2001. ([PDF](https://www.cse.iitb.ac.in/~sudarsha/Pubs-dir/viewmaint-sigmod01.pdf))
2. **次模缓存优化经典基准（用于对比论证非次模性）**：K. Shanmugam, N. Golrezaei, A. G. Dimakis, A. F. Molisch, and G. Caire, *"FemtoCaching: Wireless Content Delivery Through Distributed Caching Helpers,"* IEEE Trans. Information Theory, 2013. ([arXiv:1109.4179](https://arxiv.org/html/1109.4179v4))
3. **网络缓存自适应近似保障**：S. Ioannidis and E. Yeh, *"Adaptive Caching Networks with Optimality Guarantees,"* ACM SIGMETRICS 2016. ([arXiv:1604.03175](https://arxiv.org/abs/1604.03175))
4. **次模+超模（BP）组合优化不可近似性**：W. Bai and J. Bilmes, *"Greed is Still Good: Maximizing Monotone Submodular+Supermodular (BP) Functions,"* ICML 2018. ([PMLR v80](http://proceedings.mlr.press/v80/bai18a/bai18a.pdf))
5. **在线凸优化与非平稳流式缓存**：G. S. Paschos, A. Destounis, L. Vigneri, and G. Iosifidis, *"Learning to Cache with No Regrets"* (IEEE INFOCOM 2019) / *"Online Convex Optimization for Caching Networks"*. ([arXiv:2001.06351](https://arxiv.org/html/2001.06351v1))
6. **对抗流与含更新代价的在线缓存网络**：C. Li et al., *"Online Caching Networks with Adversarial Guarantees,"* ACM SIGMETRICS 2022. ([PDF](https://ece.northeastern.edu/fac-ece/ioannidis/static/pdf/2022/C_Li_Online_Cache_Sigmetrics_2022.pdf))
7. **变长对象缓存最小费用流离线最优界（FOO / Cost-FOO）**：D. S. Berger, N. Beckmann, and M. Harchol-Balter, *"Practical Bounds on Optimal Caching with Variable Object Sizes,"* ACM SIGMETRICS 2018 ([arXiv:1711.03709](https://arxiv.org/abs/1711.03709))；以及异质费用扩展 *Caching for Dollars, Not Hits* ([arXiv:2606.20539](https://arxiv.org/html/2606.20539v1))。
8. **加权分页在线原始-对偶理论与未知权重扩展**：N. Bansal, N. Buchbinder, and J. Naor (FOCS'07 / JACM'12) 及在线未知权重加权分页扩展 ([arXiv:2410.21266](https://arxiv.org/html/2410.21266v1))。
9. **学习增强在线缓存的稳健性护栏**：T. Lykouris and S. Vassilvitskii (ICML'18 / JACM'21) 及简化黑盒组合分析 ([DROPS APPROX/RANDOM 2020](https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.APPROX/RANDOM.2020.60))。
10. **李雅普诺夫漂移加惩罚随机网络优化理论**：M. J. Neely, *"Queue Stability and Probability 1 Convergence via Lyapunov Optimization"* / *Stochastic Network Optimization* ([arXiv:1008.3519](https://arxiv.org/html/1008.3519v2))；以及在长周期预算主动缓存 ([arXiv:2408.05996](https://arxiv.org/html/2408.05996v2)) 与动态陈旧度控制 ([PDF](https://qianpiao.github.io/files/Dynamic_Staleness_Control_for_Asynchronous_Federated_Learning_in_Decentralized_Topology.pdf)) 中的应用。
11. **信息年龄与 Whittle 指数缓存更新（对比论证不采纳原因）**：K. Avrachenkov and V. Borkar, *"Whittle Index Policy for Crawling Ephemeral Content"* ([arXiv:1503.08558](https://arxiv.org/abs/1503.08558))；P. Ciblat and G. Caire, *"Age of Information Based Cache Updating with Popularity Contents: Whittle's Index Based Approach,"* 2025 ([HAL](https://hal.science/hal-05172774v1/document))。
12. **在线租买 / 滑雪租借与智能体缓存留存对比**：*"A Hit Rate Is a Retention Policy: Prefix-Cache Reuse in Agentic Systems"* ([PDF](https://lifeofresearch.com/preprints/122/files/124/a-hit-rate-is-a-retention-policy.pdf))；USENIX ATC'25 *Greyhound* ([PDF](https://www.usenix.org/system/files/atc25-wu-tianyuan.pdf))。