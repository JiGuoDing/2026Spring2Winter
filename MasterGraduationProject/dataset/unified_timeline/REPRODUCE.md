# 核验与复建

在 MasterGraduationProject 下运行。源材料来自项目内 2026 年 12 月 24 日公开数据审计以及本阶段保存的 Wikimedia 目录。没有发起新的账户查询。公开的 CSV 使用带 BOM 的 UTF-8，时间轴日期按 UTC 区分。原件、目录与临时分片保存在本地，不加入 Git。

## 离线检查已导出的证据

Python 3.11 以上，无需第三方包。不要使用优化模式。完整性检查仅针对所列导出物及其相互关系。

```powershell
python -X utf8 dataset/unified_timeline/verify.py
```

## 复建输入并扫描原件

本机使用 Python 3.14、requests、lxml 和 DuckDB。finance.py 在当前环境缺少 DuckDB 时读取上一阶段已安装的 .deps 目录。若换机器需先取得 [前期审计](../../design/research/public_data_audit_20261224/README.md) 的本地原件及对应 .meta，含 SEC 申报列表、年报 HTML、FinDER Parquet 和三个旧正文包。缺文件时先核查来源，不用空文件代替。复建应在单独的工作副本中进行，保留首版输出。

```powershell
Set-Location -LiteralPath dataset/unified_timeline
python -X utf8 inventory.py
python -X utf8 acquire.py
python -X utf8 scan.py --force pageviews-20250221-user.bz2
python -X utf8 link.py extract
python -X utf8 scan.py --force 2026-11.enwiki.2024-12.tsv.bz2 2026-11.enwiki.2025-01.tsv.bz2 2026-11.enwiki.2025-02.tsv.bz2 2026-11.enwiki.2025-03.tsv.bz2
python -X utf8 finance.py
python -X utf8 timeline.py
python -X utf8 verify.py
```

逐条检查退出码。inventory.py 复用已有目录，首次获取的 UTC 时间保存在 directories.csv。acquire.py 对 16 MiB 分片核对响应区间和总长度，可在限流冷却后续传。已保存的五个完整压缩文件约 3.11 GB，分片另占空间。scan.py 全读 bzip2 流，检查解压结束标记、事件宽度、小时覆盖和日总量。完整包以本地 SHA-256 标识，历史正文另对官方清单。link.py extract 仅在本地保留页号与次数。2025 年 2 月扫描时若存在相应文件即计算数字键交集，也可运行 `python link.py join` 重新核对。

## 怎样检查新旧差异

- [目录](results/directories.csv)中的 utc 是本次获取时间。重新下载会改变抓取时间，目录和资料版本也可能变化。应核对原始摘要与日期清单，若摘要变更，不沿用旧 SHA256SUMS 作为新结论。
- [原始日统计](evidence/)包含四个月全包和一份访问量日包。3 月包全读，只有前七天进入候选时间轴。月包中存在其他事件类型，修订和页面事件之和不一定等于总行数。
- [SEC 元数据来源](results/finance_sources.csv)与[原件](results/finance.csv)按申报编号关联。逐项匹配 CIK、申报类型、报告期上下文、原件 URL 和摘要。[引用复查](results/questions.csv)沿用原审计的唯一文档归属，重新读取 Parquet 中的全部引用，删除空白与零宽空格、忽略大小写，再在 SEC 原件中连续匹配至少 24 个字符。没有复算全部答案。
- [发布日历](results/calendar.csv)把该行的访问量文件日期与模拟可读日期分开。prior_60_scheduled 是此前连续 60 个目标日按规则可调度的文件数，不能解释为已经读取的文件数。原站时效无法由这些档案直接推出。
- 同一文件名不构成版本证据。清单变动、复建扫描或人工修订需评估差异并在新版本记录文件摘要，不能把变更后的结果当作旧版。
