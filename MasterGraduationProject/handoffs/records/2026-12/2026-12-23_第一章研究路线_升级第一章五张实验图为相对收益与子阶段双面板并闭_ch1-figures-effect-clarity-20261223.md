<!-- handoff-v1 {"artifacts":[{"mutability":"mutable","path":"thesis/ch1/第一章_改后初稿_第六版.md","role":"deliverable","sha256":"ffbd9687f016218b81ee9ad8b9710997292a088da43ad51211a773a95e67c2a9","size":93579},{"mutability":"mutable","path":"design/research/第一章第六版_导师意见修订_2026-12-22/plot_data.py","role":"repro-script","sha256":"e5869077c1156dd9eca548a75c731af2503e582bfc7ce34c96ecd0c42bf6a5a1","size":15602},{"mutability":"mutable","path":"design/research/第一章第六版_导师意见修订_2026-12-22/plot_charts.py","role":"repro-script","sha256":"37f09e863133d9cbcf08ff7e8a3bed3021571ac9e60934b235c677df37c69f2e","size":20739},{"mutability":"mutable","path":"design/research/第一章第六版_导师意见修订_2026-12-22/修改与复核.md","role":"report","sha256":"5d483fe6ca38b61595b58509bd86df08809010777be88541bbca83afbcdb2fad","size":33307},{"mutability":"mutable","path":"design/research/第一章第六版_导师意见修订_2026-12-22/SHA256SUMS.txt","role":"report","sha256":"b228993f33b9ec4a5a5c52589cf28bbd99b15a6af9af1f9e0e15ca9db5bda6a7","size":6819}],"event":"2026-12-23","id":"ch1-figures-effect-clarity-20261223","kind":"revision","open_items":[{"blocking":false,"id":"ch1-v6-citations","status":"deferred","summary":"第 1.0 节仍为绪论素材，引用沿用已有编号，待全论文整合时核对外部文献与编号。","trigger":"全论文合稿阶段"},{"blocking":false,"id":"ch1-v6-layout","status":"deferred","summary":"尚未按学校模板终排，需核对公式、表宽、图号、图中文字和分页。","trigger":"学位论文套模板终排"},{"blocking":false,"id":"ch1-v6-archive-hashes","status":"open","summary":"旧交接 chapter-v6-20261221 锁定两份后被更新的同路径材料，默认全库证据检查报错。旧字节已由第 1.1 节改写前快照逐项核实。"}],"parents":["ch1-lab-style-figures-20261223"],"recorded":"2026-12-23T15:16:07+08:00","resolved_items":[],"roles":{"author":"user + antigravity + codex","executor":"antigravity","reviewer":"codex (brainstorm + read-only 5-image final audit)","verification":"audit_pdf_text (8/8 PASS, data min 7.0pt) + audit_figure_collisions (8/8 0 fail/0 warn) + audit_panel_alignment (5/5 0 fail/0 warn) + check_chapter.py (3 PASS, 55 sealed)"},"sources":["session:作者反馈图 1-5 等绝对值柱图难看出方法差距并要求头脑风暴，确认图 1-5 采用方案 A（相对 LRU 的时延降幅与误用变化，同时保留其他基线）、图 1-6 改为相对 LRU 的四预算多基线对比、图 1-8 拆双面板及图 1-4/图 1-7 增加关键标注，继续停在第一章等待审阅","thesis/ch1/figures/v6-revised/chart-data.json","design/research/第一章第六版_导师意见修订_2026-12-22/实验设计.md"],"status":"图 1-4 至图 1-8 效果清晰度升级与 Codex 终审闭环通过全部门禁（55 项封存），暂停等待作者审阅第一章实验部分","summary":"保持柱状图零基线规范，将图 1-5 与图 1-6 升级为以 LRU 为零基线且保留全部竞争基线的相对收益对比图，将图 1-8 拆分为后端访问时间与交付时间构成双面板，为图 1-4 与图 1-7 增补核心标注，并闭环 Codex 终审全部 1 项 MAJOR 与 3 项 MINOR，全部 QA 与章节门禁通过。","task":"第一章研究路线","title":"升级第一章五张实验图为相对收益与子阶段双面板并闭环终审"} -->
# 升级第一章五张实验图为相对收益与子阶段双面板并闭环终审

**第一章研究路线** · 图 1-4 至图 1-8 效果清晰度升级与 Codex 终审闭环通过全部门禁（55 项封存），暂停等待作者审阅第一章实验部分 · 修订 · [返回索引](../../README.md)

事件 2026-12-23　记录 2026-12-23T15:16:07+08:00

保持柱状图零基线规范，将图 1-5 与图 1-6 升级为以 LRU 为零基线且保留全部竞争基线的相对收益对比图，将图 1-8 拆分为后端访问时间与交付时间构成双面板，为图 1-4 与图 1-7 增补核心标注，并闭环 Codex 终审全部 1 项 MAJOR 与 3 项 MINOR，全部 QA 与章节门禁通过。

前序　[重绘第一章五张实验图为课题组多基线风格并完成终审精修](2026-12-23_第一章研究路线_重绘第一章五张实验图为课题组多基线风格并完成终审_ch1-lab-style-figures-20261223.md)

角色　author: user + antigravity + codex · executor: antigravity · reviewer: codex (brainstorm + read-only 5-image final audit) · verification: audit_pdf_text (8/8 PASS, data min 7.0pt) + audit_figure_collisions (8/8 0 fail/0 warn) + audit_panel_alignment (5/5 0 fail/0 warn) + check_chapter.py (3 PASS, 55 sealed)

## 本次增量

完成第一章五张实验图（图 1-4 至图 1-8）的清晰度升级与 Codex 只读终审问题闭环（精确更新 21 份预期文件，图 1-1 至图 1-3、plot_style.py、全部 7 张原主数据表及另外 34 项封存哈希零改动）：

1. **图 1-5（方案 A，六方法完整对照）**：改为以 LRU 为虚线零基线的双面板分组柱图，横向保留同估值固定分区、覆盖包 GDSF、重算成本改进、无条件优先淘汰与组合改进五种策略，左面板展示相对平均前台时延降幅（组合改进附 95% 分块配对区间），右面板展示相对 LRU 的误用变化；补标标准高成本档重算成本改进极小负值 -0.06%。
2. **图 1-6（四预算五方法对照）**：改为以 LRU 为虚线零基线的相对平均前台时延降幅分组柱图，横向保留同估值固定分区、覆盖包 GDSF、重算成本改进（与图 1-5 颜色一致）及组合改进（附 95% 配对区间）；图注收紧表述，明确多样表达紧预算下组合改进（23.0839%）与覆盖包 GDSF（23.2410%）和重算成本改进（23.0955%）接近，两档中等预算为四策略最高，宽预算略高于 LRU。
3. **图 1-8（双面板拆分）**：左面板展示四种重执行方法的累计后端访问时间（从 0 起绘，相对增强依赖图下降 21.02%），右面板保留累计交付时间堆叠构成（模型等待占 86.8%，总降幅 2.88%）。
4. **图 1-4 与图 1-7 关键标注**：图 1-4 仅标注原反馈门控与联合判定数值（三处蓝色标签微右移消除橙柱边缘贴近）；图 1-7 在合计组补齐总调用数与降幅（-22.2% / -18.6%）。
5. **终审与验收**：Codex 核对 136 个柱体与分段、12 组区间与 7 份源哈希（0 CRITICAL），全部 1 项 MAJOR 与 3 项 MINOR 已闭环。全套 QA 通过：audit_pdf_text 8/8 PASS（数据图 >=7.0 pt），audit_figure_collisions 8/8 0 fail/0 warn，audit_panel_alignment 5/5 0 fail/0 warn，check_chapter.py 退出码 0（三条 PASS 全通过）。

## 截至本阶段的任务状态

第一章第六版五张实验图已完成相对收益与子阶段双面板升级，零重跑实验，未改动冻结核心文件、原始实验结果、图 1-1 至图 1-3 或全部 7 张原主数据表数值。

- **校验状态**：check_chapter.py 三条 PASS 全通过（19 标题、9 表、8 图、11 式、4 定义、3 算法、13 脚注、55 项封存）；全部图形自动化 QA 为 0 fail, 0 warn。
- **未提交改动**：未执行 git commit 或 git push。
- **第二章备忘**：第二章为学位论文学术科研章节，不是 Flink Agents 工程实现。
- **暂停点**：继续停在第一章，等待作者审阅和确认第 1.4 节与五张升级图件，暂不进入第二章。

## 下一步与验收

1. 等待作者审阅升级后的图 1-4 至图 1-8 及对应正文，按反馈微调或拍板封板。
2. 第一章拍板后，再确认是否执行 Git 提交及何时启动第二章学术科研章节规划。

## 依据

- 会话证据　作者反馈图 1-5 等绝对值柱图难看出方法差距并要求头脑风暴，确认图 1-5 采用方案 A（相对 LRU 的时延降幅与误用变化，同时保留其他基线）、图 1-6 改为相对 LRU 的四预算多基线对比、图 1-8 拆双面板及图 1-4/图 1-7 增加关键标注，继续停在第一章等待审阅
- [chart-data.json](../../../thesis/ch1/figures/v6-revised/chart-data.json)
- [实验设计.md](../../../design/research/第一章第六版_导师意见修订_2026-12-22/实验设计.md)

## 产出与快照

| 路径 | 角色 | 可变性 | 大小 | SHA256 |
|---|---|---|---|---|
| [第一章_改后初稿_第六版.md](../../../thesis/ch1/第一章_改后初稿_第六版.md) | deliverable | mutable | 93579 | ffbd9687f016 |
| [plot_data.py](../../../design/research/第一章第六版_导师意见修订_2026-12-22/plot_data.py) | repro-script | mutable | 15602 | e5869077c115 |
| [plot_charts.py](../../../design/research/第一章第六版_导师意见修订_2026-12-22/plot_charts.py) | repro-script | mutable | 20739 | 37f09e863133 |
| [修改与复核.md](../../../design/research/第一章第六版_导师意见修订_2026-12-22/修改与复核.md) | report | mutable | 33307 | 5d483fe6ca38 |
| [SHA256SUMS.txt](../../../design/research/第一章第六版_导师意见修订_2026-12-22/SHA256SUMS.txt) | report | mutable | 6819 | b228993f33b9 |

## 未决与已关闭事项

### 未决事项

- `ch1-v6-citations` [deferred · 非阻塞] 第 1.0 节仍为绪论素材，引用沿用已有编号，待全论文整合时核对外部文献与编号。（触发：全论文合稿阶段）
- `ch1-v6-layout` [deferred · 非阻塞] 尚未按学校模板终排，需核对公式、表宽、图号、图中文字和分页。（触发：学位论文套模板终排）
- `ch1-v6-archive-hashes` [open · 非阻塞] 旧交接 chapter-v6-20261221 锁定两份后被更新的同路径材料，默认全库证据检查报错。旧字节已由第 1.1 节改写前快照逐项核实。
