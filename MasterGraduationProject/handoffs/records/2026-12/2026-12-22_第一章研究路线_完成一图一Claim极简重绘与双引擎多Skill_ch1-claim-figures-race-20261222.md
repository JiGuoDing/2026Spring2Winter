<!-- handoff-v1 {"artifacts":[{"mutability":"mutable","path":"thesis/ch1/第一章_改后初稿_第六版.md","role":"deliverable","sha256":"2be83b6d9f463ec852204811594ee964cb3e6cbdb7667537b001b3e573039991","size":79628},{"mutability":"mutable","path":"design/research/第一章第六版_导师意见修订_2026-12-22/plot_style.py","role":"repro-script","sha256":"65fe55db3d24946a7d3faff7959b31c3a9e2c3b15cc4d2cc03a6159f514f4488","size":3196},{"mutability":"mutable","path":"design/research/第一章第六版_导师意见修订_2026-12-22/plot_charts.py","role":"repro-script","sha256":"f07205d3d34460c15640a110bff49ec5c539a0397df30869a5fa81035e4e890b","size":13537},{"mutability":"mutable","path":"design/research/第一章第六版_导师意见修订_2026-12-22/schematics.py","role":"repro-script","sha256":"2279f24b5470f5373285acaa993bfd438b27bcca6ef89a599c25e58fc95bd4aa","size":19751},{"mutability":"mutable","path":"design/research/第一章第六版_导师意见修订_2026-12-22/修改与复核.md","role":"report","sha256":"ebaf0debd7e6d09f09317989e0364c1dfd5a2f7450644fb9f7a3455c9952cd96","size":22375},{"mutability":"mutable","path":"design/research/第一章第六版_导师意见修订_2026-12-22/SHA256SUMS.txt","role":"report","sha256":"49092edb04d529a1b1311cba5cdc4b884e4f987b9def3a1453ad14832e814f9d","size":6184},{"mutability":"mutable","path":"thesis/ch1/figures/v6-revised/chart-data.json","role":"report","sha256":"19516f5aafd5fa9e2fb809c04dbba082fe3f9ef6a8ce8079fa7aa111111d9020","size":17312},{"mutability":"immutable","path":"design/research/第一章第六版_导师意见修订_2026-12-22/before-claim-figures.zip","role":"snapshot","sha256":"09c3338f9db2a0dbdcf8f00ac01301031fcca3aba8535345e939a435dc50c4cf","size":5418828}],"event":"2026-12-22","id":"ch1-claim-figures-race-20261222","kind":"revision","open_items":[{"blocking":false,"id":"ch1-v6-citations","status":"deferred","summary":"第 1.0 节仍为绪论素材，引用沿用已有编号，待全论文整合时核对外部文献与编号。","trigger":"全论文目录和参考文献表确定后"},{"blocking":false,"id":"ch1-v6-layout","status":"deferred","summary":"尚未按学校模板终排，需核对公式、表宽、图号、图中文字和分页。","trigger":"论文终排时"},{"blocking":false,"id":"ch1-v6-archive-hashes","status":"open","summary":"旧交接 chapter-v6-20261221 锁定两份后被更新的同路径材料，默认全库证据检查报错。旧字节已由第 1.1 节改写前快照逐项核实。","trigger":"执行全项目交接证据检查或跨机同步时"}],"parents":["ch1-storyline-figures-params-20261222"],"recorded":"2026-12-22T19:07:10+08:00","resolved_items":[],"roles":{"author":"Antigravity","executor":"Antigravity (Matplotlib T1/T2 + SVG schematics + unified production polish) + Codex (ReportLab T3/T4)","reviewer":"Antigravity + Codex (independent anonymous C1-C4 visual blind review)","verification":"audit_svg_schematic、audit_pdf_text、audit_figure_collisions、audit_panel_alignment、check_chapter.py三项门禁（50项SHA256SUMS）及逐字一致性核对"},"sources":["session:用户对既有数值图提出“更简洁、一图一Claim、具备明确横纵坐标”的优化要求，确认全面重构6张定量图并轻量化修正fig1-2/1-3（方案A）、移出冗余数据至表格、由Antigravity与Codex盲评共识后一步到位渲染封存（方式A），并在验收后触发 /session-handoff。","顶会论文讲故事工作手册.md","design/research/第一章第六版_导师意见修订_2026-12-22/README.md","design/research/第一章第六版_导师意见修订_2026-12-22/修改与复核.md","design/research/第一章第六版_导师意见修订_2026-12-22/before-claim-figures.zip"],"status":"一图一Claim八图重绘与盲评选优通过全部门禁，待决定是否提交或转入第二章","summary":"基于多Skill双引擎赛马与匿名交叉盲评完成第一章6张定量图（恢复完整L型坐标轴与向外刻度、去除网格与斜纹）和2张轻量化示意图重构，8/8碰撞检查与字号审计0 fail/0 warn，check_chapter三项通过（50项封存）。","task":"第一章研究路线","title":"完成一图一Claim极简重绘与双引擎多Skill盲评选优"} -->
# 完成一图一Claim极简重绘与双引擎多Skill盲评选优

**第一章研究路线** · 一图一Claim八图重绘与盲评选优通过全部门禁，待决定是否提交或转入第二章 · 修订 · [返回索引](../../README.md)

事件 2026-12-22　记录 2026-12-22T19:07:10+08:00

基于多Skill双引擎赛马与匿名交叉盲评完成第一章6张定量图（恢复完整L型坐标轴与向外刻度、去除网格与斜纹）和2张轻量化示意图重构，8/8碰撞检查与字号审计0 fail/0 warn，check_chapter三项通过（50项封存）。

前序　[完成超参数形式化与重命名、科研级八图重绘及叙事主线精修](2026-12-22_第一章研究路线_完成超参数形式化与重命名-科研级八图重绘及叙事主_ch1-storyline-figures-params-20261222.md)

角色　author: Antigravity · executor: Antigravity (Matplotlib T1/T2 + SVG schematics + unified production polish) + Codex (ReportLab T3/T4) · reviewer: Antigravity + Codex (independent anonymous C1-C4 visual blind review) · verification: audit_svg_schematic、audit_pdf_text、audit_figure_collisions、audit_panel_alignment、check_chapter.py三项门禁（50项SHA256SUMS）及逐字一致性核对

## 本次增量

在前序 ch1-storyline-figures-params-20261222 基础上完成第一章全部 8 张图件的“一图一 Claim”极简重构、多 Skill 双引擎匿名盲评选优与统一规范封存（修订前 33 份相关文件已封存至 design/research/第一章第六版_导师意见修订_2026-12-22/before-claim-figures.zip）：

### 1. 多 Skill 双引擎独立赛马与盲评共识
- 诊断发现旧版定量图隐藏了四条坐标轴线且刻度长度为 0，同时单图塞入过多与表格重复的维度（如 fig1-5 达 56 柱、fig1-6 达 32 柱）。
- Antigravity 使用 Matplotlib 独立生成轨道 1（figure-designer 经典轨）与轨道 2（paper-spine-figures 替代轨），Codex 使用 ReportLab 矢量引擎独立生成轨道 3（nature-figure 轨）与轨道 4（paper-spine-figures + ars-codex 审图视角轨），共 24 张定量候选图及 2 张轻量化机制示意图。
- 全量候选通过自动化硬门禁后打乱匿名编号（C1–C4），双方独立按百分制盲评定案：
  - 图 1-1（fig1-1-risk）：单面板竖向分组柱图（6 柱，AG 92 / Codex 94 一致）
  - 图 1-2：精简双层纯矢量架构图（Codex 91，移除外虚线框与章节标签，“外部只读源”直连算法 1-2，外绕琥珀虚线实现零交叉，算法 1-3 作用于四对象框，补标“查候选回答”）
  - 图 1-3：精简对齐成本替代示意（Codex 95，去除底部冗余公式框，弱化未变块，统一 Δ_p / Δ_s 下标）
  - 图 1-4：双面板水平哑铃图（AG 93 / Codex 91–95，兼顾图型多样性，左右位移直显改写流误用反转）
  - 图 1-5：4 条件双面板分组柱图（AG 93 / Codex 93 一致，56 柱精简为 8 柱，统一双色图例：常规档深蓝 / 高成本档灰，含 95% 区间）
  - 图 1-6：常规档相对统一池 LRU 的正负竖向分组柱图（AG 95 / Codex 94 一致，8 柱，显式 y=0 线）
  - 图 1-7：全部 18 个受控事件的离散频数柱图（AG 94 / Codex 96 一致，4 柱：0 次→12 个、1–3 次→6 个）
  - 图 1-8：2 柱竖向堆叠交付构成图（AG 95 / Codex 91，综合 186 vs 179 胜出，后端访问置底共享零基线并直显 86.84% 模型等待占比）

### 2. 统一规范渲染、去网格化与正文最小同步
- 更新 plot_style.py、plot_charts.py 与 schematics.py，统一 167.6 mm 印刷宽度、完整 L 型坐标轴（0.8 pt）、向外主刻度（3.5 pt）、克制色板（深蓝/青绿/中性灰/赭橙），去除粗糙斜纹与背景网格。
- 正文 thesis/ch1/第一章_改后初稿_第六版.md 仅同步 8 条图注与 3 处旧图视觉编码指代；全部 7 张数据表、19 个标题、11 个公式、4 个定义、3 段算法、11 条脚注与 chart-data.json 内 14 项数据源哈希逐字未动。
- 临时赛马目录已移出项目工作区归档至会话外部目录，项目内无残留。

## 截至本阶段的任务状态

现行权威主稿为 thesis/ch1/第一章_改后初稿_第六版.md（UTF-8 无 BOM，纯 LF），图件位于 thesis/ch1/figures/v6-revised/（8 图 SVG/PDF/PNG 共 24 份及 chart-data.json）。全部图件通过专项 QA：audit_svg_schematic 2/2 PASS、audit_pdf_text 8/8 PASS（定量图 ≥7.5 pt，示意图 ≥5.5 pt）、audit_panel_alignment 2/2 0 fail/0 warn、audit_figure_collisions 8/8 LITERAL 0 fail/0 warn。check_chapter.py 三项门禁全部 PASS，SHA256SUMS.txt 封存 50 项。Git 仍处于 main 分支基点 549a3b7，工作区含未提交改动及 4 份新增不可变快照（before-order-and-headings.zip、before-params-and-naming.zip、before-nature-figures.zip、before-claim-figures.zip），未执行 git commit 或 git push。未修改 dataset/、exp_motivation/、六个 v0.3.0 冻结核心文件、sim/results/、docs/operations/、verify_results.py 或并行会话文件（docs/advisor_sync_2026-12-21/、顶会论文讲故事工作手册.md）。未重跑正式实验、未实测三项机制集成端到端加速比、未按学校最终模板排版、未重核既有文献出版信息。sim/results/result_key_v2_20261221/ 下大压缩日志仍被 .gitignore 忽略。

## 下一步与验收

1. 作者审阅 thesis/ch1/figures/v6-revised/ 下 8 张最终成图及第一章全部未提交改动，确认后决定是否执行 Git 提交；如需复核压缩日志可运行 python -B design/research/第一章第六版_导师意见修订_2026-12-22/verify_results.py。
2. 推进第二章工程实现：围绕 design/ch2/第一章_路径承诺缓存设计规格_2026-12-04.md 核对 Flink Agents 现有工程代码边界，制定第二章实现与实验验收计划（执行前继续咨询 Codex 只读意见）。
3. 后期合稿收口：待全论文目录确定后合并第 1.0 节绪论并统一核对文献（ch1-v6-citations），按学校模板终排公式/图表/分页（ch1-v6-layout）。保持 dataset/、exp_motivation/ 与六个 v0.3.0 冻结核心文件原位不动。

## 依据

- 会话证据　用户对既有数值图提出“更简洁、一图一Claim、具备明确横纵坐标”的优化要求，确认全面重构6张定量图并轻量化修正fig1-2/1-3（方案A）、移出冗余数据至表格、由Antigravity与Codex盲评共识后一步到位渲染封存（方式A），并在验收后触发 /session-handoff。
- [顶会论文讲故事工作手册.md](../../../顶会论文讲故事工作手册.md)
- [README.md](../../../design/research/第一章第六版_导师意见修订_2026-12-22/README.md)
- [修改与复核.md](../../../design/research/第一章第六版_导师意见修订_2026-12-22/修改与复核.md)
- [before-claim-figures.zip](../../../design/research/第一章第六版_导师意见修订_2026-12-22/before-claim-figures.zip)

## 产出与快照

| 路径 | 角色 | 可变性 | 大小 | SHA256 |
|---|---|---|---|---|
| [第一章_改后初稿_第六版.md](../../../thesis/ch1/第一章_改后初稿_第六版.md) | deliverable | mutable | 79628 | 2be83b6d9f46 |
| [plot_style.py](../../../design/research/第一章第六版_导师意见修订_2026-12-22/plot_style.py) | repro-script | mutable | 3196 | 65fe55db3d24 |
| [plot_charts.py](../../../design/research/第一章第六版_导师意见修订_2026-12-22/plot_charts.py) | repro-script | mutable | 13537 | f07205d3d344 |
| [schematics.py](../../../design/research/第一章第六版_导师意见修订_2026-12-22/schematics.py) | repro-script | mutable | 19751 | 2279f24b5470 |
| [修改与复核.md](../../../design/research/第一章第六版_导师意见修订_2026-12-22/修改与复核.md) | report | mutable | 22375 | ebaf0debd7e6 |
| [SHA256SUMS.txt](../../../design/research/第一章第六版_导师意见修订_2026-12-22/SHA256SUMS.txt) | report | mutable | 6184 | 49092edb04d5 |
| [chart-data.json](../../../thesis/ch1/figures/v6-revised/chart-data.json) | report | mutable | 17312 | 19516f5aafd5 |
| [before-claim-figures.zip](../../../design/research/第一章第六版_导师意见修订_2026-12-22/before-claim-figures.zip) | snapshot | immutable | 5418828 | 09c3338f9db2 |

## 未决与已关闭事项

### 未决事项

- `ch1-v6-citations` [deferred · 非阻塞] 第 1.0 节仍为绪论素材，引用沿用已有编号，待全论文整合时核对外部文献与编号。（触发：全论文目录和参考文献表确定后）
- `ch1-v6-layout` [deferred · 非阻塞] 尚未按学校模板终排，需核对公式、表宽、图号、图中文字和分页。（触发：论文终排时）
- `ch1-v6-archive-hashes` [open · 非阻塞] 旧交接 chapter-v6-20261221 锁定两份后被更新的同路径材料，默认全库证据检查报错。旧字节已由第 1.1 节改写前快照逐项核实。（触发：执行全项目交接证据检查或跨机同步时）
