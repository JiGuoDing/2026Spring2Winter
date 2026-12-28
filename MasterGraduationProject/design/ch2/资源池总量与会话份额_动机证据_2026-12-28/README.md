# Agent 推理与工具资源协同分配的实证依据与研究动机

**第二章资源管理研究 · 专题调研与证据复核 · 2026 年 12 月 28 日**

## 摘要

**建议从一个具体的交接时刻研究两层资源分配。** 一轮推理结束后，Agent 提出若干只读核验。部分结果可以复用，其余核验要在共享工具池执行。系统给这个会话多少并发名额，决定它何时能拿齐结果、再次请求推理。提前就绪能否让用户更早拿到答案，还取决于推理池届时能承接多少工作。这里既有资源池的总量，也有单个会话的份额。

本轮证据支持继续研究这个问题。生产轨迹表明，同一次用户请求内的工具批次大小经常改变。受控研究分别观察到共享资源干扰、放宽并发后的收益饱和，以及工具等待缩短却被推理排队抵消。已有研究也能分层准入、按阶段分配资源和调度返回推理。**尚缺的是直接量化两层联合调整的额外价值。** 目前无法给出在本论文场景中可避免的整项会话延误百分比。

## 1 研究背景与范围

**第一章确定哪些行动还要执行，第二章研究这些行动如何分享有限的执行资源。** 在持续接收外部更新的只读 Agent 中，即使用户任务相同，某次更新可能保留大部分历史结果，另一次更新可能要求重新核验多个对象。执行过程中，新的工具结果还会改变下一轮模型行动。系统面对的实际负载由许多处在不同阶段的会话共同形成。

这里的会话指从一项用户任务进入系统到交付答复的持续执行过程。一个用户请求可以引发多轮模型和工具交互。生产数据里，一个记录会话可能包含多轮用户请求，本报告按原始字段分别计数。研究暂以 GPU 推理与 CPU 工具分开部署、两端硬件容量给定、服务方可控制两端工作提交为讨论条件。用户离开后的回访预测、同机分核、数据库内部优化不在本轮范围内。

### 1.1 三个研究问题

1. **现实性。** 哪些实际系统会在同一会话内改变资源需求？这种变化在什么情况下会影响同一资源池中的其他会话？

2. **损失与剩余空间。** 改变可同时执行的工作量或单个会话的份额，已观察到哪些损失与收益？其中多少能够归因于资源分配？现有研究解决到什么程度？

3. **Agent 特性。** 在已有的多阶段调度、并发控制和分层公平分配之上，Agent 根据反馈生成下一步行动，给调度带来了什么需要单独研究的困难？

### 1.2 分配对象与判断尺度

| 决策层次 | 可以改变的数量 | 容易混淆的地方 |
|---|---|---|
| 整项会话准入 | 系统允许同时驻留多少项未完成任务 | 等工具的会话也在其中，会话数不等于当前模型请求数 |
| 两个资源池各自的总量 | 工具池同时运行的调用数，推理池已接收但尚未完成的工作量 | 两种资源分别受限，不能把一个 CPU 名额直接换成一个 GPU 名额。并发上限与当前实际占用也不同 |
| 单个会话的份额 | 同轮可同时执行的工具数、引擎可单独分配给该会话的计算或显存份额 | 份额上限只是允许占用的最大量。只发一条推理请求的会话，提高其请求数上限没有意义 |
| 服务顺序 | 在已给定的名额中先服务谁 | 调整先后也会改变最终完成时间，不能把排序收益全部计为数量调整的收益 |

比较应从用户提交任务开始，计算所有准入前等待和中间阶段等待，直到最终交付。既要看典型会话和最慢一部分会话，也要看相同时间内正确完成多少项任务、哪些会话被推迟。必要核验完整，最终质量保持，允许非必要内容变化。若减少了核验、换用更小的模型或改变了失败退出条件，需另行说明。没有真实交付时限时，不预设一个时限来制造超时损失。

### 1.3 调研方法和证据等级

围绕 Agent serving、tool concurrency、per-session limits、workflow admission、inference–environment coordination、sandbox resource allocation、fork–join、re-entrant scheduling 等主题检索论文全文、公开数据、正式文档和实现记录，回查最接近工作的方法、图表、消融和负面结果。补充检查同一论文不同版本、既有第一章收据和公开生产轨迹。文中给出原文定位。这是一轮定向综述，未对不同论文的加速比取平均。

生产轨迹用于判断现象的出现范围。真实运行和固定轨迹回放用于区分哪些条件在变化。开源配置只能说明资源决策可以在哪里进行。训练轨迹、沙箱内存和通用服务的研究用于校验机制边界。只有在目标场景中隔离了相应分配决策、同时核实最终交付的证据，才能给出该决策可挽回的会话损失。

## 2 真实会话的需求在多大程度上变化

### 2.1 对公开生产轨迹的重新统计

**一个批次有多宽，与一项用户任务是否经历过宽度变化，是两个不同的问题。** [Liu 等的 GitHub Copilot 生产研究，第 2.2 节、图 25–27](https://arxiv.org/html/2608.00101v2)分析了 2026 年 6–7 月抽样的 1.037 亿条会话。92% 的工具批次仅含一项调用。多项调用的批次中，87.5% 至多有三项。并行更多出现在读文件、读符号等只读工作，长耗时命令并不总能并行。

为直接回答同一项任务内部是否会变，本轮另取 [Azure 公开样本](https://github.com/Azure/AzurePublicDataset/blob/master/GitHubCopilotCodingAgentDataset2026.md)中最小的两个完整日分区，即 6 月 6 日和 7 日。两天均为周末。按文件体量选取以控制读取量，包含所选分区全部 45 个分片，不按任务结果或调用数量筛选。数据仅涉及非企业用户。以下为本轮复算，不能当作上述论文两个月样本的比例。

| 公开样本统计 | 6 月 6 日 | 6 月 7 日 | 合计 |
|---|---:|---:|---:|
| 会话记录 | 10,674 | 11,129 | 21,803 |
| 用户轮次，含没有工具批次的轮次 | 41,827 | 45,496 | 87,323 |
| 非空工具批次 | 294,359 | 318,993 | 613,352 |
| 至少两项调用的批次 | 22,382 | 25,427 | 47,809 |
| 至少出现一次多项调用的用户轮次 | 6,998 | 7,781 | 14,779 |
| 同一用户轮次内既有单项也有多项调用批次 | 6,492 | 7,183 | 13,675 |
| 同一用户轮次内至少两次出现多项调用批次 | 4,129 | 4,516 | 8,645 |

**按全部用户轮次计算，15.66% 同时经历过单项与多项调用。** 若只看至少出现一次多项调用的 14,779 个用户轮次，比例为 92.53%。按日分别为 92.77% 和 92.31%。后一比例以已经出现过多项调用为条件，长任务也更有机会经历两种批次。不能把它表述为九成用户任务有并发需求。

**最常见的变化只涉及两三项调用。** 47,809 个多项批次占非空批次的 7.79%，包含 122,270 次调用，占全部 687,813 次调用的 17.78%。其中两项或三项的批次占 87.51%。四项及以上只有 5,970 批，占非空批次的 0.97%。只处理超过三项的批次，直接覆盖的批次数很小。这些批次是否贡献了更多计算时间，还需另有资源计量。

同批列出多个调用不一定同时运行。47,784 个有可用计时的多项批次中，37,375 个的调用时长之和超过整批用时的 1.2 倍，换成 1.5 倍仍有 33,785 个。若计时口径一致且调用都包含于该批，则这种关系支持存在时间重叠。远端等待也能重叠，不能由此推断分得多少 CPU 核。另有 25 个多项批次缺少可用计时，仅在此项中排除。

另一组生产记录提供了独立参照。[FreeInference 第一版，表 6a](https://arxiv.org/html/2612.11778v1)中，66.9% 的会话至少使用过一次批量工具调用，但发出工具调用的模型请求中只有 3.3% 一次发出四项及以上。不同系统的会话重建、工具分类和采样方式不同，不合并比例。

### 2.2 第一章工作负载是否也具备这个前提

复核第一章实验三自主执行阶段，取按需局部重执行组全部 18 个更新事件，每个事件四次重复。按模型实际发出的工具请求划分轮次，逐步核对是否访问统计或检索后端。四次重复的逐事件分类一致，以下只计一套。原有答复评阅由 Codex 完成，重复运行不构成额外独立样本。

| 第一章既有记录 | 全部事件 | 通过原有步骤和答复评阅 | 其余事件 |
|---|---:|---:|---:|
| 更新事件 | 18 | 13 | 5 |
| 发出工具请求的模型轮次 | 35 | 23 | 12 |
| 其中提出多项请求 | 27 | 20 | 7 |
| 其中实际访问后端多次 | 11 | 8 | 3 |
| 事件内相邻工具轮次对 | 17 | 10 | 7 |
| 实际统计、检索次数的组合有变化 | 15 | 9 | 6 |
| 实际调用总数有变化 | 10 | 5 | 5 |

**工具名额相同，实际服务需求也可能变化。** 17 对相邻轮次里有 5 对总调用数不变，但统计与检索的构成改变。退款与税务口径共同更新的事件中，第一轮两次政策检索的客户端用时合计 2.205 秒，第二轮两次业务统计合计 0.181 秒。这里用首个重复，包含通信，不含字段预读。没有把用时当成 CPU 忙时。

35 个工具轮次合计提出 140 项请求。复用等处理后有 50 次实际访问，其中 31 次集中在 11 个多次访问的轮次中。这 31 次访问的参数在各自同一轮已给出，执行日志未标出相互等待。原执行器逐项处理本轮调用后才再次请求模型。它能说明当时可观察到哪些动作，不能证明所有这些动作可以安全并行，更没有记录多个会话争用同一批名额。

## 3 资源分配带来了哪些可核实的损失

### 3.1 相同客户端并发对两类工具的意义不同

第一章相关材料中已有独立工具并发压测。规模化后端使用 12 个预定义请求位置，各重复两次，每档每种工具共 24 次，统计和检索分开运行。下表来自原始计时汇总。客户端用时包括通信。

| 服务与指标 | 并发 1 | 并发 2 | 并发 4 |
|---|---:|---:|---:|
| 规则检索吞吐，次/秒 | 1.385 | 1.991 | 2.970 |
| 规则检索客户端中位耗时，毫秒 | 664.042 | 885.164 | 1,140.257 |
| 业务统计吞吐，次/秒 | 221.661 | 230.604 | 228.122 |
| 业务统计客户端中位耗时，毫秒 | 3.860 | 3.930 | 7.545 |

检索并发从 1 增至 4，吞吐约为原来的 2.14 倍，单次中位耗时也升高约 72%。业务统计从 2 增至 4 并发，测得吞吐接近，中位耗时却接近翻倍。这里改变的是客户端并发，并未测出服务端排队、会话完成时间或最优并发值。共享主机、固定测量顺序和小样本都限制了外推。它提供的是同一系统内部的动机线索，不能直接证明两个池需要联合调度。

### 3.2 固定资源总量，单个会话的执行方式能影响其他人吗

**有直接的局部干扰证据。** [AgentSysBench 第 5.4 节、图 13](https://arxiv.org/html/2608.15127v1)固定一个 10K 上下文的短请求。单独执行时每个输出词元平均耗时 8.01 毫秒，混入一个 128K 请求后为 11.08 毫秒，再增加一个后为 14.39 毫秒。GPU 连续批处理使一个长请求足以改变同批短请求的服务速度。这里没有追溯长请求来自哪种工具分配。

同一研究另将八个 Codex 沙箱固定在互不重叠的 16 核集合，或允许它们共同使用 128 核。相同安装任务的平均执行时间由隔离时 54 秒升到共享时 66 秒。总核数一致，仍有明显干扰。共享缓存、内存和操作系统调度均可能参与，不能断定固定分核总会更好。

**总量宽松时，调整份额未必有价值。** [AgentLens 图 15](https://arxiv.org/html/2610.25231#S6.F15)在三组双进程轨迹回放中，将父组内存预算固定为合计峰值的 90%，受保护进程的内存分配 P95 从均分下的 10.7–17.0 毫秒变为 5.7–7.1 毫秒。预算放宽至 110% 后，三种控制方式相差不超过 6.7%。这是总量影响份额价值的直接旁证，资源是内存，指标是受保护进程的分配时延，不能外推到全体 Agent 的交付收益。

### 3.3 单独改变并发量，整体任务会变快吗

| 原始研究及对照 | 实际结果 | 可以支持的判断 |
|---|---|---|
| [Choi 等，第五节、图 5–6](https://arxiv.org/html/2609.19947v2) 每秒 0.5 个请求，同时执行的工具数上限设为可用 CPU 核数 | HotpotQA 平均时延降至约 31%，SWE-bench 反升至 2.76 倍 | 实跑工具、回放模型。降低争用与增加排队的净效果随任务而变，未测下一轮真实推理争用 |
| [Feng 等，图 11](https://arxiv.org/html/2611.16661) 维持环境并发为 3 或 5，按先到先服务，在途任务上限由相同值放宽至 10 | 两档的整批完成时间均减少约三分之一。任务上限从 25 增至 50，平均在途推理数和整批用时变化很小 | 495 条成功轨迹，真实推理、环境耗时回放。限制全部未完成任务与限制正在运行的工具有不同作用 |
| [推理轮次放行研究，图 3](https://arxiv.org/html/2609.10964) 固定排序，比较固定与自适应的在途推理工作量预算 | 每秒 0.9 个工作流时，SWE-bench、SWE-Gym 的工作流 P95 分别下降 10.68%、11.62% | 比较同一排序有助于隔离数量贡献。工具延迟回放，每点一个到达种子。完整系统的更大收益还包含排序 |

在 Choi 等人的六核混合负载中，将三类任务的固定配额从 2/2/2 核调为 1/3/2 核，并限制问答工具并发，平均时延下降 32%，网页任务时延却上升 28%。这是两项调整的合并效果，但清楚说明全局均值改善与某类会话受损可以同时出现。

Feng 等在真实 MCP-Atlas 执行中也看到整批用时大幅下降。[表 3 和附录 A.3](https://arxiv.org/pdf/2611.16661#page=21)中 Ling-3.0-Flash 的三次运行均值从 466.1 降至 168.2 分钟，伴随缓存、路由和推理调度的共同变化。最后 5% 任务的收尾区间反从 38.9 分钟变为 67.6 分钟。收尾任务组成也改变了，不能把这段时间理解为同一批用户的 P95 等待恶化。

### 3.4 工具提前返回后，收益能否传递到会话交付

**最接近当前问题的是 PASTE 的消融。** [Sui 等第四版第 4、6.1、6.6 节及图 20](https://arxiv.org/html/2603.18897v4)使用 CPU 核互相隔离的推理服务与工具沙箱，固定任务、到达和超时条件，真实运行模型与工具。重载时，仅提前执行预测工具调用，使模型正式发出调用后仍需等待的时间近乎减半，推理排队时间却翻倍，按任务加权的端到端平均时延只下降 1.8%。Virtual Lab 中，工具等待降低超过 90%，推理排队变为三倍，交付时间基本不变。

仅按工具信息调整推理请求顺序时，平均端到端时延下降 6.0%。两者结合后，各工作负载降幅为 22%–30%。这直接证明等待可能跨阶段转移。它同时构成强反例，已有系统确实在两端联合决策。该系统分配空闲 CPU 给预测调用，模型正式发出的调用仍保留原生优先级。它没有单独改变正式调用的单会话并发上限，不能用 22%–30% 预估本章收益。

**还要排除另一种解释。** [AWS AgentCore RL Toolkit 的 SWE-Gym 原始对照](https://awslabs.github.io/agentcore-rl-toolkit/examples/openhands-swegym-agent/#hiding-setup-latency-with-warm-pool)在相同推理名额下调整环境准备与占用名额的先后，平均推理并发由 116 增至 220，每分钟推理请求由 1,900 增至 2,276。若系统在没有模型工作时就占住推理名额，单独纠正占用周期也能改善利用率。这是训练系统的实测，不能当作线上会话的延迟收益。

**任务质量必须另行核实。** [企业云 Agent 研究表 1](https://arxiv.org/html/2612.15536)在同一工具接口下，将顺序调用改成允许并行，91 项任务中成功数从 62 增至 70，时延中位数由 270.3 秒降至 168.9 秒。同时，工具调用从 2,746 增至 4,200 次，模型调用从 2,895 降至 1,117 次。动作本身发生变化，故不能把全部差值归为相同任务轨迹上的调度收益，也不能承诺只调配额会提升回答质量。

## 4 已有研究离两层协同还有多远

### 4.1 真实系统已经暴露出哪些可调节的数量

| 实现记录 | 已经支持的控制 | 与本问题的差别 |
|---|---|---|
| [Probe 的问题记录](https://github.com/probelabs/probe/issues/512)与[修复说明](https://github.com/probelabs/probe/pull/513) | 原来一个推理名额覆盖整个会话，工具执行期间也占用。修复按每次模型调用取得并释放名额 | 说明会话准入与推理服务量确实会被混淆，未提供受控的线上损失率 |
| [OpenHands 官方指南](https://docs.openhands.dev/sdk/guides/parallel-tool-execution) | 每个 Agent 可以设置自己的工具并发上限，默认顺序执行，子 Agent 可另设上限 | 参数存在不代表动态份额已有收益。读写冲突和工具线程安全决定哪些调用能并行 |
| [DeerFlow 的实现说明](https://github.com/bytedance/deer-flow/blob/main/docs/plans/2026-08-24-subagent-batch-capacity-implementation.md)与[修改记录](https://github.com/bytedance/deer-flow/pull/4998) | 普通任务和持久化批任务共享进程级执行槽，单批另有限额，单次模型回复与整段运行另有约束 | 已有多层数量限制。执行单元是子 Agent 或批任务条目，进程上限不等于集群容量，未给出动态分配的时延对照 |

### 4.2 研究工作已经覆盖的控制范围

| 研究对象 | 最接近的做法 | 本章不能据此宣称的创新或收益 |
|---|---|---|
| 会话入口 | [MARS 第二版第 4 节](https://arxiv.org/html/2604.26963v2)用活跃工具数、执行耗时和 GPU 缓存压力共同约束会话窗口。[第三版](https://arxiv.org/html/2604.26963v3)转向显存压力下的根工作流准入 | 根据两个池的压力改变整体并发已有先例。两版不能拼成一个结果 |
| 工具池与单个执行环境 | [Uvac 第 3.4 节、图 9](https://arxiv.org/html/2612.13915)按节点容量接纳沙箱，按预计 CPU 峰值分配配额，按剩余时限设权重 | 沙箱层已有总量和份额联动。模型等待回放，最强对照下达标吞吐平均提高 43%，两项负载的 P99 反而更高，各方法比较点为各自最大吞吐 |
| 推理池与单个程序 | [Agentix 第 4 节](https://www.usenix.org/system/files/nsdi26-luo.pdf)跟踪已观察到的并行分支和关键路径。[Duru 定义 3.3、图 9](https://arxiv.org/html/2611.23558v1)按根任务和子智能体估计公平减速 | 会话感知、动态分支和公平都已有研究。Duru 的理想份额是评价参照，实际决策还涉及排序和准入 |
| 推理池的缓存份额 | [TokenCake 算法 2 与图 11](https://arxiv.org/html/2510.18586v5)动态调整显存预留总量，给关键智能体类型分块，工具等待时转出状态。[Barter 表 II](https://arxiv.org/html/2611.36233v1)选择哪些会话让出缓存 | 两层分配不限于 CPU 侧。Barter 一组中 P90 降 6.1%，均值反升 12.8%。缓存分配不同于正式工具调用的并发份额 |
| 工具返回与推理恢复 | [TAO 第 3.4 节](https://arxiv.org/html/2610.37230)预测工具返回并安排 GPU 准入和放置。[ToolKV 第 4–6 节](https://arxiv.org/html/2612.27994)利用子调用完成信息预取和迁移模型状态 | 预测返回已有先例。TAO 明确由外部执行器管理工具 CPU 与内存。若系统也能分配工具名额，返回时刻会随自身决策变化 |
| 物理分开的两端 | [ARL-Tangram 图 7](https://arxiv.org/pdf/2603.13019#page=15)按动作分配外部资源。[SandWeaver 第 4–5 节](https://arxiv.org/html/2612.11230)结合轨迹并发、沙箱内存和 CPU 压力调整工作节点 | 两端真实运行。前者编程任务工具时间 108→12 秒，模型时间 100→110 秒，仍有净收益。两者关注强化学习训练，不能直接解释在线会话间的延误 |

把这些工作合起来看，已有研究覆盖了整体准入、程序级公平、按沙箱分配资源、预测工具返回和双端联合调度。**本轮尚未找到在同一只读在线负载中，把工具池总并发、单会话正式工具调用份额和推理池可承接工作量分开考察，并对全部会话交付与质量同时归因的直接证据。** 这是证据缺口。是否需要新的调度机制，仍取决于现有方法留下的实际损失。

### 4.3 传统调度已经能解释哪些现象

**路径未知、阶段往返、资源按层次分配，都有成熟的研究基础。** [Wisp 第 3–4 节及图 7](https://www.microsoft.com/en-us/research/uploads/prod/2018/02/Wisp.pdf#page=9)在多级服务中将下游限额反馈给上游，同时在每个服务本地分配公平份额。合成突发工作流一次触发数百次读写时，仅做速率控制仍有 12% 超时。它无需先知道每个请求的完整路径。研究单位主要是工作流类别和租户。

[Decima 第 5.2 节与图 14](https://people.csail.mit.edu/hongzi/content/publications/Decima-Sigcomm19.pdf#page=10)已能随作业到达和阶段完成调整每个作业使用的执行器数量，输入包括作业依赖图及耗时估计。[InferLine 第 4–5 节](https://arxiv.org/pdf/1812.01776#page=5)已根据流水线阶段、访问概率和突发需求调整各阶段供给。[面向模型推理和 Agent 的吞吐最优调度研究第 5 节](https://arxiv.org/html/2504.07347v3)已分析分叉汇合和循环路由的稳定性。稳定性与某类在线会话能否及时完成是不同的问题。

这些工作给出了更强的判断标准。如果把每个会话看作普通作业，按当前可运行的分支数、各池队列和已获服务量即可充分解释并改善交付，Agent 元数据就没有显示出额外价值。只有当当前行动及其反馈改变了对后续负载的判断，并足以改变合理的分配数量时，才有必要强调 Agent 特性。

## 5 哪个小问题值得深入

### 5.1 从工具核验结束到下一轮推理

**建议优先讨论的问题是，在工具池总并发与推理池可承接工作量均有限时，单个 Agent 会话本轮应当获得多少工具执行名额，才能让整批活跃会话更早完成？这些数量何时需要一起调整？**

这一问保留两层分配，又避免把 CPU、GPU、显存、缓存、实例伸缩和所有优先级同时变成研究对象。单会话侧先看已经由模型明确提出、满足依赖且复用后仍需执行的只读调用。推理侧先看下一轮能否及时进入服务。若一个会话同一时刻只有一个推理请求，就不假设它有多个可调的 GPU 并发名额。

考虑四个会话各有两项耗时一秒、可同时执行且必须等齐的核验。工具池有四个名额，按固定会话顺序填满。每个会话最多占一个时，两秒末四个会话一起就绪。每个会话最多占两个时，第一秒末两个就绪，第二秒末另两个就绪。两种方式两秒都完成八项核验，工具池始终满载。

如果推理池第一秒有可用容量，后一种分配让两个会话有机会先行。如果推理池到第二秒末才放行，且就绪早晚不影响之后排序与状态，两者此时面对相同的就绪集合。若批处理更大时推理效率更高，集中到达还有可能有利。这个算例只说明工具池的完成量不足以评价会话交付，也不能证明分散返回总是更好。

### 5.2 Agent 反馈给数量决策增加了什么难度

**第一，发出多少请求不能直接换算成需要多少资源。** 第一章的复用和依赖检查会改变真正送入工具服务的工作量。即使只剩两次访问，两个短统计和两次神经重排也可能需要完全不同的执行时间。当前可见的行动类型、可复用结果和依赖状态，可能比原始调用数提供更直接的信息。

**第二，当前给出的份额会改变下一轮请求的到达过程。** 让某个会话先获得两个工具名额，可能使它提前等齐，也可能因为另一个慢调用尚未结束而对就绪时间毫无影响。下一次推理又可能结束会话、继续查证或产生另一组工具调用。后续工作量和反馈内容在决策时只部分可见。

**第三，同样数量的就绪会话，对推理池的意义也不同。** 工具返回内容改变下一轮的上下文长度和已缓存前缀的复用条件。多个会话的请求相互影响，提前进入一个批次可能增大其他会话的每步推理时间。因而需要同时解释提前就绪的会话得到了什么、同池其他会话付出了什么。

### 5.3 立题需要跨过的证据门槛

| 需要成立的主张 | 已有支持 | 哪种发现会削弱这个方向 |
|---|---|---|
| 单会话份额确有调整空间 | 公开样本中同一用户请求会经历大小不同的批次。第一章也有同轮多次实查 | 多个调用多数有先后依赖、已复用，或其耗时主要是不可调的远端等待 |
| 两端总量会影响单会话份额的价值 | 工具并发限制可能有益也可能有害，推理拥塞可抵消工具提前返回的收益 | 同一单会话上限在各类负载下已足够好，或两个池的独立自适应能及时消化变化 |
| 两层结合能给全部用户带来净收益 | 目前只有相邻条件和局部实测，尚缺目标场景的净损失数字 | 提前完成只来自改变排序、提前占槽的修复、减少核验或延迟其他会话 |
| Agent 执行状态带来额外价值 | 复用、同轮依赖与后续反馈能改变实际工作量 | 普通作业已知的队列、任务大小、已获服务和汇合信息足以解释最有效的分配 |

最重要的证据是一个互相依赖的关系。保持池级总量可比时，改变单会话份额会影响整项会话交付。再观察推理负载或工具总并发不同的时期，这种影响是否明显改变。反过来，在单会话份额已经能够变化时，池级总量是否仍值得调整。两个层面各自有用，也可能彼此独立。只有联合考虑带来额外解释力或收益，才足以把协同作为核心贡献。

## 6 第二章背景与动机的建议写法

以下文字可以作为背景讨论底稿。研究场景和两层范围已经明确，最后一段保留为待回答的问题。

流式 Agent 持续接收外部信息，并通过多轮模型推理和工具调用完成用户任务。外部状态变化后，已有结果的有效性决定了哪些行动需要重新执行。第一部分研究了这一判断过程。对于仍需执行的行动，多个会话还要共享有限的工具计算资源与模型推理资源。相同数量的活跃会话，可能因更新影响范围、已有结果的可复用性和当前推理反馈不同，在相邻阶段产生不同的资源需求。

这种变化既发生在会话之间，也发生在同一任务内部。GitHub Copilot 的生产记录显示，并行工具调用以少量只读操作为主。对其公开周末样本的复核进一步发现，在至少出现一次多项调用的用户轮次中，92.53% 也出现了单项调用批次。第一部分的只读业务记录则显示，即使两轮实际调用数相同，承担计算的工具类型和服务时长也会改变。仅按当前会话数量或请求条数分配资源，难以直接反映下一阶段需要完成的工作。

工具与推理服务分开部署后，两者仍通过会话进度相互影响。一组核验必须等齐时，分配给单个会话的工具执行名额会影响它何时具备下一轮推理条件。若推理服务正忙，提前就绪节省的时间可能被排队抵消。已有工作已观察到工具等待缩短与模型排队增加同时出现，也能分别调节任务准入、工具资源和推理工作量。对由模型反馈持续改变执行路径的会话，仍需进一步明确，单会话工具份额的收益在什么条件下取决于工具池整体并发与推理池负载，以及这种依赖是否足以影响全部会话的最终交付。

## 7 结论

1. **现实问题存在到什么程度？** 同一任务内的需求变化、单个重请求造成的干扰、两端等待的转移，都有实际记录。大型工具批次相对少见。把动机放在常见的两三项核验及频繁的阶段交接上，覆盖面比只讨论极端分支更有依据。

2. **损失有多大，现有工作还缺什么？** 已有研究能量出具体负载下的局部延迟、整批完成时间和整项工作流变化。单侧改进可能被另一端抵消，也可能完整传导。没有可靠依据给本场景的联合分配收益预填百分比。

3. **Agent 增加了什么难度？** 调度器只能逐轮看到行动和反馈，当前分配又改变下一批模型工作何时到达。判断新研究价值的关键是，这些额外的运行信息能否解释常规负载调节仍然留下的会话延误。两层范围可以保留，具体机制仍需等待动机证据。

## 资料来源与复核说明

论文和系统文档均在对应论述处链接。预印本按所列版本理解。不同论文的完成时间、每词元耗时、批次收尾时间、沙箱分配延迟和训练吞吐有不同分母。下列两组为本轮直接复算的材料。

**公开数据。** 依据 Banruo Liu、Haoran Qiu、Íñigo Goiri、Rodrigo Fonseca、Ricardo Bianchini、Esha Choukse 的 [Agentic Coding in the Wild](https://arxiv.org/abs/2608.00101)及 Azure Public Dataset 的[发布数据](https://github.com/Azure/AzurePublicDataset/releases/tag/ghcp-coding-agent-2026)、[数据卡](https://github.com/Azure/AzurePublicDataset/blob/master/analysis/GitHubCopilotCodingAgents/DATASET_CARD.md)和[字段定义](https://github.com/Azure/AzurePublicDataset/blob/master/analysis/GitHubCopilotCodingAgents/schema.json)。公开数据标注为 CC BY。按 UTC 日期分区读取会话记录，未拼接跨日期用户。两个压缩包均核对发布长度及 SHA-256。未保存原始会话内容或标识。

按 turns 列表计用户轮次，以每项 tool_batches 中 function_calls 的长度计批次宽度。两天共 617,400 个批次记录，其中 4,048 个为空，非空分母为 613,352。混合批次轮次要求同一用户轮次至少出现一次宽度 1 和一次宽度不小于 2 的批次。时长检查只纳入整批时长为正、各调用时长非负且齐备的多项批次。1.2 倍、1.5 倍只用于观察换用不同比值口径时结果是否仍存在。

**第一章材料。** 以 MasterGraduationProject 为根目录，来源为 `docs/operations/exp3_formal_20261220_1553/` 的 `evidence/receipts.zip`、`tables/tasks.csv`、`audit/README.md`，以及 `dataset/darp_eval/exp3_multiscene/exp3_engine.py` 第 1173–1259 行。逐次读取正式接受的自主执行记录，按步骤名称将实际访问与执行轮次唯一对应，交叉核对请求、复用后访问和客户端记录。核验结果使用原表 dual 字段。工具压力记录另见 `docs/operations/gpu04_scale_20261216/RESULTS.md` 第 41–56 行和 `load/summary.json`。两组记录不能拼接成一次联合评测。

**复算附件。** 本地调研目录包含 `recount_copilot.py` 和 `copilot_counts.json`，前者按发布地址读取两个周末分区，需要 Python 3.10 或更高版本及 requests。`recount_ch1.py` 和 `ch1_counts.json` 用于核对项目已有材料，仅读取本地文件。两份脚本均把汇总结果输出到标准输出。

## 主要研究文献索引

下表按主题列出便于回查的论文。正文中的图表、章节和版本以各处直达链接为准。两版 MARS 属于同一研究。

| 生产轨迹与单侧干扰 |
|---|
| Banruo Liu, Haoran Qiu, Íñigo Goiri, et al., [Agentic Coding in the Wild: Characterizing GitHub Copilot Traces at Production Scale](https://arxiv.org/pdf/2608.00101v2#page=11), arXiv:2608.00101v2, 2026. |
| William Nixon, Muxin Tian, Yunjia Zheng, et al., [A Large-Scale Characterization of Human-Driven Agentic Workloads](https://arxiv.org/html/2612.11778v1), arXiv:2612.11778v1, 2026. |
| Chaokun Chang, Yukun Zhou, Kaihua Fu, et al., [From LLM Inference to Agentic Workloads: Characterization and Implications for Serving Systems](https://arxiv.org/html/2608.15127v1), arXiv:2608.15127v1, 2026. |
| Wonmi Choi, Minuk Park, Zhixiong Niu, et al., [Not All AI Agents Are Equal: Characterizing Resource and Performance Dynamics](https://arxiv.org/html/2609.19947v2), arXiv:2609.19947v2, 2026. |
| Sandip Ghoshal, Khalil Mrini, Maram Assi, et al., [Scaling Enterprise Cloud Agents to Thousands of APIs: An Empirical Study of Agent Architecture and MCP Tool Boundaries](https://arxiv.org/html/2612.15536), arXiv:2612.15536, 2026. |

| 会话、推理与工具控制 |
|---|
| Wei Feng, Meiling Chen, Boxiao Chen, et al., [Reducing Batch Makespan for LLM Agent Workloads through Inference-Environment Coordination](https://arxiv.org/abs/2611.16661), arXiv:2611.16661, 2026. |
| Bochao Feng, Jianjiang Li, Haojie Wang, et al., [Decoupling Readiness from Release for Tail-Aware Scheduling of Agentic LLM Workflows](https://arxiv.org/html/2609.10964), arXiv:2609.10964, 2026. |
| Yifan Sui, Han Zhao, Rui Ma, et al., [Parallelizing Tool Execution and LLM Generation for Low-Latency Agent Serving](https://arxiv.org/abs/2603.18897v4), arXiv:2603.18897v4, 2026. |
| Yifei Wang, Hancheng Ye, Yechen Xu, et al., [MARS: Efficient, Adaptive Co-Scheduling for Heterogeneous Agentic Systems](https://arxiv.org/abs/2604.26963v2), arXiv:2604.26963v2, 2026. |
| Yifei Wang, Tsun-yu Yang, Hancheng Ye, et al., [MARS: Towards High Goodput and Low KV Thrashing in Agent Serving under GPU Memory Constraints](https://arxiv.org/html/2604.26963v3), arXiv:2604.26963v3, 2026. |
| Shuhuai Li, Shengdong Ye, Dongdong Ge, et al., [TAO: Tool-Aware Joint Scheduling for LLM-Based Agentic Serving](https://arxiv.org/html/2610.37230), arXiv:2610.37230, 2026. |
| Haojie Lei, Yu Zhao, Xingye Pan, et al., [ToolKV: Turning Tool Waits into Scheduling Opportunities for Programmatic Tool-Calling Agents](https://arxiv.org/html/2612.27994), arXiv:2612.27994, 2026. |

| 资源份额与执行状态 |
|---|
| Nevena Stojkovic, Audrey Cheng, Christos Kozyrakis, [Uvac: Resource-Curve-Driven Predictive Scheduler for Agentic AI Sandboxes](https://arxiv.org/abs/2612.13915), arXiv:2612.13915, 2026. |
| Wentao Hong, [AgentLens: Framework-Aware Characterization and Resource Control for Heterogeneous LLM Agents](https://arxiv.org/abs/2610.25231), arXiv:2610.25231, 2026. |
| Zhuohang Bian, Feiyang Wu, Zhuoran Li, et al., [TokenCake: A KV-Cache-centric Serving Framework for LLM-based Multi-Agent Applications](https://arxiv.org/abs/2510.18586v5), arXiv:2510.18586v5, 2025. |
| Longji Yao, Xuan Mo, Jialun Li, et al., [Barter: Trading KV Retention for Workflow Progress in Tool-Interleaved LLM Serving](https://arxiv.org/html/2611.36233v1), arXiv:2611.36233v1, 2026. |
| Michael Luo, Xiaoxiang Shi, Colin Cai, et al., [Agentix: An Efficient Serving Engine for LLM Agents as General Programs](https://www.usenix.org/system/files/nsdi26-luo.pdf), NSDI, 2026. |
| Sehyeon Lee, Yuchen Xia, Zhaoyang Hong, et al., [Towards Fair Resource Sharing in Agentic LLM Serving](https://arxiv.org/html/2611.23558v1), arXiv:2611.23558v1, 2026. |

| 相邻研究与传统调度 |
|---|
| Bangjun Xiao, Yihao Zhao, Xiangwei Deng, et al., [ARL-Tangram: Unleash the Resource Efficiency in Agentic Reinforcement Learning](https://arxiv.org/abs/2603.13019), arXiv:2603.13019, 2026. |
| Xiaozhe Yao, Saurav Banka, Richard Windesheim, et al., [SandWeaver: A Workload-aware Sandbox Service for Post-training Coding Agents](https://arxiv.org/abs/2612.11230), arXiv:2612.11230, 2026. |
| Daniel Crankshaw, Gur-Eyal Sela, Corey Zumar, et al., [InferLine: ML Prediction Pipeline Provisioning and Management for Tight Latency Objectives](https://arxiv.org/abs/1812.01776), arXiv:1812.01776, 2018. |
| J.G. Dai, Tianze Deng, Yueying Li, et al., [Throughput-Optimal Scheduling Algorithms for LLM Inference and AI Agents](https://arxiv.org/html/2504.07347v3), arXiv:2504.07347v3, 2025. |
| [Distributed Resource Management Across Process Boundaries](https://www.microsoft.com/en-us/research/uploads/prod/2018/02/Wisp.pdf), SoCC, 2017. |
| [Learning Scheduling Algorithms for Data Processing Clusters](https://people.csail.mit.edu/hongzi/content/publications/Decima-Sigcomm19.pdf), SIGCOMM, 2019. |

前一轮的研究版图和其他候选切口见[Agent 会话的资源分配与动态调度研究综述](https://chatgpt.com/space/page_8150dac45c9881919e6b1595f5f45137)。

## 本地复核入口

[手机阅读版](https://chatgpt.com/space/page_eeb83a94d5708191abeca16e4b87a0ff) · [公开轨迹计数](copilot_counts.json) · [公开轨迹统计脚本](recount_copilot.py) · [第一章复核计数](ch1_counts.json) · [第一章只读复核脚本](recount_ch1.py)

[第一章部署与评价口径](../../../docs/operations/exp3_formal_20261220_1553/README.md) · [逐项汇总表](../../../docs/operations/exp3_formal_20261220_1553/tables/tasks.csv) · [工具独立压测](../../../docs/operations/gpu04_scale_20261216/RESULTS.md) · [计时汇总](../../../docs/operations/gpu04_scale_20261216/load/summary.json)
