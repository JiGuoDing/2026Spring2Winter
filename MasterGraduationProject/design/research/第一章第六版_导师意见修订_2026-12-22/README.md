# 第一章第六版修订交付

2026-12-22 · [现行主稿](../../../thesis/ch1/第一章_改后初稿_第六版.md) · [实施计划及两份附件](实施计划.md) · [实验设计与指标来源](实验设计.md) · [修改与复核](修改与复核.md)

**本版从三个决策解释智能体如何减少重复计算。** 回答相似时判断能否直接返回，容量不足时判断应当留存哪些结果，外部更新后判断哪些步骤仍需重做。多样化表达请求负载（简称多样表达）的误用总数增加，宽容量下平均时延不占优，更新后节省的读取也不能直接等同于端到端时延降幅。

| 入口 | 用途 |
|---|---|
| [第 1.1 节材料](../../../exp_motivation/review_20261222/README.md) | 历史阶段成本与受控诊断。精确回答对照复用后续回放 |
| [标准表达（原 `original`）](../../../sim/results/result_key_v2_20261221/review/original.md) · [多样表达（原 `independent`）](../../../sim/results/result_key_v2_20261221/review/independent.md) · [查询标识](../../../sim/rekey/README.md) | 采用修正查询标识后的两组正式结果，每组 63 次回答判定回放与 288 次容量回放 |
| [BIRD 外部验证](../../../experiments/public_ext_val/bird/eval_report.json) · [集合敏感性](../../../experiments/public_ext_val/bird/eval_sensitivity.json) · [轨迹探针归档](../../../experiments/public_ext_val/traces/probe_report.json) | 公开数据库问答补充验证（表 1-4，嵌入第 1.4.2 节末）；Mooncake/Azure 探针为 NO-GO 归档不接入正文 |
| [真实后端](../../../docs/operations/exp3_formal_20261220_1553/README.md) | 沿用原有 26B BF16 记录。历史字段 DARP 对应按需局部重执行 |
| [图表目录](../../../thesis/ch1/figures/v6-revised/) · [图表数据](../../../thesis/ch1/figures/v6-revised/chart-data.json) · [生成脚本](figures.py) | 八图三格式、七张原主数据表（正文另增表 1-2 符号表、表 1-4 BIRD 补充表，共九表）、图例与数值。SVG 用于正文，PDF 为矢量图，PNG 为 300 dpi |
| [修订前快照](before.zip) · [交付清单](SHA256SUMS.txt) | 快照含修订前主稿、图源、全部旧图、历史检查和两个入口。按项目相对路径保存 |

## 当前复核

在 MasterGraduationProject 下使用 Python、NumPy、Pillow、PyMuPDF、Pandoc。两项检查均只读，不启动推理或回放服务。复算从压缩日志读取 1,053 万条记录，耗时长于文稿检查。

```powershell
$env:PYTHONUTF8='1'
$D='design/research/第一章第六版_导师意见修订_2026-12-22'
python -B "$D/check_chapter.py"
python -B "$D/verify_results.py"
```

第一项检查正文、图表、链接、输入摘要和交付清单。第二项核对两个历史稿件及动机材料、两套正式归档，独立汇总长流日志、配对区间与真实后端记录。脚本保留断言，请使用默认解释器模式。原始实验和图件生成都不属于这两项命令。

如需另行重绘，使用装有 Microsoft YaHei 和 Matplotlib 的环境，并指定全新目录。脚本拒绝复用已存在的输出目录。

```powershell
$dest = Join-Path $env:TEMP ("ch1-figures-" + [guid]::NewGuid())
python -B -W error "$D/figures.py" "$dest"
```

## 版本边界

- [修订前的第六版说明](../第一章第六版_2026-12-21/README.md)与原有程序按历史版本保留。其中“现行稿”指当时版本，指向活动论文的链接会随工作区变化。旧实验一、二只用于历史比较，现行稿不从中取数。
- 旧文稿检查在修订前已经通过。若需原样复查，在独立工作区副本中按 before.zip 的目录层级恢复该版文件，保留原始数据目录，再运行该版 check_chapter.py。不要将历史快照解压至活动项目。
- 动机材料锁定更早的第 1.1 节改写前稿。[对应快照](../第一章第六版_2026-12-21/history/before-section-1.1.zip)中的论文摘要与动机输入清单匹配。现行 verify_results.py 仅从该快照取得这一个输入，其余逐文件核验。旧程序直接针对现稿会报告摘要不符。
- 图表和交付清单按原始字节核验。跨机器切换换行符会影响文件摘要。封存后有新改动时，先比较变更，再创建后续版本。
