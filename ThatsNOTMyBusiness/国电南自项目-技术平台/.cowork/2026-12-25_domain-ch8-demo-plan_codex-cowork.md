# 主方案单域名收敛、新增第八章与 `gpu04` 演示 Demo 规划 — Codex Cowork Verdict

| Field | Value |
|---|---|
| **Date** | `2026-12-25` |
| **Mode & Tier** | `co-design` + `critique-debate` · `Standard` (2 Parallel Tracks + Delta Convergence) |
| **Domain Profile** | Enterprise Architecture Docs & Cloud-Native Prototype Deployment |
| **Target Scope** | `交付物/多租户平台架构设计方案.docx`、`tools/fig_v5/gen_fig1_v5.py`–`gen_fig5_v5.py`、`交付物/增量设计-租户服务订购与两阶段开通-v0.1.md`、`调研素材/02-分析与比对.md`、`gpu04` (`10.0.0.15`) + 跳板机 (`114.212.10.38`) |
| **Models & Reasoning** | Antigravity Coordinator × Codex `gpt-6.3-astra` (`reasoning_effort=max`, `-Sandbox read-only -Ephemeral`) |
| **Rounds & Status** | `2` round(s) · `CONVERGED` (Coordinator adopted Codex's D6 HTTPS objection; surfaced cert source for user sign-off) |

---

## 1. Executive Verdict

**结论：方案整体可行、路径清晰，已完成阶段一（第 21 轮主方案修订）与阶段二（`gpu04` 纯用户态可操作演示 Demo）的联合架构定调。** 两轮深度协作带来了四项关键跃升：① 识别并补齐原稿 4 处隐蔽衔接缺口（一级门户点二级应用的“先换签后跳转”时序、按需能力展示态、`P099` 门户称谓混淆、`P038` 模式 C 单点跳转范围）与 2 处技术隐患（Cilium `v1beta1` 版本、表 8 达梦 RLS 注入时机）；② 确立第八章“缩小接入范围、不降 L1 生产安全基线、不写未经核定的底稿人月估算”的铁律，彻底消除与前七章的自相矛盾；③ 明确将 `gpu04` Demo 定位为“4 常驻应用进程 + 0–3 模式 B 动态子进程 + 用户态 PostgreSQL 真 RLS”，保住四项不可压缩真实能力并控制运维复杂度；④ 驳回公网裸 IP 明文 HTTP 默认登录方案，确立分级加密入口与证书拍板机制。

---

## 2. P0 / P1 Dispute Resolution Table

| ID | Sev | Issue | Initial Tension | Decisive Evidence / Reversal | Final Call & Status |
|---|---|---|---|---|---|
| `D1` | `P0` | 单域名同源安全与租户自建前端边界 | 单域名下 `/admin/`、`/t/{tenant_id}/` 与模拟外部页同属一源，Cookie `Path` / `localStorage` 无法隔离恶意脚本 | MDN Cookie / OWASP 会话规范：即使 `HttpOnly`，同源 XSS 仍可借会话调管理接口 | **ADOPTED + SYNTHESIZED**：管理/业务令牌受众分离 + CSRF + 统一域名仅执行平台可信前端代码（覆盖低代码脚本、上传 HTML/SVG），自研微服务走受控接口；Demo 显式标注同源模拟边界（`CONSENSUS`） |
| `D2` | `P0` | 4 处原稿隐蔽衔接缺口与二级应用换签时序 | Track A/B 独立发现 `P038`、`P046`、`P099` 及一级门户点二级应用换签缺口；Round 2 进一步指出“先跳转后换签”会被网关 403 拒绝 | 逐段核查 `.docx` 证实；若先切路径再换签，旧 `active_tenant` 令牌必然触发路径一致性拦截 | **ADOPTED**：明确“先经受控切换接口核权并按需重签令牌，再跳转目标二级路径”；`P046` 区分权益有效与实例就绪；`P099` 改业务门户租户管理视图；`P038` 排除单点跳转后续外部流量（`CONSENSUS`） |
| `D3` | `P0` | 统一域名与表 9/图 5 中 L2/L3 独立网关共存 | 误改会破坏 L2/L3 隔离语义；且 Round 1/2 核查修正了表 9 的 0 基坐标（`T9R3C1` / `T9R3C3` / `T9R4C1`） | 实测 `doc.tables[8]` 0 基行列：`R1`=L0、`R2`=L1、`R3`=L2、`R4`=L3，`C1`=计算网络、`C3`=交付约束 | **ADOPTED**：拆分对外单一固定域名接入层与内部专用网关/独立链路；修订 `T9R1C1`/`T9R3C1`/`T9R3C3`/`T9R4C1` 与图 5；L2/L3 要求独立物理 TLS 边界时须专项评审、未满足前暂缓共用统一入口（`CONSENSUS`） |
| `D4` | `P0` | 第八章一期最小范围与第五章 L1 安全基线、人月口径及是否加图 6 | 若一期试点砍掉 Capsule/双准入/默认拒绝网络/RLS 会与前七章自相矛盾；调研底稿人月存在 `43.5+34.0+32.5=110.0 vs 109.5` 差值 | 核查 `调研素材/02-分析与比对.md` 与第五章表 9/表 10 证实 | **ADOPTED**：第八章三节两表（表 11、表 12）、约 `1,500–2,000` 字、**不加图 6**、不承诺未经核定人月与死工期；一期“最小”在接入范围（1 区域 + 2 板块 + 首批共享应用），完整守 L1 生产安全基线与两阶段开通（`CONSENSUS`） |
| `D5` | `P1` | Cilium 版本风险、达梦 RLS 注入时机与图 3 `k9` 折线改造 | `P153` 写 `Cilium 1.20` 支持 `v1beta1`，官方 1.20.6 文档列 `v1alpha2`；`T8R1C2` 写死“事务开始前注入”早于 `P158` 实测；图 3 `k9` 易被误读为阶段二阻塞接管 | 查证 Cilium 1.20.6 文档及 `gen_fig3_v5.py` 几何布局坐标 | **ADOPTED**：`P153` 去固定版本并补双向默认拒绝实测；`T8R1C2` 改按实测作用域注入并在异常路径清理；重绘图 1/图 3（`k9` 改左侧空白通道折线 `(1050,1250)→(770,1250)→(770,1867)→(1944,1867)`）/图 4/图 5，图 2 不动（`CONSENSUS`） |
| `D6` | `P0` | `gpu04` 暴露端口的公网 HTTP vs HTTPS 与多进程拓扑收敛 | Coordinator 原提议支持公网裸 IP HTTP 自适应；Codex 坚决驳回公网明文 HTTP 登录控制，同时接受 4 常驻应用进程 + 0–3 模式 B 子进程拓扑 | OWASP 会话管理与 RFC 6265 §8.5：明文 HTTP 暴露交互控制面无传输机密性且 Cookie 不按端口隔离 | **ADOPTED CODEX OBJECTION**：撤回公网明文 HTTP 默认登录方案，确立分级加密入口（正式暴露须 HTTPS + 限来源 CIDR + 限时启停；无证书联调用 SSH 加密隧道）；同进程模块严守表 2 契约与 PostgreSQL 分库分账号隔离；SQLite 仅作显式彩排模式不静默降级（`CONSENSUS`，证书来源交用户拍板） |
| `D7` | `P1` | Demo 界面收敛（8 页 → 6 页）与故障可用性演示 | Track A 主张聚焦单一主线，Track B 设计 8 页 5 幕；Coordinator 提出 6 核视图收敛方案 | 覆盖 5 幕演示与四项不可压缩真能力，同时补充阶段二可选服务失败时底座仍可用的故障演示 | **ADOPTED**：6 个核心视图（管理端 3 页 + 业务端 3 页）+ 顶部演示控制条 + 可折叠架构透视抽屉 + 双批次 1 秒场景重置（不删审计历史）；审计页命名“安全审计与完整性校验”（`CONSENSUS`） |

---

## 3. Actionable Next Steps

1. **[P0] 等待用户审批实施计划书与 3 项审阅确认项**（特别是 D6 演示端口 HTTPS 证书来源与访问网段策略）。
2. **[P0] 阶段一执行（主方案第 21 轮修订）**：留存改前副本 → 按 0 基坐标更新正文、表格、四张图（图 1/3/4/5）并追加第八章（表 11、表 12） → 跑 `wording_scan.py`（`BAN 0, soft 0`）与旧词清零脚本 → **触发 Codex `split-verify` 独立复核** → 更新 `增量设计` `D14/D15`、`README.md` 与 `handoffs/`。
3. **[P0] 阶段二执行（`gpu04` 演示 Demo）**：完成 5 项服务器前置核验 → 本地构建前端 + 开发后端 4 常驻进程 + 模式 B 动态子进程管理器 + 用户态 PostgreSQL RLS & 哈希链审计 → **触发 Codex `split-verify` 安全与隔离审计** → 部署 `gpu04` 与跳板机受控转发 → 多设备实测彩排 + 打包本地 Windows 离线兜底包。

---

## 4. Unresolved Trade-offs Requiring User Decision

1. **`gpu04` 暴露演示端口的 HTTPS 证书来源与网络策略（对应实施计划书“事项 1”）**：
   - **Option A（推荐）**：`gpu04` Caddy 启用 HTTPS（优先使用可用域名/可信证书，暂无公开 CA 时用受控自签证书 + 演示设备预信任）+ 跳板机 `socat` 限定来源网段（会议室/校园网 CIDR）与演示时段按需开启。
   - **Option B**：暂无合法证书前先用 SSH 加密隧道彩排，待具备证书或明确白名单 CIDR 后再开放跳板机外部端口。

---

## 5. P2 Local Polish Appendix (Quarantined)

- `P035`、`P174`、`P176`：顺带明确单域名统一接入层的高可用要求及控制面短暂故障时的配置有效期边界。
- `T3R1C3`、`T4R2C1`、`T6R4C1`：顺手澄清“例外单设二级租户”与“启用自管首页”分别审批、独立控制。
- `T8R2C2`：明确 Ceph 预签名链接按统一域名受控文件路径签发，不泄露内网存储地址。
- 图 2：保持不重绘，避免无收益返工。

---

## 6. Round-by-Round Audit Trail

- **Round 1 (Blind Parallel `co-design`, `gpt-6.3-astra` `max`, read-only)**:
  - **Track A (Docs & Roadmap)**: 完整读取 `.docx`（181 段/10 表/5 图）、`增量设计`、`02-分析与比对` 与 `wording_scan.py`；定位全部旧域名段落与表 9 L2/L3 联动点；设计单域名路径体系与同源安全规则；设计第八章三节两表骨架，揪出 `109.5 vs 110.0` 人月差值、Cilium `v1beta1` 风险及达梦 RLS 注入时机超前问题。
  - **Track B (`gpu04` Demo & Deployment)**: 结合 `gpu04` (`10.0.0.15`, `conda`, `6.5 TB` `/data1/jgd`) 与跳板机 (`114.212.10.38`, `socat 1.7.3.3`) 实测事实，独立提出用户态 PostgreSQL（真 Schema/角色/RLS）、真实模式 B 动态子进程启停、双批次 1 秒重置、6 分 40 秒五幕剧本与四项不可压缩真能力，同时独立揪出 `P038/P046/P099` 及二级应用换签 4 处原稿缺口。
- **Round 2 (Delta Convergence & Red-Team Rebuttal, `gpt-6.3-astra` `max`, read-only)**:
  - 对 D1–D7 逐条交锋：`D1–D5`、`D7` 达成 `CONSENSUS`；Codex 精准纠偏表 9 0 基坐标、补齐“先换签后跳转”时序、核算图 3 `k9` 折线坐标 `(1050,1250)→(770,1250)→(770,1867)→(1944,1867)`；在 `D6` 上接受 4+N 进程拓扑但坚决驳回公网明文 HTTP 默认登录策略。Coordinator 采纳 Codex 的 D6 安全裁决并将证书策略提请用户拍板，实现全部 P0/P1 收敛。
- **Round 3 (Anti-Overengineering Audit & Scope Pruning, `gpt-6.3-astra` `max`, read-only)**:
  - 应用户追问“改动是否过大、有无多此一举”，对 `v0.1` 计划书开展逐项裁决：证实总工作量可由 `18–30` 人日压缩至 `8–14` 人日（降幅约 `54%`）。
  - **阶段一收敛**：正文/标题/目录由 `22` 处砍至 **`10` 处**（`P038/P044/P045/P046/P099/P104/P107/P127/P153/P172`），表格由 `11` 格砍至 **`2` 格**（`T7R1C2/T8R1C2`，撤回表 9 大改与 Ceph 强制代理），架构图仅改**图 1**（冻结图 2–图 5，撤回图 3 `k9` 折线重构与图 4 同义词重绘），第八章精简至约 `800–1,100` 字、三节一表（仅保留**表 11**）。
  - **阶段二收敛**：由 `4` 常驻进程 + `0–3` 动态池 + 多库多账号 + `6` 页 + 双批次秒切，瘦身为 **`1` 个模块化 FastAPI 应用 + `1` 个用户态 PostgreSQL（业务库双 Schema + `FORCE RLS` + 独立审计库）+ `1` 个真实按需启动模式 B 独占子进程 + `3` 个核心工作台 + 架构透视抽屉**，四项不可压缩真实能力零损失；同时提醒无公开 CA 证书时避免在陌生会议室电脑使用自签 HTTPS，优先自带笔记本走 SSH 加密隧道投屏并配离线高清录屏兜底。
  - 用户已批准按瘦身务实版推进。
- **Round 4 (`split-verify` Post-Edit Audit of Round 21 `.docx` & Fig 1, `gpt-6.3-astra` `max`, read-only)**:
  - **Initial Verdict**: `PASS_WITH_RISKS`（**P0: 0**；图 1 `2400×1596` 逐像素一致、无遮挡，图 2–5 与备份逐字节一致，`P032` 目录结束标记与 29 对书签完好，表 11 固定列宽 `8306 dxa` 正常）。
  - **Identified & Fixed (6 P1 + 5 prose polishes)**: ① `P038/P127` 明确仅业务门户请求核对路径与令牌一致；② `P045` 统一为跨租户切换“先核权、重新签发目标令牌、再跳转”并清零“泛域名”词；③ `P186` 区分网关与三道防线；④ `P194` 将“独占资源”收紧为“重型独占部署”并拆分四类演练各自验收目标；⑤ 修复 `39` 处重复 `w14:paraId`（总计 `545`、`remaining_dups=0`）；⑥ 落实全部 5 条中文润色建议（`P046/P099/P172/P184/T11R2C3`）。
  - **Final Status**: 复跑 `wording_scan.py` 全量 `BAN 0 处，soft 0 处`，7 项旧词全部 `0` 命中，阶段一收口通过（待用户 Word `Ctrl+A` → `F9` 刷新目录域至 `33` 项）。
- **Round 5 / 5b / 5c (`split-verify` Security & Architecture Audit of `gpu04` Demo, `read-only`)**:
  - **Round 5 Initial Verdict (`BLOCK`)**: 定位 `5` 项 P0（演示控制面无独立门禁、新租户跨区授权、模式 B 单槽位无归属保护、L2/L3 登记模式 B 却调模式 A、前端切身份可能残留旧数据）、`9` 项 P1 与 `4` 项 P2；已全部实施修补并重编前端 `dist/`、部署至 `gpu04`（启用 `demo_access.key` 门禁、`--no-access-log`、模式 B 跨租户 `409`、L2/L3 拦截 `svc-maint`、RLS 元数据与 `SQLSTATE 42501`/`TRUNCATE` 校验、审计链覆盖 `actor_name` 与 `created_at`）。
  - **Round 5b Delta (`BLOCK`)**: 核销 9 项，精准揪出冻结接口锁外判归属竞态（`P0-R1`）、URL `?k=` 进日志与 Cookie 存原口令、复算成功后 `loadAll()` 清空结果、L2/L3 表单缺复选框、`democtl.sh` 缺非空启动时间强校验等 6 项回归/残留。
  - **Round 5c Final Closure (`PASS_WITH_RISKS`, 无阻断项)**: 补齐 `stop_if_owner` 锁内条件回收与启动前租户状态二次核验、移除 URL `?k=` 并改签 `HttpOnly` JWT 演示会话 Cookie、强校验 `verify_csrf(..., require_bound=True)`、完善 `democtl.sh` `proc_starttime` 与 `/proc/<pid>/cmdline` 参数边界核验及前端 4 项修补；`gpu04` 连续 2 轮 `verify_e2e.py` 全量通过 `ALL_11_E2E_CHECKS_PASSED`（审计链 `104 → 139` 条连续递增）及 4 项定向回归通过、零孤儿进程、零 GPU 占用。剩余 4 项极端异常边界（测试脚本用真口令测 URL 失效、网络中断下互斥锁/旧视图与启动终止异常分支）登记为演示非阻断风险。
