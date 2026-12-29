# 主方案第八章润色、图 6 增补与写作规范沉淀 — Codex Cowork Verdict

| Field | Value |
|---|---|
| **Date** | `2026-12-29` |
| **Mode & Tier** | `co-design` + `split-verify` · `Standard` |
| **Domain Profile** | Design & RFC / 文档结构与语言打磨 |
| **Target Scope** | `交付物/多租户平台架构设计方案.docx`、`交付物/多租户平台原型系统实战演示讲解手册-v0.2.md`、`tools/fig_v5/gen_fig4_v5.py`、`tools/fig_v5/gen_fig6_v5.py`、`q:\workspace\2026Spring2Winter\AGENTS.md`、`tools/wording_scan.py` |
| **Models & Reasoning** | Antigravity Coordinator × Codex（继承本机 `config.toml` 默认模型与最高推理档） |
| **Rounds & Status** | 2 轮规划收敛完成（待执行后追加独立盲审复核） · `CONVERGED` |

---

## 1. Executive Verdict

经 Round 1（Track A 第八章重构与图 6 设计、Track B 全篇红队体检与 Word XML 安全审计）及 Round 2 收敛复核，双方达成一致：本轮严格控制改动边界，隔离第 1–7 章 90 余处非必要 P2 润色，集中完成第八章重构与建议化、图 6 新增、图 4 三处存量文字微调、13 处生硬词与 10 处跨章一致性/语病修复、`v0.2` 讲解手册同步、根目录 `AGENTS.md` 永久规范沉淀以及 `wording_scan.py` 扩展升级。原文档 `image1/2/3/5` 原始字节 MD5 全程锁定，目录由缺失第八章的 29 项刷新至完整的 33 项。

---

## 2. P0 / P1 Dispute Resolution Table

| ID | Sev | Issue | Initial Tension | Decisive Evidence / Reversal | Final Call & Status |
|---|---|---|---|---|---|
| `D1` | `P0` | 全篇改稿边界 | Track B 列出 90+ 处第 1–7 章 P2 润色；Track A 仅动第八章与直接关联段 | 用户要求聚焦第八章与同类生硬词，避免大面积重写已定稿章节；但 `P119/P152/T9R5C2/T9R5C4/P161/P178/P180/T6R6C3/T8R6C2/T10R2C1` 等属跨章矛盾或明显语病 | **SYNTHESIZED** (`CONSENSUS`)：隔离 P2 泛化改写，精准修复指定生硬词与 P1 问题；`P178` 改为「（三）租户级运行观测」；`T11R2C4` 明确不影响已就绪且无前置依赖的服务 |
| `D2` | `P0` | 图 4 存量用语处理 | Track A 建议同步改图 4 三处；Track B 建议原五图 MD5 全锁定不动 | 正文 `P131` 清理「兜底」后若邻图 4 仍写「引擎兜底」会图文矛盾；Round 2 实测三处替换文字宽 `270/300/270 px`，右边距 `192/162/192 px`，三处外像素零差异 | **CONSENSUS**：同步更新图 4 三处文字为「第四步　存储层校验」「校验：存储层再拦一道」「设备档案、功率曲线」，锁定图 1/2/3/5 原始 MD5 |
| `D3` | `P0` | 第八章（三）与表 11 末列文体 | Track A 采用问句式标题；Track B 主张正式技术方案陈述式 | 主方案为正式架构设计文档，陈述式建议更专业且避免替业务方设硬性关卡，同时保留达梦/金仓连接池、国产中间件隔离、故障影响等真实技术风险 | **CONSENSUS**：采用正式陈述句；章题「八、平台建设与演进路径」，8(1)「现有系统的沿用与改造」，表 11 末列「阶段目标与关注重点」，8(3)「试点验证与上线建议」（开篇+3 条陈述建议） |
| `D4` | `P1` | Word 目录刷新与 XML 保护 | 直接用脚本改 XML 不会刷新页码；用 Word COM 保存可能重压缩图片 | 实测本机 `WordCOM=True`；现稿目录缓存仅 29 项（缺第八章 4 项），正文标题 33 项，`settings.xml` 已有 `updateFields=true` | **SYNTHESIZED** (`CONSENSUS`)：在工作副本用 COM 依次 `Update()` → `Repaginate()` → `UpdatePageNumbers()` → 保存导出 PDF；若图片字节有变化则无损回填原始 PNG 字节；严格保留 `P32` 分节符、图 3 尺寸、图 4/5 既有 `docPr.id` 与表 11 列宽 |
| `D5` | `P1` | 永久写作规范与扫描器升级 | 需永久拦截「利旧/纳管/台账/兜底/收口」等词，但不能误报「平台账号」「闭环控制」「睿思数智底座」 | Round 2 预扫描发现现稿与手册尚存 33 处 `BAN`（主方案 18、手册 12、图 4 共 3），原正则 `台账(?!号\|户\|单\|本\|务\|目)` 会漏报「台账本身/单独」 | **SYNTHESIZED** (`CONSENSUS`)：根目录 `AGENTS.md` 追加 6 条通用中文写作规范；`wording_scan.py` 支持 `.docx`/`.json`，采用 `台账(?![号户])`、`闭环(?!控制\|调节)` 并覆盖废弃准入条款变体，移除旧 `SOFT` 重复词 |

---

## 3. Actionable Next Steps

1. **[P0]** 写入 `AGENTS.md` 规范与升级 `tools/wording_scan.py`。
2. **[P0]** 修改 `tools/fig_v5/gen_fig4_v5.py` 并新建 `tools/fig_v5/gen_fig6_v5.py`，输出 300 DPI PNG 与 JSON 并视觉核查。
3. **[P0]** 备份主方案 `.docx` 后在工作副本完成全量安全编辑、嵌图与 Word COM 刷新目录，渲染 PDF 关键页视觉核查后覆盖正式文件。
4. **[P0]** 同步 `交付物/多租户平台原型系统实战演示讲解手册-v0.2.md`，保持演示步骤、边界标签与组件版本不变。
5. **[P0]** 运行 `tools/fig_v5/verify_r33_docx.py` 与 `tools/wording_scan.py`，要求全项 `PASS` 且 `BAN 0 处`。
6. **[P0]** 执行 Round 3 只读独立盲审，确认 `R33_VERDICT: PASS | P0: 0, P1: 0`。

---

## 4. Verification & Post-Execution Audit

- **原图无损与新图核验**：
  - `word/media/image1.png`：`1c1bf9204e267fb43dec884c34faa1c2`（与 1229 改前副本逐字节一致）
  - `word/media/image2.png`：`dc51ca14cc92cb7033d032ec62dc533d`（与 1229 改前副本逐字节一致）
  - `word/media/image3.png`：`be68d0acc6b7f4c248c04bc1696a0fef`（与 1229 改前副本逐字节一致）
  - `word/media/image5.png`：`67ab2e199f9de0fc6084c8015f19deff`（与 1229 改前副本逐字节一致）
  - `word/media/image4.png`：`0cc1db58c42b4ab670849715e2ec56b6`（`2400×1579 @ 300 DPI`，仅三处改字差异 `8784 px` / `bbox=(1898,645,2167,1398)`，通过 v5 A1–A6）
  - `word/media/image6.png`：`39f06230eff7b381b196b569e936817c`（`2400×800 @ 300 DPI`，`5184000×1728000 EMU`，三期标题统一为「三期　加强隔离」，通过 v5 A1–A6）
- **Word 结构与自动化验收（`tools/fig_v5/verify_r33_docx.py`）**：`VERIFY_R33_DOCX OVERALL: ALL_PASS`（退出码 `0`）；`w:updateFields='true'` 已补回、`docPr.id` 精确 `[1,2,3,5,4,6]` 并经 `rId8–rId13` 映射至 `image1–6`、图 3 `wp:extent/a:ext` 未改、481 个 `w14:paraId` 唯一、33 个标题 + 33 项完整目录（单页第 2 页）+ 33 个有效 `PAGEREF` 书签、0 处书签错误、6 个图题 + 11 个表题 = 17 个 `Caption`、11 表 72 行 263 单元格、表 11 列宽 `1450/1950/2556/2350 dxa` 完好。
- **分页与 PDF 视觉复核**：Microsoft Word COM 刷新目录并导出 33 页 PDF；第 2 页完整容纳 33 项目录，第 22 页图 4 清晰，第 31 页完整承载第八章引言与 8(1)–8(2) 正文（无单字折行），第 32 页同页完整呈现图 6、图题、表题与三行表 11，第 33 页完整呈现 8(3) 三条建议。
- **口径与文风扫描（`tools/wording_scan.py`）**：
  - 直接传入主方案 `.docx`、`v0.2` 手册、`fig4_v5_r33.json`、`fig6_v5_final.json`：扫描 4 文件、错误 0、`BAN 0`、`soft 0`（退出码 `0`）；
  - 兼容 `--ext .docx,.json` 与 `--ext=.docx,.json`，缺失路径/损坏 JSON/空 `texts` 负例均如实报错退出 `1`；四项合法词组零误报，六项禁用样例全命中且支持同处重复计数。
- **Codex 独立盲审（两轮 `split-verify`）**：
  - R1：`R33_VERDICT: FAIL | P0: 0, P1: 3, P2: 9`（查出 `v0.2` 手册 L170 遗留「内核强拦截」、L127 加演 B 误引旧表 11、`wording_scan.py` 参数解析与异常处理缺陷，以及 `P64`/`P135`/`P156`/断行/校验器强化等 P2）。
  - 修复全部 3 项 P1 与 6 项主要 P2 后复审，R2：`R33_VERDICT: PASS | P0: 0, P1: 0, P2: 3`。
  - 随后按用户要求一并修正剩余 3 项 P2（现 `P64` 鉴权顺序统一为「限流 → 租户上下文注入 → RBAC 鉴权 → 数据库 RLS」；现 `P135` 区分存储层限制与集群层默认拒绝网络策略；图 6 与表 11 `T11R4C1` 三期名称统一为工整对称的「三期　加强隔离」）。**R3 终审：`R33_VERDICT: PASS | P0: 0, P1: 0, P2: 0`**（第 22 页图 4 未移位，第 32 页图 6 与表 11 同页完整，`verify_r33_docx.py` `ALL_PASS`，`wording_scan.py` `BAN 0 / soft 0`）。

---

## 5. P2 Local Polish Appendix (Quarantined)

- 主方案第一至七章其余约 90 处非硬性文风微调（本轮按边界隔离，不影响技术准确与用户要求）。

---

## 6. Round-by-Round Audit Trail

- **Round 1 (Blind Divergence)**：Track A（只读审阅全部 196 段与 11 表）提交第八章改写定稿、图 6 `2400×800` 设计、`AGENTS.md` 与 `wording_scan.py` 建议；Track B 红队排查出 `P161` 断链、手册 `L175–176` 八项准入残留、Word 目录缺第八章（29→33 项）、图 3/4/5 XML 保护细节与 10 项跨章一致性/语病问题。
- **Round 2 (Delta Debate)**：围绕 5 项 P0/P1 争议收敛裁决，实测验证图 4 三处改字像素边距与差异为零，锁定 `verify_r33_docx.py` 独立基准与 Word COM 安全更新流程，用户审阅批准后转入执行。
