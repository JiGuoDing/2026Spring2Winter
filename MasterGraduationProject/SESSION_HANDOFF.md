# 第五版第一章交接 · gpu04 远程工具与重算成本感知 GDSF

## 60 秒接续摘要

**已确认完成 gpu3090 数据迁移、gpu04 双环境部署、实验三业务查询接入和受控联调。正式论文证据仍沿用第五版。** 用户要求“先完成迁移、部署和联调，暂不重跑正式实验”。截至交接，规模化环境没有运行正式大模型自主或短流实验，没有待接管的批处理任务。保持两套服务运行。

- **目标与验收已确认**　本机负责实验编排和缓存，经 SSH 在 gpu04 执行真实 SQL 与知识库检索。单请求为主，并发为补充。18 个受控事件、176 次 SQL 比对、46 步关键证据核对和 288 次计量请求通过。只测到了工具层收益。详见[联调报告](docs/operations/gpu04_scale_20261216/RESULTS.md)和[使用与回退](docs/operations/gpu04_scale_20261216/README.md)。
- **接手顺序**　先读[项目入口](README.md)和[协作规则](AGENTS.md)，按第 9 节离线复核，核实部署后向用户报告。下一步是否重跑正式实验待确认。不要把其他协作者的演示稿任务或设计钩子混入本任务。
- **已确认的审计冲突**　新旧清单各自通过。统一审计要求实验三两份现行源码与接入远程工具前完全一致，导致两个审计入口均报错。第 7 节记录了具体范围。不得按报错回退远程功能或重写历史快照。
- **研究边界**　第 1–8 节保留第五版研究基线与审计入口。第 9–11 节记录远程后端、测量边界和接续步骤。新的远程耗时不能覆盖历史正式结果，也不能重复套用生产组件折算。

| 核验项 | 已确认的交接现场 |
|---|---|
| 时间与范围 | 2026-12-16 15:37，Asia/Shanghai（UTC+8）。Codex 会话 `01a2778b-f34d-7a23-95b1-4809162a0b84`，覆盖当前会话与第五版研究基线 |
| 工作树 | 本机 Git 工作树 `Q:\workspace\2026Spring2Winter`，项目子目录 `MasterGraduationProject`。文内相对路径和命令均以项目目录为准。分支 main，提交 `d49c07fce289f42b5583d67eb26a6a6f244a083b` |
| 未提交状态 | 项目内 `git status --short -- .` 为 12 条已修改、35 条未跟踪记录，目录合并计数。包括既有论文与仿真工作、交接、实验三引擎和运行器。第 9 节的 9 个远程辅助脚本及 docs/operations 仍未跟踪。仓库其他项目也有改动，不要统一暂存、清理或回滚。换机仅检出 HEAD 会缺失交付物 |
| 目标环境 | Windows 11、PowerShell 7.6.9、Python 3.14.10，numpy 2.5.4、tokenizers 0.23.3、onnxruntime 1.32.0。gpu04 用户环境 Python 3.13.5。换机需保留未提交成果及本地实验数据，单独配置获准使用的 SSH 别名。只交接服务名，禁止传递凭据 |

以下研究记录除明确标注的建议、假设、历史方案和未知项外，均为用户已确认的选择或有链接证据的结果。正式实验的历史记录与本次复核范围分别列明。

## 1. 当前正式基线

**已确认采用改进 GDSF。** 第五版容量调度根据查询难度和中间结果驻留情况估计重算成本，沿用覆盖包计频。用户已确认先补齐固定分区实验，再统一改稿。原路径估值、更新折扣和独立估值属于历史对照。无需重新决定是否切换。

[第五版第一章](thesis/ch1/第一章_改后初稿_第五版.md)的第 1.2.1、1.3.1、1.4.3 节及图 1-2 至图 1-5、讨论与小结对应现行方案。方法选择、消融、分阶段归因与局限见[里程碑](design/research/第五版第一章_重算成本感知GDSF研究基线里程碑_2026-12-15.md)。具体比较条件见[实验设计](design/research/第五版第一章_实验设计_2026-12-11.md)。

## 2. 新旧证据如何区分

| 证据 | 位置 | 适用范围 |
|---|---|---|
| 现行实验二 | [七策略逐流与汇总](sim/results/v5_gdsf/summary.csv) · [结果目录](sim/results/v5_gdsf/) | 三条流各 15,000 次请求、200 次更新。每个策略 45,000 次请求，21 组共 315,000 条记录 |
| 切换前的第五版 | [归档说明](design/archive/第五版路径估值基线_2026-12-15/说明.md) · [原正文](design/archive/第五版路径估值基线_2026-12-15/thesis/ch1/第一章_改后初稿_第五版.md) · [原交接](design/archive/第五版路径估值基线_2026-12-15/SESSION_HANDOFF.md) | 原版路径估值与更新折扣，五策略共 15 组。原结果留在 [v5_ch1](sim/results/v5_ch1/) |
| 机制探索 | [轻量路径](design/research/实验二_轻量路径估值验证_2026-12-15/README.md) · [独立估值和 GDSF](design/research/实验二_独立估值与GDSF补充对照_2026-12-15/README.md) · [贡献分摊](design/research/实验二_复用贡献分摊GDSF验证_2026-12-15/README.md) · [成本改造](design/research/实验二_GDSF场景改造验证_2026-12-15/README.md) | 保存候选和不占优结果。正式方案对应 avoided，未叠加按块分摊或历史频次恢复 |

## 3. 实验二的两项结论

[预算锁](sim/results/v5_ch1/v5_budget_lock.json)为 1,064,695 B。相同改进 GDSF 的固定分区按原配额独立维护四个老化时钟，统一池共用一个时钟。七组策略使用相同门控与实际失效处理。

| 比较 | 平均前台时延（ms） | 降幅 | 不安全复用次数 | 模拟正确数 |
|---|---:|---:|---:|---:|
| 相同算法，固定分区到统一池 | 2,185.66 → 1,735.18 | 20.61% | 2,136 → 2,244 | 40,765 → 40,661 |
| 相同统一池，覆盖包 GDSF 到改进 GDSF | 1,784.48 → 1,735.18 | 2.76% | 2,242 → 2,244 | 40,665 → 40,661 |

两项降幅分母不同，不能相加。同池工具执行从 4,512 次降至 2,647 次，其中复杂聚合从 1,348 次降至 266 次。回答生成多 177 次。合并 P95 从 6,732.47 到 6,732.46 ms。仅按难度估计工具耗时已降低 2.38%，再修正回答平均少 6.82 ms，但一次标定分离检查中仅分组反而快 0.40 ms。

## 4. 复现范围与工作区

- 工作区基于 main 的 d49c07fce289f42b5583d67eb26a6a6f244a083b。新脚本、图件、快照、完整回放目录和探索性对照都属于本地材料，仅检出该提交无法还原本轮结果。未提交或推送。
- 三流此前用于选型。更换 Python 哈希种子后的复跑与原 315,000 行逐条一致，不增加独立样本。管理计时为本机调度开销，不能与仿真前台时间直接相加。没有独立新负载、质量等效或生产端到端加速的证明。
- 旧版的路径收益与更新折扣旁路审计只对应旧版。正式实验一、实验三、原五策略结果和冻结数据保持原位。未重跑大模型正式实验。第 9 节的远程服务实测单独归档。

## 5. 安全复用与按需局部修复

[原实验复核报告](design/research/第五版正式实验复核_2026-12-15/README.md)中的实验一和实验三继续适用。实验三短流只比较原独立估值与路径估值，未使用改进 GDSF，不能作为两者联合效果的证据。

- **安全复用**　仅结构校验到完整门控，45,000 次请求的误用从 2,207 降至 1,114。另做的关闭反馈对照未并入正式表。相对有先验但无反馈，启用反馈增加 1,399 次安全复用、平均前台时延下降 8.15%，同时多 93 次误用，静默过期也净增 93 次。不能把降错单独归因于反馈。准确率来自标定与任务哈希仿真。
- **按需局部修复**　受控 18 事件和 6 个边界检查之外，单卡 FP8 Gemma-4-26B-A4B-it 共 162 轮自主运行。完整重执行、基本依赖图、动态重放的步骤核验分别通过 39、42、42 轮，每组 54 轮。全量后端调用为 392、258、144。两种局部方法共同通过的 14 个事件中，调用从 198 减至 117（−40.91%），三组共同通过的 13 个事件中从 180 减至 108。未见稳定本地端到端加速。生产组件折算须与本地壁钟分列。完整重执行提示与另两组通知不同，未见独立匿名回答裁决，步骤通过不能替代最终答案质量。
- **多任务短流**　另有 4 条短流、24 轮。双方双任务全部通过的退款窗口扩展和撤销仓配分支，路径估值相对独立估值的生产组件折算分别为 −36.11% 和 +105.03%，后者需重新生成整答。门店切换两组通过率不同，大区切换双方均漏召 RG04，不能当作同质量提速。整答命中为模拟，预热核验证据。短流与长流实验设置不同，保留正反例。

## 6. 正式产物与完整性核验

以下保留原 26 个审计标识。现行版本与旧路径专用文件在用途列分开标注。新版补充表另列十项，两个 SHA256SUMS 的路径分别相对旧快照目录、项目根目录解析。校验使用原始文件字节，转移工作区时保留换行符。

| 编号 | 产物或源码路径 | 定位与权威性 | 完整 SHA-256（2026-12-16 核验） |
|---|---|---|---|
| S-01 | [README.md](README.md) | 项目总入口与任务路由 | `32178EC81CF98CAAFDB73ABB5A9B9E07B3B24410FCDD9092040AAF92FB623056` |
| S-02 | [AGENTS.md](AGENTS.md) | 写作规范、冻结边界与协作纪律 | `23FAD1379DBF6633BD438410889D3107832AF568147B6B4744CC62461F139737` |
| S-03 | [design/current/README.md](design/current/README.md) | 一、二章设计规格索引 | `152C9DA693CB0622DDA6A75E9D2D065084B34ABE7640CFD2050EDAA5F7BDDB9B` |
| S-04 | [thesis/ch1/第一章_改后初稿_第五版.md](thesis/ch1/第一章_改后初稿_第五版.md) | **第五版第一章权威正文** | `CAD15400C4EEDA68D998F52B073AFBD240DEEEF832F6B14E10FE70ECF01B0621` |
| S-05 | [design/research/第五版第一章_实验设计_2026-12-11.md](design/research/第五版第一章_实验设计_2026-12-11.md) | 第五版总实验协议与执行汇总 | `5A314B2555E700388B9A99E8A1052278B9A7A1F11085011C979739A8CDCDAA5A` |
| S-06 | [design/research/第五版实验三_多场景局部修复评测集规格_2026-12-14.md](design/research/第五版实验三_多场景局部修复评测集规格_2026-12-14.md) | 18 事件与 4 短流权威设计规格 | `D658564231D90DE74D83994C156EF55F1BB0C9D2EE4E04AFA740AF362B75D221` |
| S-07 | [sim/unified_byte_scheduler.py](sim/unified_byte_scheduler.py) | 统一字节回放引擎与历史路径调度 | `2C80AA2564D865F608F53847FB3697C2048176E074629083111C94E3CA68664E` |
| S-08 | [sim/run_v5_experiments.py](sim/run_v5_experiments.py) | 实验一和旧五策略复现脚本 | `B8E84C44658F1FD6D3AF8788F30CECFD759CCA85CBA32C3EBEFEDC0EDB85305E` |
| S-09 | [sim/plot_v5_ch1_figures.py](sim/plot_v5_ch1_figures.py) | 旧版图 1-4 与图 1-5 的脚本 | `64B78BF35D391145AC0FE093CE7222E3427C071B9EF398C999D6F6AE76CE0690` |
| S-10 | [sim/audit_v5_ch1_consistency.py](sim/audit_v5_ch1_consistency.py) | 新旧基线五层审计入口 | `F70F4E6B253BAC2B527501695C85E5D8862B2170C80153E3760900E27A707703` |
| S-11 | [sim/results/v5_ch1/exp1_table1_1.csv](sim/results/v5_ch1/exp1_table1_1.csv) | 实验一完整 18 行仿真表 | `0CCD3795D46E8AC559EE968FED1CB5EFAEB92A372012B7479F92EFE8260CF462` |
| S-12 | [sim/results/v5_ch1/exp2_summary.csv](sim/results/v5_ch1/exp2_summary.csv) | 旧版路径估值等 15 组汇总 | `C03FFB826BCAA5431990CCBA7EC1C029ABFDD0457F74B2FDF285EEF3E59B3501` |
| S-13 | [sim/results/v5_ch1/exp2_decision_audit.json](sim/results/v5_ch1/exp2_decision_audit.json) | 旧路径估值的旁路淘汰审计 | `07A0EF8A67DE7894337ABDB5E58FFFFFC8B22507FD30F7770938F9B342FBD639` |
| S-14 | [sim/results/v5_ch1/v5_budget_lock.json](sim/results/v5_ch1/v5_budget_lock.json) | `v1_val_2` 25% 预算锁定契约 | `0BD0580B352B834D174245ABBCBED6DBB672A5404F9A511949E6242D51DFA43E` |
| S-15 | [dataset/costs/repair_v2/repair_v2_rescored_provenance.json](dataset/costs/repair_v2/repair_v2_rescored_provenance.json) | `29/30` 标定重评只读溯源记录 | `9D930F1889F1384D0F1D0A4DF923FCD801C18314284CCE14E2EEEC3E3A47459D` |
| S-16 | [dataset/darp_eval/exp3_multiscene/README.md](dataset/darp_eval/exp3_multiscene/README.md) | 实验三目录索引与运行指南 | `150FD5A5654E712791D590CFA08785C4E0125A46FFEFE46CF0756C3402FEBE43` |
| S-17 | [dataset/darp_eval/exp3_multiscene/exp3_engine.py](dataset/darp_eval/exp3_multiscene/exp3_engine.py) | 现行实验三双源缓存与依赖图引擎，含远程预热支持 | `61FBF3586889CB312AFE855BB729AA13431D9EFD31309DF7B0D0C03DE1C21767` |
| S-18 | [dataset/darp_eval/exp3_multiscene/run_exp3_multiscene.py](dataset/darp_eval/exp3_multiscene/run_exp3_multiscene.py) | 现行受控、自主与短流运行器，含两种 gpu04 后端 | `A03408C10AD3A3C477EEBC3BCB43C08B3B4AD66A878D5FD8A1D33853619C6E7C` |
| S-19 | [dataset/darp_eval/exp3_multiscene/project_prod_latency.py](dataset/darp_eval/exp3_multiscene/project_prod_latency.py) | 置换式 `P3` 实测生产组件折算器 | `DA210CE8180FEDF31F49F7ED86505B666193BA35A6C9AE1AE1E74D84A7F76DA4` |
| S-20 | [dataset/darp_eval/exp3_multiscene/verify_exp3_multiscene.py](dataset/darp_eval/exp3_multiscene/verify_exp3_multiscene.py) | 实验三 `7/7` 隔离与真值校验器 | `2EC483F988A973693E7CB8DBC2CE583CD4145642ED651EA8FA45F47983627459` |
| S-21 | [runs/controlled_01/table1_2_controlled.csv](dataset/darp_eval/exp3_multiscene/runs/controlled_01/table1_2_controlled.csv) | 实验三受控执行 18 事件总表 | `8D6FBF39248D2165CFC7B3D8E3174FA3786034F877C554DADE463C4DC498C43D` |
| S-22 | [runs/live_162_gemma26b_fp8/table1_2_summary.csv](dataset/darp_eval/exp3_multiscene/runs/live_162_gemma26b_fp8/table1_2_summary.csv) | 162 轮自主真机主表（`26B FP8`） | `307A4B67C9F7C33B3A27CBC0CDF24C1985D4F41B51379343ECEFB5FD3FF25157` |
| S-23 | [runs/live_162_gemma26b_fp8/table1_2_prod_projection.csv](dataset/darp_eval/exp3_multiscene/runs/live_162_gemma26b_fp8/table1_2_prod_projection.csv) | 18 事件 `P3` 生产耗时折算表 | `9CAD1DA7235D7EBFE336304218DFA7C182464B2383C5446880B52C9FE9FA0E1E` |
| S-24 | [runs/live_162_gemma26b_fp8/canonical_exp3_summary.json](dataset/darp_eval/exp3_multiscene/runs/live_162_gemma26b_fp8/canonical_exp3_summary.json) | 实验三规范化统计总摘要 | `BA5388A62CB3565E0C6AB9B80DBDDBFD59B387D1ED4A8D29D3176C063DDB6B0D` |
| S-25 | [runs/short_24_gemma26b_fp8/table1_3_short_streams.csv](dataset/darp_eval/exp3_multiscene/runs/short_24_gemma26b_fp8/table1_3_short_streams.csv) | 24 轮对称短流验证主表（`26B FP8`） | `431DFBCBB9E04CB1D739131F1FE4F6538A3077C792138CA1B8D31E39F9ED02E1` |
| S-26 | [runs/short_24_gemma26b_fp8/table1_3_prod_projection.csv](dataset/darp_eval/exp3_multiscene/runs/short_24_gemma26b_fp8/table1_3_prod_projection.csv) | 4 条短流 `P3` 生产耗时折算表 | `42C4F4AA5FEBBEC122A26E0CDACCE878846387BBF1482428A7DE5239A15B5502` |

### 新版补充审计表

| 文件 | 用途 | 完整 SHA-256 |
|---|---|---|
| [gdsf.py](sim/gdsf.py) | 重算成本感知 GDSF 与固定配额实现 | `8905A5477913536C7804E087DE082CECB7E886A7FAF7C59CDF560AC20EA87348` |
| [run_v5_gdsf.py](sim/run_v5_gdsf.py) | 七种策略正式回放入口 | `21A7ABEE8CEC675AE8260FC2D47EBEEA477EE4F59770803052AA368B0D6AC774` |
| [audit_v5_gdsf.py](sim/audit_v5_gdsf.py) | 新实验二逐请求、表格与引用核验 | `66D4A95176BD18935766C0A644312CBE71037A19CFD112126DED3E6F7B9772F8` |
| [plot_v5_gdsf.py](sim/plot_v5_gdsf.py) | 现行图 1-4、图 1-5 生成脚本 | `5380DA0C8EB398D367F8A5BCC42DA66827940407FA47197B753CF34838A5CDEE` |
| [plot_v5_retention.py](sim/plot_v5_retention.py) | 现行图 1-2 示意图生成脚本 | `4827B9B50ABBD4E0D6528BB99BD68D1A7E3D033004DAB73A7708E240CB7E0DD1` |
| [test_v5_gdsf.py](sim/tests/test_v5_gdsf.py) | 调度边界和证据校验单测 | `2285F2E728667FDE15C84AAA37E8329E4DE06A9E7754CACD9294F7F171F6B9E6` |
| [summary.csv](sim/results/v5_gdsf/summary.csv) | 21 条逐流记录与 7 条合并记录 | `4918B51077BC04029941B5734733C97437CBDD5861C00928C0C975C3F317259D` |
| [第五版第一章_重算成本感知GDSF研究基线里程碑_2026-12-15.md](design/research/第五版第一章_重算成本感知GDSF研究基线里程碑_2026-12-15.md) | 成本改造的研究基线里程碑 | `0C64C32A2958F44A877891914542839673F645F23061CA8EB391388B66FC2D13` |
| [SHA256SUMS](design/archive/第五版路径估值基线_2026-12-15/SHA256SUMS) | 旧版 43 项快照校验单 | `EC64E1BE5BAB29751AB6FEF70E0A6832B3C1BB09EBD5B26C949440A6A1882C8B` |
| [SHA256SUMS](sim/results/v5_gdsf/SHA256SUMS) | 现行正式结果、源码、图件与证据校验单 | `A22A75DEF74E59D22F3629973DABFD9B0731D95CE1B1E78D9FAEA3CD86858C61` |

## 7. 运行环境、硬件红线与只读核验 / 复现命令

本机使用 Windows、PowerShell 和 Python 3.14。下列命令在项目目录只读核对，不需启动 GPU 服务。实验三 5 项引擎单测通过。远端机器的硬件状态以现场检查为准。保护六个 v0.3.0 冻结核心文件，保留 dataset 与 exp_motivation 原位。

~~~powershell
python -B -m sim.audit_v5_ch1_consistency --legacy-only
python -B -m sim.audit_v5_gdsf
python -B -m sim.audit_v5_ch1_consistency --check-all
python -B -m unittest discover -s sim/tests
python -B -m unittest dataset/darp_eval/exp3_multiscene/test_exp3_engine.py
python -B dataset/verify/verify.py --all
python -B dataset/darp_eval/exp3_multiscene/verify_exp3_multiscene.py
~~~

第一条只查旧版五层证据。第二条从正式明细重建实验二统计，逐条核对 225,000 条探索版记录，并核对三条 LRU 对照。第三条另查两版正文、图件、文档引用与审计表。需要复现时使用[新输出目录命令](README.md#复现核验)，不向已留存的结果目录写入。

**交接复查已确认，2026-12-16 15:39。** 第一条和第三条均在前四层通过后停在 [verify_archive](sim/audit_v5_ch1_consistency.py) 的跨版本字节比对。该函数要求旧快照中 dataset 下的全部文件与工作区同名文件一致。逐项比对该函数覆盖的文件，仅第 6 节的实验三引擎和运行器不同，均已加入远程支持。单独调用 verify_manifest、audit_layer5_docs、verify_documents 复核，旧 43 项、现行 135 项、两版文档及交接表和链接分别通过。分项通过不能替代总审计通过。本次只更新交接，未修改审计器、清单或历史材料。

## 8. 接入 gpu04 之前的研究基线核验记录

2026 年 12 月 16 日，快照中的原审计器与现行五层审计均通过。旧版清单 43 项、新版清单 135 项，交接表原 26 项和补充 10 项均按文件核对。核验覆盖 15 份现行及相关文档的 305 处本地引用。旧稿链接按快照优先、原项目相对路径补齐的方式核对。错置策略名、篡改逐流均值或正确数的临时样例均被拒绝。

仿真单测 37 项、实验三引擎单测 5 项、数据集全量校验和多场景校验 7 项通过。仿真单测调用原实验三折算脚本时，project_prod_latency.py 第 334 行出现一次读取临时 CSV 后文件未显式关闭的 ResourceWarning。保留原脚本与结果字节，未修改该历史文件。

第 6 节的实验三引擎和运行器两项现已按接入远程工具后的工作区字节更新。原两项哈希与本交接开头所列 Git 提交中同名文件的原始字节相符。需要追溯历史代码时从仓库根目录只读查看 `git show d49c07f:MasterGraduationProject/dataset/darp_eval/exp3_multiscene/exp3_engine.py` 和同目录的 `run_exp3_multiscene.py`。历史正式表未随代码更新。

## 9. gpu04 迁移、部署与核验

### 已确认的决策和交付

| 主题 | 决策与证据 | 接续影响 |
|---|---|---|
| 主机分工 | 用户确认 gpu3090 即 k8s-15，保留全部原件作备用。日常使用 gpu02 推理、gpu04 查询。本机沿用 SSH 别名和已有跳转配置 | 本机负责版本、缓存、调度和计时。无需连接备用机即可使用查询服务。换机需重新验证 SSH，勿把旧截图中的登录信息写入文档 |
| 数据迁移 | [迁移审计](docs/operations/gpu04_20261216/AUDIT_LOG.md)记录从 gpu3090 到 gpu04 的同路径复制。按源目录规则排除 1 个凭据文件，430 个普通文件共 2,944,150,065 字节，32 个 SQLite 库检查通过 | 用户指定同名冲突以源为准并先备份目标。实际目标为空，未遇到冲突。迁移数据根目录为远机专用路径 `/data1/jgd/workplace/agent_trace_dataset`，勿把部署产物写回副本 |
| 轻量与规模化 | [轻量说明](docs/operations/gpu04_20261216/README.md)中的“不加载规模化后端”仅描述轻量进程。第二套独立服务已按用户要求直接接入实验三业务查询 | 不传参数走本地，`--gpu04` 走轻量，`--gpu04-scale` 走规模化。两者互斥，禁止同时指定 `--no-onnx`。使用全新 `--out`，失败显式报错。切换不必停服 |
| 正确性 | 用户明确“关键证据一致，允许非关键检索结果变化”。SQL 结果、版本、权限过滤和业务分支需保持。查询允许返回不同的非关键片段 | 首次联调漏掉退款修订的税务证据，调整后需保留失败记录。不要以同批回归宣称独立泛化，也不要把实验标签当成生产授权机制 |
| 性能 | 用户担心原工具太快，明确“同时支持，单请求为主，并发为补充”。真实数据处理与模型计算均计时，未加入人工等待 | 保留索引。时延升高主要来自 CPU 神经重排。单请求为主结果，2 和 4 并发为压力补充 |

**部署现场已确认。** 交接时 SSH 只读检查，两进程均在 gpu04 回环地址监听。以下目录位于该机 `/data1/jgd/workplace/` 下。进程号仅供辨认当时现场，不能作为日后操作依据。

| 服务 | 专用目录 | 端口与当时 PID | 数据和版本 |
|---|---|---|---|
| 轻量 | `agent_tools_20261216/` | 18764，814442 | 9 个 SQL 快照、15 种知识库目录组合。另提供两服务共用的用户级 Python 环境 |
| 规模化 | `agent_scale_20261216/` | 18765，865447 | [9 个扩容快照](docs/operations/gpu04_scale_20261216/sql_build.json)各 4,490,180 行，历史数据平移四年。90,910 个背景片段叠加现行资料，BM25 与稠密召回后使用量化 bge-reranker-v2-m3 重排 |

规模化服务通过 SSH 隧道访问。服务器重启后需按[运维说明](docs/operations/gpu04_scale_20261216/README.md)确认状态和资源，再视需要启动。没有系统自启。仅切回轻量时改运行参数即可。已有结果的远程副本为 `agent_scale_20261216/gpu04_scale_20261216/`。本地与远端的[校验清单](docs/operations/gpu04_scale_20261216/SHA256SUMS.txt)哈希一致，所列 27 个文件两端均通过。清单覆盖报告、日志和启动脚本，不覆盖全部数据库或本地源码。

### 已确认的实现位置

实验三源码位于 [dataset/darp_eval/exp3_multiscene](dataset/darp_eval/exp3_multiscene/)。第 6 节列出引擎与运行器。下列文件也需要随工作区一起保留。

- [客户端](dataset/darp_eval/exp3_multiscene/gpu04_client.py)与[服务端](dataset/darp_eval/exp3_multiscene/gpu04_service.py)负责隧道、只读接口、版本校验与计时。规模化缓存键额外纳入背景版本。日志按后端分为 `gpu04_calls.jsonl` 与 `gpu04_scale_calls.jsonl`。
- [扩容脚本](dataset/darp_eval/exp3_multiscene/build_scaled_sql.py)和[混合检索](dataset/darp_eval/exp3_multiscene/scaled_retrieval.py)定义历史数据及背景语料构成。历史日期、部分主题和门店范围为实验构造，不宜外推到任意年度或无日期过滤的查询。
- [轻量检查](dataset/darp_eval/exp3_multiscene/check_gpu04.py)、[事件验收](dataset/darp_eval/exp3_multiscene/verify_gpu04_scale.py)、[配对负载](dataset/darp_eval/exp3_multiscene/bench_gpu04_tools.py)、[离线审计](dataset/darp_eval/exp3_multiscene/audit_gpu04_scale.py)、[远程后端单测](dataset/darp_eval/exp3_multiscene/test_gpu04_scale.py)分别负责回归与复核。

### 已确认的工具层证据

- [初次验收](docs/operations/gpu04_scale_20261216/integration/checks.jsonl)通过 17/18。全币种退款修订事件 E06 中，统一排序截断导致两个执行路径都漏召税务说明。改为前 8 个位置先选至多 2 个通过过滤的现行片段，其余按全局神经评分填充，不读取标准答案或事件白名单。[最终回归](docs/operations/gpu04_scale_20261216/verified/checks.jsonl)通过 18/18。轻量对照与预期分支一致，规模化完整重执行与按需修复返回内容一致。
- [配对测试](docs/operations/gpu04_scale_20261216/load/summary.json)每个组合预热后 24 次，6 个事件提供每类 12 个查询位置，重复两次，共 288 次成功。客户端中位数含 SSH，单位 ms。单请求轻量到规模化 SQL 为 3.009 → 3.860，RAG 为 2.060 → 664.042。规模化 RAG 在 2、4 并发下为 885.164 和 1,140.257。单请求重排占服务端总耗时约 98.2%。规模与排序同时改变，不能把差异单独归因于语料量。SQL 可用日期索引，扩容不会必然增加扫描量。
- [耗时审计](docs/operations/gpu04_scale_20261216/audit_with_timings.json)逐条匹配 665 条规模化与 312 条轻量记录，含预热和健康检查。[轻量独立回归](docs/operations/gpu04_scale_20261216/light_recheck/report.json)另有 51 条匹配。18 个事件中，完整重执行实际调用 137 次、共 34.00 秒，更新后按需修复 42 次、共 12.66 秒。差额含 93 次命中和 2 次额外分支查询。每事件仅一轮，固定顺序。没有显著性检验或基本依赖图的远程性能对照。
- **假设分开计算**　已有缓存时，每事件工具时间配对节省中位数 1.252 秒，18 个差值均为正。若只为一次更新建缓存，计入 35.47 秒预热后，每事件配对中位数多花 0.787 秒。两者均不含完整调度与大模型生成，不证明最终答案质量或端到端提速。

### 接手时的只读检查

在项目根目录使用 PowerShell。离线审计依赖交付目录内已有的两份服务端记录。若副本不全先恢复原交付，避免拿今天的服务日志替换历史证据。

~~~powershell
git status --short -- .
$e = "dataset/darp_eval/exp3_multiscene"
$d = "docs/operations/gpu04_scale_20261216"
Get-Content "$d/SHA256SUMS.txt" | ForEach-Object {
    $hash, $rel = $_ -split '  ', 2
    if ((Get-FileHash -LiteralPath (Join-Path $d $rel) -Algorithm SHA256).Hash -ne $hash) { throw $rel }
}
python -B "$e/audit_gpu04_scale.py" "$d"
python -B -m unittest discover -s "$e" -p "test*.py"
python -B "$e/verify_exp3_multiscene.py"
ssh -T -o BatchMode=yes -o StrictHostKeyChecking=yes gpu04 'cd /data1/jgd/workplace/agent_scale_20261216/gpu04_scale_20261216 && sha256sum --quiet -c SHA256SUMS.txt && ss -lnt "sport = :18765 or sport = :18764"'
~~~

交接时已复核离线审计、9 项单测、7 组多场景检查与两端哈希。此次只读检查没有发起新业务请求。若出现跳板超时，先检查 SSH 可达性。需要重做受控联调时按运维说明使用新目录，先验收事件，再测 1、2、4 并发，紧接着收集服务日志并审计。

## 10. 优先确认、分歧与下一步

| 优先级与状态 | 事项 | 未确认时的处理 |
|---|---|---|
| 1 · 未知 TBD | 是否授权在 gpu04 规模化后端上启动新一轮正式自主实验或短流，是否需要替换论文证据 | 沿用暂不重跑的用户决定。原 162 轮、24 轮及组件折算表独立保留。gpu02 当下模型服务与资源尚未核验 |
| 2 · 建议，未采纳为正式协议 | 保留真实 SQL 耗时。若重跑，分别报告已有缓存和包含预热的成本，单列工具时间、完整壁钟、质量通过率和共同通过子集 | 不靠延时注入扩大差距。需要新的独立事件检验现行资料优先规则的泛化。短流若要改用改进 GDSF，须先明确新比较条件 |
| 3 · 已知差异 | 迁移审计记录评测集 README、MANIFEST 和模型量化配置与本机版本不完全相同。历史正式短流也未使用当前改进 GDSF | 迁移按源端原件保存。已核对的 33 个关键文件一致。新实验应记录实际加载的版本。差异不阻断现有离线审计 |

| 顺序 | 行动与依赖 | 产出和验收 |
|---|---|---|
| 1 · 可执行 | 接手 Agent 在完整工作区运行第 9 节只读检查。离线部分不依赖远机 | 报告改动范围、27 项文件校验、18 事件和 288 次计量审计、9 项单测和 7 组数据检查。远程另报两个端口与清单，无法连接时注明未核实 |
| 1 后 · 建议，待安排 | 若用户要求恢复统一审计，先明确区分历史运行源码、当前运行源码与不可变实验结果 | 历史源码按原快照哈希验，当前源码按现行清单独立验，保留所有结果的逐字节比较。两个审计入口均须通过，且仍能识别源码或结果篡改 |
| 2 · 按需 | 用户若要求设计正式对照，先复查[评测规格](design/research/第五版实验三_多场景局部修复评测集规格_2026-12-14.md)与[原实验复核](design/research/第五版正式实验复核_2026-12-15/README.md) | 提交独立实验协议，写清模型、比较组、预热分摊、关键证据和回答质量口径，区分受控、完整自主与短流 |
| 3 · 待授权 | 用户明确要求正式重跑后，核验 gpu02 和 gpu04 资源及版本，在新目录先做小样本检查 | 确认请求实际到达目标端、缓存和版本检查有效、日志齐全且不覆盖旧结果，再按获准协议执行。未经授权不改稿、不停服、不覆盖或删除数据 |

## 11. 可复制的接续提示

~~~text
请先读 MasterGraduationProject 的 README.md、AGENTS.md 和 SESSION_HANDOFF.md，再看 docs/operations/gpu04_scale_20261216/README.md 与 RESULTS.md。保留第五版重算成本感知 GDSF 基线，区分原正式结果与 gpu04 受控工具实测。gpu3090 只作备用，gpu02 用于推理，gpu04 提供轻量和规模化查询。先执行交接第 10 节第 1 步，对照第 9 节报告 27 项文件、18 个事件、288 次计量请求、9 项单测、7 组数据检查与双端口状态。分别说明已验证事实、缺口及下一步。若无新的明确授权，到此为止，不重跑正式实验，不改论文和历史结果，不接手其他协作者的演示任务。
~~~
