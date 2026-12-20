# 如何离线复核本批结果

从项目根目录运行下列命令。脚本默认启用 Python 断言，不能加 `-O`。每次使用新的临时目录，避免覆盖原始结果。复核既不启动模型也不访问远程数据库。完整结果和脚本清单见[批次摘要](README.md)。

## 1. 校验交付文件

```powershell
$d = 'docs/operations/exp3_formal_20261220_1553'
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONDONTWRITEBYTECODE = '1'
foreach ($line in Get-Content "$d/SHA256SUMS.txt" -Encoding UTF8) {
    $h, $file = $line -split '  ', 2
    if ((Get-FileHash -LiteralPath (Join-Path $d $file) -Algorithm SHA256).Hash -ne $h) { throw $file }
}
$s = Join-Path $env:TEMP ('r3-' + [Guid]::NewGuid().ToString('N').Substring(0,8))
New-Item -ItemType Directory -Path $s -ErrorAction Stop
```

摘要覆盖本目录全部交付文件，清单自身除外。二进制与文本均按原始字节计算，换行符转换会改变摘要。压缩包另有内部校验。Git 工作区基线和源码对应关系见[启动清单](evidence/before.json)，实际运行的 42 个文件见[源码副本](evidence/source.zip)。

## 2. 独立复算开销和配对

```powershell
python -B "$d/audit_raw.py" "$d/evidence/receipts.zip" "$d/tables" "$s/audit"
if ($LASTEXITCODE) { throw 'Receipt mismatch' }
python -B "$d/diagnostics.py" "$d" "$s/diagnostics"
if ($LASTEXITCODE) { throw 'Diagnostics failed' }
python -B "$d/audit_plans.py" "$d" "$s/plan_check"
if ($LASTEXITCODE) { throw 'Plan audit failed' }
python -B "$d/event_table.py" "$d" "$s/events.md"
if ($LASTEXITCODE) { throw 'Event table failed' }
```

三项均只用标准库。第一项从原始收据提取请求与时钟，按事件、轮次、方法重新累计，核对逐次记录和配对结果。质量筛选使用已存裁决标记，不对自然语言重新打分。第二项分离目标与竞争任务，列出未通过交付的成本、样本内每次排除一个事件的敏感性、轮次范围、留存对象和输出摘要。第三项比对各方法下模型提交的函数和参数，并回查自动分类为计划差异的请求。生成文件分别对应 [audit](audit/)、[diagnostics](diagnostics/) 和 [plan_check](plan_check/)。

## 3. 用原运行框架重新生成表格

```powershell
python -B "$d/verify_archive.py" "$s/restored"
if ($LASTEXITCODE) { throw 'Reconstruction mismatch' }
python -B "$d/figures.py" "$s/restored/recalculated" "$s/figures"
if ($LASTEXITCODE) { throw 'Plot generation failed' }
```

完整重建需要本项目原数据、冻结版本的程序、相关设计与验收文件和相应的 Python 环境。脚本先检查来源，发现漂移即退出。如项目以后发生变化，请在独立副本中恢复当时的来源，保留当前工作区。图形使用 NumPy、Matplotlib 和微软雅黑字体，字体和 PDF 创建时间影响导出文件的字节内容。

`verify_archive.py` 验证原始清单、候选数据和九库版本摘要，将 [receipts.zip](evidence/receipts.zip) 解到新目录，用正式统计入口和[冻结票据](review/reviews.json)重建表格并逐字节比较。它也核对请求、匿名包与评阅依据、执行顺序和独立检查点。检查点是本地冗余副本，仅在原目录仍存在时复核。调用收益的分母只取交付期的 SQL 与知识库检索。独立标定、健康检查、边界检查、初态准备和字段请求不得并入分母。

## 4. 回查一个事件

用 [tasks.csv](tables/tasks.csv) 的阶段、事件、轮次和方法定位执行。短流还要在 [deliveries.csv](tables/deliveries.csv) 选择目标或竞争任务。通过匿名编号关联[交付与评阅对照表](review/reviewed.csv)、[原文和证据](tables/anonymous.json)和 [notes](review/notes/) 中以证据摘要前 12 位命名的评阅记录。对比同一事件同轮两种方法的调用差，可查 [pairs.csv](tables/pairs.csv) 和 [attribution.csv](tables/attribution.csv)。

原始归档中按 `formal-阶段-scale/事件_r轮次/accepted.json` 指向的文件读取实际记录，按 `rows` 中的方法查 `target` 或 `competing`。工具请求可用请求标识在[服务端请求记录](logs/server_requests.jsonl)中回查。历史整答还需对照 `precalibration/lock.json`。审计只使用认可的模板及独立结果证明，不执行模型生成的 SQL。归档保存可重建统计的记录与数据版本证明，不包含远程数据库实体、模型权重、服务密钥或模型私有推理内容。
