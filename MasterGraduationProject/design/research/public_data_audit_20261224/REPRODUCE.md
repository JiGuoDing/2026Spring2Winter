# 复核与重跑

本目录对应 [获批方案](plan/00_plan.md) 的[公开数据源可行性审计](plan/03_source_audit.md)。分层定义、代码与统计表对应此次取数批次。所有路径相对本目录。请在单独副本重跑，防止用当日网络响应覆盖原批次。保留本次清单用于比对。

## 不联网检查

PowerShell 下从本目录运行。用原始文件的字节校验，本地工具转换换行符可能改变摘要。

```powershell
Get-Content SHA256SUMS.txt | ForEach-Object {
    $expected, $file = $_ -split '  ', 2
    if ((Get-FileHash -Algorithm SHA256 -LiteralPath $file).Hash -ne $expected) { throw $file }
}
```

[来源清单](sources.csv) 单列本机样本，含来源地址、采集时间、落盘字节与 SHA-256。Quarry 的 meta 数据在去除部分字段后序列化，摘要对应落盘版本。两个 .part 仅保存压缩文件前 4 MiB，时间来自文件时间。全站目录见 [wm_files.csv](wm_files.csv)，事件包没有逐包官方摘要的列保持空值。清单中的远程文件和已下载文件范围不同。

## 环境与执行顺序

在 Windows 上使用 Python 3.12，依赖版本见 [requirements.txt](requirements.txt)。本地完整缓存保存在 Git 忽略的 raw 目录，包括可识别的公开资料，只作受限复核。禁止加载外部脚本及直接执行来源 SQL。以下脚本在缓存缺失时会按各自入口取数，调用 SEC 前仅在进程环境中注入获准使用的 SEC_AUDIT_UA。无需将密钥、口令或联系方式写进代码、日志或项目配置。

```powershell
$py = (uv python find 3.12)
uv pip install --python $py --target .deps --only-binary :all: -r requirements.txt
$env:PYTHONPATH = (Resolve-Path .deps).Path
$env:PYTHONUTF8 = '1'
& $py collect.py wiki
& $py community.py
& $py screen.py
& $py cases.py
& $py query_meta.py
& $py dependency.py
& $py longitudinal.py fetch
& $py history.py
& $py recent.py
& $py crosscheck.py
& $py title_case.py
& $py collect.py finance
& $py fin.py
& $py sec.py
& $py verify_finance.py
& $py logprobe.py download
& $py logprobe.py
& $py coverage.py
& $py windows.py
& $py window_evidence.py
& $py window_reuse.py
& $py check.py
```

- 各步独立检查退出码。网络返回不同、接口限流或输入不完整时暂停该分支复核，不能用空表填补。SEC 请求严格限于官方域名。只读下载两个原始日志压缩包后流式解压。正文三个分片逐个在内存中解析，XML 合计约 31.23 GB，未将展开的 XML 再存一份。
- [抽样代码](community.py) 按 8 个页面及是否含 Quarry 链接分层，按比例和最大余数分配名额，用固定前缀 audit-v1/ 与节号的 SHA-256 排序。节号首位 0 为当前页，其余为存档号。按 [原页面修订号和节序号](community.csv) 回查。当前页可能变动，重新取数若 oldid 或节序号变化，须重新核验标注。先比对 community.csv 再应用 screen.py 和 cases.py。二者保存模型判读，重放标注不等于独立复审。
- [查询样本](query_frame.csv) 优先覆盖入样话题，再用其他话题补足，每节至多选一条未选过的查询，排序前缀 linked-v1-。仅抓取已有公开链接，未确认发布的响应不保留内容。不可用列只表示本次未纳入，不能从缺少文件反推历史状态。查询与讨论存在多对多关系。恢复本批次优先使用缓存，在线最新修订可能改变。[单查询历史](quarry_runs.csv) 取所见首尾各 15 条，再核对两个指定输出，在线历史首尾同样会变化。
- [限定 SQL](run_window.sql) 已在 quarry_p 执行一次。windows.py 无参数时只用 SQLite 构造边界测试。window_evidence.py 从[固定运行的公开结果集](https://quarry.wmcloud.org/run/1184060/output/0/json)取回 JSON 并调用同一校验程序，核验编号、字段、逐日计数及边界。重跑本地脚本不会提交新查询。窗口总数与明细来自同一次查询，只检查导出截断，不证明上游完整性。
- window_evidence.py 只读 51 条英文站运行及两日共有的三个非英文查询的 15 条运行。按 UTF-8 原样计算 SQL 摘要，保留公开依赖和结果集元数据。window_reuse.py 对有重复的英文站 SQL 读取结果集 0，校验元数据及行数，比较有序和无序摘要。无序摘要包括列名、顺序及排序后的行摘要，重复行不去重。窗口明细之外，window_数字.json 和 fingerprint_数字.json 是筛选后的本地派生文件，摘要对应派生文件。所有状态按取数日，复取变化时独立留版。
- [财报语料](fin.py) 固定 Hugging Face 提交版本，若网络回退至 main，必须比对两个来源摘要。申报按公司编号排序前缀 research-20261224: 加 19 家，另指定 CBOE 一家。相邻期按申报顺序取下一份 10-K。未将修正申报自动当成新一年的报告。日志按所在日 UTC−05:00 解析，按完整主文件路径和其他同申报路径分别累计。
- [检查脚本](check.py) 汇总后生成本轮 SHA256SUMS.txt，不能用新生成的清单证明与先前批次一致。应保留旧清单独立比对。所有审计输出仅描述来源，未调用智能体，未改动冻结数据和论文。

