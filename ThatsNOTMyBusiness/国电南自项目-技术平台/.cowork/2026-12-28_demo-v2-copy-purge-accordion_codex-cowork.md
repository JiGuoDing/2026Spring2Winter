# Round 31：Demo v2 页面精简与可展开交互优化 — Codex Cowork 决策记录

| Field | Value |
|---|---|
| **Date** | `2026-12-28` |
| **Mode & Tier** | `co-design` + `critique-debate` · `Standard`（2 轮收敛） |
| **Domain Profile** | Enterprise Prototype UX, Information Architecture & Data Consistency |
| **Target Scope** | `demo/backend/app/metering.py`、`demo/frontend/src/*`、`交付物/多租户平台原型系统实战演示讲解手册-v0.2.md` |
| **Models & Reasoning** | Antigravity Coordinator × Codex `gpt-6.3-astra`（`reasoning_effort=ultra`，只读冷启动） |
| **Rounds & Status** | 2 轮 · `CONVERGED`（用户确认实施） |

---

## 1. Executive Verdict

围绕用户提出的「去掉低信息熵口号、去掉功能复述副标、合理扩展可展开列表」三项要求，经 Codex 双路盲审（Track A 全站文案/页头对齐/手册联动、Track B 展开交互架构/宽屏窄屏预算/口径一致性）及 Round 2 收敛评审，达成 `R31_PLAN_CONVERGENCE: CONVERGED`。确定执行：**10 处功能副标与口号清理 + `.page-head` 垂直居中 + A/B/C/D/E 五项克制交互扩展 + `metering.py` 最小分项字段透出 + 4 项现存小缺陷修复 + 手册 `v0.2` 精准同步**。

---

## 2. P0 / P1 Dispute & Discovery Ledger

| ID | Sev | Issue | Key Evidence | Final Call & Status |
|---|---|---|---|---|
| `D1` | `P1` | 可展开交互扩展范围与布局约束 | `1280×800` 总览半卡净宽约 `452px`；`AdminQuotas` 双列原位展开易同行拉伸留白；`AdminTenants` 先过滤后排树会丢父行；Python `round(1.125, 2) = 1.12` vs JS `(1.125).toFixed(2) = 1.13` | 采纳 A+B+C+D+E 五项：总览左右独立展开、配额页点击池卡联动筛选下方明细表、租户页默认全展开并分离匹配集与展示行、成本页由后端透出三项费用与单价；其余页面否决扩张（`CONSENSUS`） |
| `D2` | `P0` | Round 30 技术信息保留边界与两处措辞反例 | `models_sql.py:1123–1133,1292–1302` 明确 L0 为共享命名空间、L1 为独立命名空间与 ResourceQuota；`onboarding.py:357–362` 在 26/34 时申请 9 核仍会被拦截 | 删除侧栏技术页脚与 `XrayDrawer` 副标，保留压缩后 1 行技术底注；`AdminQuotas` 定稿为「演示容量 · 超出池容量时，新建拦截，存量调额经审批转运维」、L1「共享集群，按命名空间与配额隔离」、L2「独占物理节点池，核心应用独立部署」（`SYNTHESIZE`） |
| `D3(a)` | `P2` | 总览待处理表末列混放时间与错误 | `AdminOverview.vue:179,190,199` | 表头由「时间」改为「时间 / 说明」（`CONSENSUS`） |
| `D3(b)` | `P1` | 独立自管横幅硬编码 `(L2)` 及冻结单位被误标独立自管 | `TenantHome.vue:188,200–201,255–263`、`main.py:857–865`、`v0.2:106` | 横幅改为「二级单位独立自管，默认不纳入省公司代管范围。」；下属不可进入按钮按 `accessible → status !== 'Active' → self_managed_enabled → access_note` 4 分支顺序渲染，兼顾冻结正确提示与靖江手册原句（`SYNTHESIZE`） |
| `D3(c)` | `P2` | `QuotaAdjustModal` `adminHint` 死分支 | `QuotaAdjustModal.vue:72,83–96,177,204–206,209` | 清理全部不可达 `adminHint` 分支，保留管理端直提与租户端预检（`CONSENSUS`） |

---

## 3. Round-by-Round Audit Trail

- **Round 1（只读并行双轨）**：
  - Track A（`scratch/codex-cowork/20261228_r31_copy_purge_accordion/track_a_out.md`）：清点 18 个 Vue 文件文案，识别 10 处可删功能副标、2 处口号、`.page-head` `2px` 居中偏差、成本页 3 处重复说明、手册第 `90`/`138` 行依赖与 4 处既有措辞问题。
  - Track B（`scratch/codex-cowork/20261228_r31_copy_purge_accordion/track_b_out.md`）：论证 A+B 双向独立展开对账（江苏 `38 = 26 + 12`）、归档过滤一致性、C 联动优于原地展开、D 筛选保父行及幂等展开新增父省、E 后端透出三项费用反例及 14 项双分辨率验收矩阵。
- **Round 2（收敛裁决）**：`scratch/codex-cowork/20261228_r31_copy_purge_accordion/r2_converge_out.md` 逐项核实源码反例并收口 D1–D3，输出 `R31_PLAN_CONVERGENCE: CONVERGED`。

---

## 4. Implementation `split-verify` Closure

- **R1 终审（`task-2995`，只读冷启动）**：`R31_VERDICT: FAIL | P0: 0, P1: 3, P2: 6`。确认后端 `metering.py` 仅新增 8 行、SQL/公式/路由/Schema 与冻结边界全部未变、23 项禁词与按钮嵌套零命中、D2/D3 及手册 L21/32/43–44/90/115/138/158/196 全部核对通过、7 张截图目检无异常。检出 3 项 P1（`P1-01` `AdminQuotas` 运维工单接口单独失败无警示、`P1-02` `task-2911.log` 末尾内联整数分对账触发 403 未留证、`P1-03` 双分辨率矩阵未在 `1280×800` 完整执行全量交互且未发真实 `Tab`）与 6 项 P2。
- **修复与部署**：
  - 修复 `P1-01`（`AdminQuotas.vue` 拆分 `ticketsErr` 与 `ticketsLoaded`，区分首载失败/刷新失败/空列表）；
  - 修复 `P2-01`（总览与成本页改为条件 `:aria-controls` 消除悬空引用）、`P2-02`（整行及进度条区域支持点击展开/收起，按钮 `@click.stop`）、`P2-03`（`AdminQuotas` 清除筛选后焦点回归对应池按钮）、`P2-04`（`AdminTenants` 改用 `pendingRevealIds` Set 防连续建档覆盖）、`P2-05`（`AdminOverview` 补 `round2()` 消除浮点尾差），并补 `ProgressBar.vue` `.progress-bar-root` 类名；
  - 重建部署至 `gpu04`（`PID=2532679`，`index-DzCnJFCy.js` 306334 B / `index-BY_gz3Ms.css` 22588 B，`backup-r30/` 留存，本地 `18090` SSH 隧道恢复在线）；
  - 独立运行并保存整数分对账日志 `scratch/r31_metering_cent_check.log`（`METERING_CENT_CHECK_PASSED items=7 grand_total=3314.37 total_cents=331437 bankers_rounding_75=1.12`）；
  - 参数化 `verify_browser_r31_ui.mjs` 补齐 `1440×900` 与 `1280×800` 双份全量矩阵（`scratch/r31_matrix_1440x900.log` 与 `scratch/r31_matrix_1280x800.log`），两套均输出 `ALL_R31_UI_BROWSER_CHECKS_PASSED`、`maxTopDiff=0`、37 字长名称 `overflow=0px`、页头居中 `diff=0`、零控制台/页面报错。
- **R2 聚焦复核（`task-3031`，只读）**：`R31_VERDICT: FAIL | P0: 0, P1: 1, P2: 3`。确认 `P1-01`、`P1-02`、`P2-02`、`P2-04`、`P2-05` 已核销且零回归，仅余 `P1-03` 需补 `1280×800` 全量交互证据。
- **R3 最终核销（`task-3048`，只读）**：**`R31_VERDICT: PASS | P0: 0, P1: 0, P2: 3`**。`P1-03` 核销通过；保留 3 项非阻断历史/轻度 P2（`P2-01` 租户树按钮无 `aria-controls`、`P2-03` 公共 `Drawer.vue` 历史焦点管理、`P2-06` `App.vue` 历史身份卡按钮内含 `div`）。
- **其他验证**：24 组 E2E（`task-2911.log`）`ALL 24 ENHANCED V2 E2E CHECK GROUPS PASSED.`（`3121` 审计事件）；`wording_scan.py` 扫描计划书、决策记录与手册 `v0.2` 结果 `BAN 0 / soft 0`。
