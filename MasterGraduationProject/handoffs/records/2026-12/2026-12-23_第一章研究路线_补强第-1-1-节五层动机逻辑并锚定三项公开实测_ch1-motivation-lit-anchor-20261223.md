<!-- handoff-v1 {"artifacts":[{"mutability":"mutable","path":"thesis/ch1/第一章_改后初稿_第六版.md","role":"deliverable","sha256":"37886c0063ae32234051a7028d1143f62a131dfb556220bf9ff6777cd665bb80","size":88678},{"mutability":"mutable","path":"design/research/第一章第六版_导师意见修订_2026-12-22/check_chapter.py","role":"repro-script","sha256":"7b28eccc55d41f8a098c3fdb844ab8a4d161dd2c17532b28d412e2b47a47f8a5","size":4837},{"mutability":"mutable","path":"design/research/第一章第六版_导师意见修订_2026-12-22/修改与复核.md","role":"report","sha256":"54dda96227c67b2c0d4f7d75c10fe0843a4b5b9b88ee754689b6236a9f8cb481","size":26542},{"mutability":"mutable","path":"design/research/第一章第六版_导师意见修订_2026-12-22/SHA256SUMS.txt","role":"report","sha256":"c88f7206a5045ec470e7360b552be37d9fecc3692b8d503e3e41ffdeb7a9d0cb","size":6819}],"event":"2026-12-23","id":"ch1-motivation-lit-anchor-20261223","kind":"revision","open_items":[{"blocking":false,"id":"ch1-v6-citations","status":"deferred","summary":"第 1.0 节仍为绪论素材，引用沿用已有编号，待全论文整合时核对外部文献与编号。","trigger":"全论文合稿阶段"},{"blocking":false,"id":"ch1-v6-layout","status":"deferred","summary":"尚未按学校模板终排，需核对公式、表宽、图号、图中文字和分页。","trigger":"学位论文套模板终排"},{"blocking":false,"id":"ch1-v6-archive-hashes","status":"open","summary":"旧交接 chapter-v6-20261221 锁定两份后被更新的同路径材料，默认全库证据检查报错。旧字节已由第 1.1 节改写前快照逐项核实。"}],"parents":["ch1-workload-refactor-bird-extval-20261223"],"recorded":"2026-12-23T11:49:10+08:00","resolved_items":[],"roles":{"author":"user + antigravity","executor":"antigravity","reviewer":"codex (read-only ephemeral)","verification":"check_chapter.py (3 PASS, 55 sealed, 13 notes)"},"sources":["session:作者反思 BIRD 复用机会较少后确认采纳方案 1（第 1.1 节文献定量锚定，不开新公开集实验），并要求五层动机逻辑自然贴切、无 AI 味、无英文直译、表达克制严谨","https://www.vldb.org/pvldb/vol17/p3694-saxena.pdf","https://www.microsoft.com/en-us/research/uploads/prod/2018/03/cloudviews-sigmod2018.pdf","https://arxiv.org/pdf/2403.02694"],"status":"第 1.1 节动机文献锚定与学术行文精修通过全部门禁（55 项封存），第一章可随时封板转入第二章","summary":"按方案 1 在第 1.1 节补入 Amazon Redshift（PVLDB 2024）、微软 SCOPE（SIGMOD 2018）与 MeanCache（IPDPS 2025）三项公开实测观测及配套脚注，并按 Codex 只读复核重写生硬段落、收紧引用与脚注口径，零改动 1.2–1.5 及全部图表数据。","task":"第一章研究路线","title":"补强第 1.1 节五层动机逻辑并锚定三项公开实测文献"} -->
# 补强第 1.1 节五层动机逻辑并锚定三项公开实测文献

**第一章研究路线** · 第 1.1 节动机文献锚定与学术行文精修通过全部门禁（55 项封存），第一章可随时封板转入第二章 · 修订 · [返回索引](../../README.md)

事件 2026-12-23　记录 2026-12-23T11:49:10+08:00

按方案 1 在第 1.1 节补入 Amazon Redshift（PVLDB 2024）、微软 SCOPE（SIGMOD 2018）与 MeanCache（IPDPS 2025）三项公开实测观测及配套脚注，并按 Codex 只读复核重写生硬段落、收紧引用与脚注口径，零改动 1.2–1.5 及全部图表数据。

前序　[完成工作负载重命名、1.4.1 三层重组与 BIRD 外部验证嵌入](2026-12-23_第一章研究路线_完成工作负载重命名-1-4-1-三层重组与-BI_ch1-workload-refactor-bird-extval-20261223.md)

角色　author: user + antigravity · executor: antigravity · reviewer: codex (read-only ephemeral) · verification: check_chapter.py (3 PASS, 55 sealed, 13 notes)

## 本次增量

完成第 1.1 节五层动机逻辑补强与学术行文精修（仅更新主稿、`check_chapter.py` 与 `修改与复核.md` 三份文件，其余 52 项封存哈希零改动）：

1. **新增公开实测文献锚定（`[^ch1-real-reuse]`）**：引入 Amazon Redshift（PVLDB 2024，17(11)：3694–3706，DOI 10.14778/3681954.3682031：半数集群约 80% 查询在规范化后与此前查询完全相同）、微软 SCOPE（SIGMOD 2018：191–203，DOI 10.1145/3183713.3190656：近 40% 日常分析作业与其他作业存在部分计算重叠）和 MeanCache（IPDPS 2025：1298–1310，DOI 10.1109/IPDPS64566.2025.00117：20 名 ChatGPT 用户超过 2.7 万条请求中平均约 31% 与同一用户此前请求语义相近），明确各自适用范围且不直接折算为本文基准命中率。
2. **Codex 只读复核精修**：重写新增段消除“……侧”与套话，删除 Redshift 中无直接共现统计支持的“数据变化与重复同时发生”表述，简化 SCOPE 并删去次要“用户实体”统计，修正 MeanCache“同一用户此前提交”“各参与者比例均值”与“学术环境中招募的用户样本”；理顺第 3 层到第 4 层过渡，避免在表 1-1 与图 1-1 中暗示已测得加速或统计显著性（“显著压低”改为“减少”），前移 60.52% 配对含更新生效前请求的说明，并在 `[^ch1-opportunity]` 补全 `13,036/36,024` 与 `9,492/35,756`，在 `[^ch1-case]` 与 `[^ch1-risk]` 精准化表述。
3. **门禁同步**：`check_chapter.py` 脚注断言由 12 增至 13；重封 `SHA256SUMS.txt`（更新 3 项，55 项全通过）。

## 截至本阶段的任务状态

第一章第六版已完整形成“五层动机链（真实复用机会文献锚定 → 外部耗时收益 → 多粒度对象 → 语义/滞后/更新正确性难点＋BIRD 外部校验 → 有限容量分区浪费与价值/空间耦合）→ 方法 1.2–1.3 → 三组受控/真机主实验＋BIRD 补充表（表 1-4）”闭环：

- **校验状态**：`check_chapter.py` 退出码 `0`，三条 PASS 全通过（19 标题、9 表、8 图、11 式、4 定义、3 算法、13 脚注、55 项封存）；全部编辑文件为纯 UTF-8/LF。
- **未改动边界**：第 1.0、1.2–1.5 节、全部 9 张表格、8 张图件、全部实验数值、`experiments/public_ext_val/` 与历史快照均未改动。
- **工作树状态**：未执行 `git commit` 或 `git push`。
- **第二章定位**：第二章为硕士学位论文学术科研章节（非工程实现）。

## 下一步与验收

1. 如需版本库留档，由作者确认提交当前第一章与 `experiments/public_ext_val/` 隔离目录改动。
2. 建议第一章在此封板，直接转入**第二章学术科研工作**（研究问题、文献缺口、形式化建模与实验设计）。
3. 合稿与套模板阶段统一处理 `ch1-v6-citations` 与 `ch1-v6-layout`。

## 依据

- 会话证据　作者反思 BIRD 复用机会较少后确认采纳方案 1（第 1.1 节文献定量锚定，不开新公开集实验），并要求五层动机逻辑自然贴切、无 AI 味、无英文直译、表达克制严谨
- <https://www.vldb.org/pvldb/vol17/p3694-saxena.pdf>
- <https://www.microsoft.com/en-us/research/uploads/prod/2018/03/cloudviews-sigmod2018.pdf>
- <https://arxiv.org/pdf/2403.02694>

## 产出与快照

| 路径 | 角色 | 可变性 | 大小 | SHA256 |
|---|---|---|---|---|
| [第一章_改后初稿_第六版.md](../../../thesis/ch1/第一章_改后初稿_第六版.md) | deliverable | mutable | 88678 | 37886c0063ae |
| [check_chapter.py](../../../design/research/第一章第六版_导师意见修订_2026-12-22/check_chapter.py) | repro-script | mutable | 4837 | 7b28eccc55d4 |
| [修改与复核.md](../../../design/research/第一章第六版_导师意见修订_2026-12-22/修改与复核.md) | report | mutable | 26542 | 54dda96227c6 |
| [SHA256SUMS.txt](../../../design/research/第一章第六版_导师意见修订_2026-12-22/SHA256SUMS.txt) | report | mutable | 6819 | c88f7206a504 |

## 未决与已关闭事项

### 未决事项

- `ch1-v6-citations` [deferred · 非阻塞] 第 1.0 节仍为绪论素材，引用沿用已有编号，待全论文整合时核对外部文献与编号。（触发：全论文合稿阶段）
- `ch1-v6-layout` [deferred · 非阻塞] 尚未按学校模板终排，需核对公式、表宽、图号、图中文字和分页。（触发：学位论文套模板终排）
- `ch1-v6-archive-hashes` [open · 非阻塞] 旧交接 chapter-v6-20261221 锁定两份后被更新的同路径材料，默认全库证据检查报错。旧字节已由第 1.1 节改写前快照逐项核实。
