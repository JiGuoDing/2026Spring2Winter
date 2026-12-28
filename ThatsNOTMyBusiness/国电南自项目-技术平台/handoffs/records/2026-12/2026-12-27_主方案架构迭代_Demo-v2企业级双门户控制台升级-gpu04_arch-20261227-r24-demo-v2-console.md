<!-- handoff-v1 {"artifacts":[{"mutability":"mutable","path":"交付物/Demo-v2企业级控制台升级改造计划书-v0.1.md","role":"report","sha256":"1af2332769fc30b181caddfae94f07ea77023d8c317a9c2170cfb928e579bdb9","size":10360},{"mutability":"mutable","path":".cowork/2026-12-27_demo-v2-console-design_codex-cowork.md","role":"report","sha256":"302261b178b7f8464e678edebdce681bfe3af957bbf2826dc823493729c5ce43","size":4942},{"mutability":"mutable","path":"demo/README.md","role":"deliverable","sha256":"e09c8eaeb866f3615dd967691d5b686e39f15ae900ae1eb5dbbaa714bda567dc","size":11925},{"mutability":"mutable","path":"demo/scripts/verify_e2e_v2.py","role":"repro-script","sha256":"fea67d495b9abc4f3db8c131537d8805f546e464592fd962d5ad6242d7d4093a","size":26847},{"mutability":"mutable","path":"demo/scripts/democtl.sh","role":"repro-script","sha256":"5cb18a0b0b941af93f3cbf6e2778ac0fefe1cb90d56e74f7dd31116093201257","size":11870},{"mutability":"mutable","path":"demo/backend/app/models_sql.py","role":"deliverable","sha256":"4b3eafca3db821b8c6ff21e68a3a64484afc6d415b8d01a40600e49dc929d13c","size":43864},{"mutability":"mutable","path":"demo/backend/app/onboarding.py","role":"deliverable","sha256":"ed93311ec9d2ae4a689dbad933fc7e35a71abc97887a0daa97d884d16f9436fa","size":34779},{"mutability":"mutable","path":"demo/backend/app/governance.py","role":"deliverable","sha256":"a8a96b07b43f574182ff3c99f529f76223a9f69dd16a0a786da0b87782489303","size":41064},{"mutability":"mutable","path":"demo/backend/app/security.py","role":"deliverable","sha256":"ca18da9a02b8a1d39e3c09eaa65738ff425634a3e042cd6ce608b493c3093b83","size":21759},{"mutability":"mutable","path":"demo/backend/app/mode_b_manager.py","role":"deliverable","sha256":"231092f1c15487506b8217dd67dec6d1303ce20d8b2a2be67ebaaa0add0345f0","size":11288},{"mutability":"mutable","path":"demo/backend/app/main.py","role":"deliverable","sha256":"2fe7e76abc20e3a4990e9e8c1b04befa045ebb7bb3658b9858dae8719eedbe07","size":60332},{"mutability":"mutable","path":"demo/frontend/src/App.vue","role":"deliverable","sha256":"c181c1b0c20bd58445ea32d809fe545002d230aa88ac326e3aca932e4da01561","size":21210}],"event":"2026-12-27","id":"arch-20261227-r24-demo-v2-console","kind":"live","open_items":[{"blocking":true,"id":"DOC-WORD-TOC","owner":"用户","status":"open","summary":"在 Microsoft Word 中打开主方案更新目录域（Ctrl+A 后按 F9，目录项应由 29 项刷新至 33 项），目视核查新版图 1、扩展为 4 列的表 9 以及新增第八章与表 11 的分页排版","trigger":"对外发审前"},{"blocking":true,"id":"GIT-PORTABLE-COMMIT","owner":"用户授权后执行","status":"open","summary":"待核查并将 1221/1225/1227 变更、demo/ v2 源码与交接记录纳入 Git，同时解耦 verify_v5.py 对临时布局目录及旧图 1 尺寸的依赖","trigger":"换机或归档前"},{"blocking":false,"id":"DEMO-NONBLOCKING-RISKS","owner":"后续演进","status":"deferred","summary":"保留的非阻断演示风险：极端并发下阶段二异步回调与冻结竞态（租户级拦截仍有效）、E2E 模式 B 审计断言未限定当轮序号、以及少量极端网络中断分支，升级试点服务前按需补强","trigger":"从演示原型升级为试点服务前"},{"blocking":false,"id":"ARCH-ABC-INVENTORY","owner":"业务方与接入团队","status":"deferred","summary":"既有业务子系统、集团既有独立业务系统与外部应用的模式 A/B/C 归属（含模式 C 跳转/代理方式）盘点后录入 service_catalog_item","trigger":"子系统接入盘点阶段"},{"blocking":false,"id":"ARCH-KMS-CHOICE","owner":"架构与安全团队","status":"deferred","summary":"K8s Secret 与平台密钥托管服务的现场具体产品选型与对接口径","trigger":"详细设计与部署阶段"},{"blocking":false,"id":"ARCH-PENDING-COMP","owner":"研发团队","status":"deferred","summary":"阶段一开通失败退回 Pending 及先写库后触发编排的补偿细节（当前沿用现行架构口径）","trigger":"控制面实现阶段"},{"blocking":false,"id":"FIG4-THREE-TBD","owner":"架构师","status":"open","summary":"核对图 4 任务书遗留的 3 项架构师确认事项（数据域绑定执行主体等）是否已随 v5 定稿关闭","trigger":"下次图 4 迭代或评审确认时"},{"blocking":false,"id":"ARCHIVE-WITH-MIGRATIONS","owner":"用户授权后执行","status":"deferred","summary":"归档 1219/1220/1221/1225/1227 过程副本前须同步写入 handoffs/migrations.json，避免打断历史记录校验","trigger":"决定清理过程副本时"},{"blocking":false,"id":"FIG6-CH7-TOPO-OPTIONAL","owner":"用户决策","status":"deferred","summary":"第六至八章默认不硬加图；若面向集团或省公司领导及运维评审，优先仅在第七章（一）补 1 张轻量《集团—区域—场站三级部署拓扑图》","trigger":"准备领导或运维专项评审前"}],"parents":["arch-20261227-r23-doc-demo-refinement"],"recorded":"2026-12-27T21:51:50+08:00","resolved_items":[],"roles":{"author":"antigravity+codex","executor":"antigravity","reviewer":"codex(gpt-6.3-astra/high)","verification":"Codex Round 6 split-verify PASS (P0:0 P1:0 P2:0) + gpu04 20-group E2E (842 audit events) + direct PG WITH CHECK 42501 + restart preservation + headless Edge B1-B11 + wording_scan"},"session":"2026-12-27 Round 24 Demo v2 企业级控制台升级与 Codex 终审 PASS 收口","sources":["交付物/Demo-v2企业级控制台升级改造计划书-v0.1.md",".cowork/2026-12-27_demo-v2-console-design_codex-cowork.md","demo/README.md","demo/scripts/verify_e2e_v2.py","demo/scripts/democtl.sh","tools/wording_scan.py","session:2026-12-27 用户确认升级 Demo v2（弹窗交互、真实省份、左侧导航模块解耦、企业级外观），先沉淀计划书再执行 M0–M3，经多轮 Codex split-verify 修复收口"],"status":"待Word核验与收尾","summary":"完成多租户演示原型 v2 企业级控制台全面升级：深蓝顶栏与 7+5 左侧目录导航、通用 Modal/Drawer 与三步建档向导、江苏/山东/四川真实省份基线（10 租户/6 资源池/12 模板/11 服务/6 预设身份）、旁路库 tenant_platform_v2 零损共存；经 Codex 四轮 split-verify 闭环全部 3 项 P0 与 P1 缺陷，最终获得 DEMO_V2_VERDICT PASS（P0 为 0，P1 为 0，P2 为 0），并通过 20 组增强版 E2E 与无头 Edge 11 组检查全量实测。","task":"主方案架构迭代","title":"Demo v2企业级双门户控制台升级、gpu04旁路部署及Codex终审PASS收口"} -->
# Demo v2企业级双门户控制台升级、gpu04旁路部署及Codex终审PASS收口

**主方案架构迭代** · 待Word核验与收尾 · 当次 · [返回索引](../../README.md)

事件 2026-12-27　记录 2026-12-27T21:51:50+08:00

完成多租户演示原型 v2 企业级控制台全面升级：深蓝顶栏与 7+5 左侧目录导航、通用 Modal/Drawer 与三步建档向导、江苏/山东/四川真实省份基线（10 租户/6 资源池/12 模板/11 服务/6 预设身份）、旁路库 tenant_platform_v2 零损共存；经 Codex 四轮 split-verify 闭环全部 3 项 P0 与 P1 缺陷，最终获得 DEMO_V2_VERDICT PASS（P0 为 0，P1 为 0，P2 为 0），并通过 20 组增强版 E2E 与无头 Edge 11 组检查全量实测。

前序　[Codex双路终审收敛、主方案与Demo第23轮精修及五幕实测收口](2026-12-27_主方案架构迭代_Codex双路终审收敛-主方案与Demo第23轮_arch-20261227-r23-doc-demo-refinement.md)

来源　2026-12-27 Round 24 Demo v2 企业级控制台升级与 Codex 终审 PASS 收口

角色　author: antigravity+codex · executor: antigravity · reviewer: codex(gpt-6.3-astra/high) · verification: Codex Round 6 split-verify PASS (P0:0 P1:0 P2:0) + gpu04 20-group E2E (842 audit events) + direct PG WITH CHECK 42501 + restart preservation + headless Edge B1-B11 + wording_scan

## 本次增量

完成 Demo v2 升级（M0–M3）：重构前端为深蓝顶栏 + 7+5 左侧目录导航 + 通用 Modal/Drawer 与三步建档向导，零外网 CDN、零虚构地名；落地 tenant_platform_v2 旁路库（10 个真实省份基线租户、6 个资源池含 SD/SC L2、12 套模板、11 项服务、6 个预设身份 + 3 名普通目录人员）；经 Codex Round 3–6 四轮独立 split-verify 闭环全部 3 项 P0 与全部 P1/P2，最终 DEMO_V2_VERDICT: PASS（P0: 0, P1: 0, P2: 0）。

## 截至本阶段的任务状态

gpu04（127.0.0.1:18090，PID 1653582）稳定运行 Demo v2，与旧版 tenant_platform（6 租户完整无损）及 tenant_audit（842 事件，含 v1 hd01ne0001 链 10 行）共存；本机 SSH 隧道持续在线。全部 20 组增强版 E2E、重启状态保留（资源池/冻结/模板/用户）、直连 PG WITH CHECK 42501 及无头 Edge [B1]–[B11] 均已通过。主方案 Word 未改动，仍待用户执行目录域刷新。工作区未提交 Git。

## 下一步与验收

1. 领导汇报演示：直接访问本机 http://127.0.0.1:18090/admin/（跨电脑可用 demo/scripts/connect_demo.ps1 或 .sh），按 demo/README.md 6 分钟五幕剧本演示。2. Word 目录刷新：按 DOC-WORD-TOC 在 Word 中全选按 F9 更新目录域至 33 项。3. Git 提交：经用户授权后按 GIT-PORTABLE-COMMIT 统一提交。

## 依据

- [Demo-v2企业级控制台升级改造计划书-v0.1.md](../../../交付物/Demo-v2企业级控制台升级改造计划书-v0.1.md)
- [2026-12-27_demo-v2-console-design_codex-cowork.md](../../../.cowork/2026-12-27_demo-v2-console-design_codex-cowork.md)
- [README.md](../../../demo/README.md)
- [verify_e2e_v2.py](../../../demo/scripts/verify_e2e_v2.py)
- [democtl.sh](../../../demo/scripts/democtl.sh)
- [wording_scan.py](../../../tools/wording_scan.py)
- 会话证据　2026-12-27 用户确认升级 Demo v2（弹窗交互、真实省份、左侧导航模块解耦、企业级外观），先沉淀计划书再执行 M0–M3，经多轮 Codex split-verify 修复收口

## 产出与快照

| 路径 | 角色 | 可变性 | 大小 | SHA256 |
|---|---|---|---|---|
| [Demo-v2企业级控制台升级改造计划书-v0.1.md](../../../交付物/Demo-v2企业级控制台升级改造计划书-v0.1.md) | report | mutable | 10360 | 1af2332769fc |
| [2026-12-27_demo-v2-console-design_codex-cowork.md](../../../.cowork/2026-12-27_demo-v2-console-design_codex-cowork.md) | report | mutable | 4942 | 302261b178b7 |
| [README.md](../../../demo/README.md) | deliverable | mutable | 11925 | e09c8eaeb866 |
| [verify_e2e_v2.py](../../../demo/scripts/verify_e2e_v2.py) | repro-script | mutable | 26847 | fea67d495b9a |
| [democtl.sh](../../../demo/scripts/democtl.sh) | repro-script | mutable | 11870 | 5cb18a0b0b94 |
| [models_sql.py](../../../demo/backend/app/models_sql.py) | deliverable | mutable | 43864 | 4b3eafca3db8 |
| [onboarding.py](../../../demo/backend/app/onboarding.py) | deliverable | mutable | 34779 | ed93311ec9d2 |
| [governance.py](../../../demo/backend/app/governance.py) | deliverable | mutable | 41064 | a8a96b07b43f |
| [security.py](../../../demo/backend/app/security.py) | deliverable | mutable | 21759 | ca18da9a02b8 |
| [mode_b_manager.py](../../../demo/backend/app/mode_b_manager.py) | deliverable | mutable | 11288 | 231092f1c154 |
| [main.py](../../../demo/backend/app/main.py) | deliverable | mutable | 60332 | 2fe7e76abc20 |
| [App.vue](../../../demo/frontend/src/App.vue) | deliverable | mutable | 21210 | c181c1b0c20b |

## 未决与已关闭事项

### 未决事项

- `DOC-WORD-TOC` [open · 阻塞] 在 Microsoft Word 中打开主方案更新目录域（Ctrl+A 后按 F9，目录项应由 29 项刷新至 33 项），目视核查新版图 1、扩展为 4 列的表 9 以及新增第八章与表 11 的分页排版（责任方：用户；触发：对外发审前）
- `GIT-PORTABLE-COMMIT` [open · 阻塞] 待核查并将 1221/1225/1227 变更、demo/ v2 源码与交接记录纳入 Git，同时解耦 verify_v5.py 对临时布局目录及旧图 1 尺寸的依赖（责任方：用户授权后执行；触发：换机或归档前）
- `DEMO-NONBLOCKING-RISKS` [deferred · 非阻塞] 保留的非阻断演示风险：极端并发下阶段二异步回调与冻结竞态（租户级拦截仍有效）、E2E 模式 B 审计断言未限定当轮序号、以及少量极端网络中断分支，升级试点服务前按需补强（责任方：后续演进；触发：从演示原型升级为试点服务前）
- `ARCH-ABC-INVENTORY` [deferred · 非阻塞] 既有业务子系统、集团既有独立业务系统与外部应用的模式 A/B/C 归属（含模式 C 跳转/代理方式）盘点后录入 service_catalog_item（责任方：业务方与接入团队；触发：子系统接入盘点阶段）
- `ARCH-KMS-CHOICE` [deferred · 非阻塞] K8s Secret 与平台密钥托管服务的现场具体产品选型与对接口径（责任方：架构与安全团队；触发：详细设计与部署阶段）
- `ARCH-PENDING-COMP` [deferred · 非阻塞] 阶段一开通失败退回 Pending 及先写库后触发编排的补偿细节（当前沿用现行架构口径）（责任方：研发团队；触发：控制面实现阶段）
- `FIG4-THREE-TBD` [open · 非阻塞] 核对图 4 任务书遗留的 3 项架构师确认事项（数据域绑定执行主体等）是否已随 v5 定稿关闭（责任方：架构师；触发：下次图 4 迭代或评审确认时）
- `ARCHIVE-WITH-MIGRATIONS` [deferred · 非阻塞] 归档 1219/1220/1221/1225/1227 过程副本前须同步写入 handoffs/migrations.json，避免打断历史记录校验（责任方：用户授权后执行；触发：决定清理过程副本时）
- `FIG6-CH7-TOPO-OPTIONAL` [deferred · 非阻塞] 第六至八章默认不硬加图；若面向集团或省公司领导及运维评审，优先仅在第七章（一）补 1 张轻量《集团—区域—场站三级部署拓扑图》（责任方：用户决策；触发：准备领导或运维专项评审前）
