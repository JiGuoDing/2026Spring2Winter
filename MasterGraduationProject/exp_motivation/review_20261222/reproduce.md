# 复核与复现

在 MasterGraduationProject 根目录使用本项目的 Python 环境。本次运行 Python 3.14.10。使用冻结的实测成本分布作本地模拟，不需要 GPU、模型或在线 SQL 服务。保留原目录和原始结果。运行前请确保本地有 sim/results/result_key_v2_20261221、sim/tool_costs、dataset 及 exp_motivation 原始数据。

## 只核验本次交付

以下命令验证封存清单与当前文件、准入轨迹及账单，不启动仿真。verify 在新复现目录第一次运行时会写出该目录的清单，在已有清单的目录只比较。

```powershell
$env:PYTHONHASHSEED='0'
$env:PYTHONUTF8='1'
$env:PYTHONIOENCODING='utf-8'
$env:PYTHONDONTWRITEBYTECODE='1'
$env:OPENBLAS_NUM_THREADS='1'
$env:OMP_NUM_THREADS='1'
$env:REKEY_BATCH='result_key_v2_20261221'
python -m exp_motivation.review_20261222.verify evidence
```

输入清单包含当前第五、六版论文文件用于检查未改稿。日后若正文更新，核验应在同一历史快照运行，不应据此回滚现稿。

## 在独立目录复现

先使用上面的进程环境。选择尚不存在的目录名。遇到失败保留中间材料，换一个新目录再试。原始结果不覆盖。未通过冻结输入校验时不要继续。

```powershell
$batch='recheck_01'
foreach ($step in 'common','history','stages','driver','risk','capacity','audit','context','verify') {
    python -m "exp_motivation.review_20261222.$step" $batch
    if ($LASTEXITCODE -ne 0) { throw "Failed at $step" }
}
```

| 脚本 | 行为与输出 |
|---|---|
| common.py | 校验原有 SHA256SUMS 覆盖的输入并锁定本次文件指纹。原始批次只读 |
| history.py | 从旧标定、公开数据副本、短流和原始更新重建成本、重复、错误口径、片段配对 |
| stages.py | 18 组保存轨迹，逐请求核对调用和去重。SQL 代次按原始 SQL 重建，再与签名核对。检查同 SQL 不同问法、权限或快照不同、无映射、未写回与淘汰等情况 |
| driver.py | 验证流仅精确回答匹配，记录成功写回、来源时间及在线依赖，沿用原成本与队列 |
| risk.py | 先冻结候选并落盘，再读取标签计分。通知、完成写回、请求按此顺序处理同一时间事件。来源使用请求开始时的版本 |
| capacity.py | 在进程内临时观察准入、实际移除与后续需求，不改冻结模块。被淘汰对象按实例计，计划按模板键、检索按完整块包、SQL 按结果键、回答按当次选用或查找的回答键。后续需求只计更晚到达的请求 |
| audit.py | 独立列表重建候选顺序，读取真实版本时间线交叉核对。按归档复核表重新比对总账，按逐池空闲重算容量事件 |
| context.py | 事后解释性分层，核对两套时限视图、业务对象状态、通知前后放行变化。分层只描述现有固定候选，不在子集中重新找候选 |
| verify.py | 检查固定分区与原验证批次逐请求、工具账单、结果键事件和空间数组的一致性，复核输入指纹和发布材料哈希 |

本次 [inputs.json](evidence/inputs.json) 记录 260 个输入，其中 112 个与原批次 SHA256SUMS 核对。另核对两份原复核表。各组的原始日志与结果分开存放。切换 Python 或 NumPy 版本时，先确认环境与成本服务兼容。复现批次时间、主机计时和压缩容器可能不同，比较解压后的记录、实质计数和非计时决策。结果清单见 [manifest.json](evidence/manifest.json)。

核验过程中曾将历史部署画像与快模型 300 条数据直接比对，样本均值不一致触发断言，写入历史复核结果之前即停止。追溯 deployment_profiles.json 后确认快模型画像使用 50 条样本。按各自样本分开校验，保留两种结果，未更改历史文件或调整实验参数。
