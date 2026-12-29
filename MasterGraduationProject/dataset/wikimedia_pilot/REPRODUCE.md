# 历史重建和真实执行的复查方法

本目录只存放第二阶段的开发实验。不要在既有输入或结果上覆盖运行。原始正文、标题、执行附件、可能含有用户信息的公开源转储及模型日志均留在本机 private/，不入库。逐请求公开台账只存任务类型、编号、时序、判断与摘要。校验摘要只用于追溯本次运行，不能据此保证远端浮点推理可逐字重现。

## 数据边界

- 采用[阶段一审计目录](../../design/research/public_data_audit_20261224/)的 wm_files.csv、raw/SHA256SUMS、两个 2026-12-01 英文站 XML 包和 2 月首 4 MiB 样本。月份事件文件及其网址记录在 results/coverage.json。正文摘要对应压缩文件，bytes 对应解压流。事件摘要及 bytes 均对应整包。
- 只使用英文站，页号 10 至 354 与 75901582 至 75994485 均含端点。完整解压 2024 年 1 月及 2 月事件转储，核对 bzip2 流、长度和两条读取路径。保留 1 月及 2 月 1 日 06:00 UTC 之前这两个范围的页面和修订事件，按时间和页号重排。seq 指原月文件的行号。正文保留每页 2 月之前时间最近的一条候选和当天前六小时的全部修订。选取候选时同秒按修订号保留一条，随后必须与事件链相符。若不符，正文不可用。
- 不用导出日的标题、命名空间或最终删除标记填过去。只在有事件的页上识别历史状态。删除、恢复、合并、同秒冲突及同名占用单列或保守排除。新窗口重置修订次数，继续继承已发布的历史状态。事件证据之外的页号不默认存在或不存在。父修订、时间、页号、正文长度及摘要需通过交叉核验。未对每个页号追溯至建站，也没有还原范围外的所有移动链。
- 引注定义见 rules.py。只计指定词法标记，无模板展开或渲染，两个解析器共享词法定义。search.py 为每个时点独立建 FTS5 索引。用 ASCII 字母数字分词，按词频倒序、页号升序比较完整名单与直接扫描。历史检索只在租户 A 的两段可读原文中做，包含非主空间。主任务另限主空间。

## 已有证据复核

在本目录用 PowerShell 执行。Python 3.12 使用原审计的私有依赖目录，版本为 py7zr 1.1.4、lxml 6.2.1、requests 2.34.2 和 psutil 7.2.2。这里的验证不用 GPU，不访问网络。

~~~powershell
$py = uv python find 3.12
$env:PYTHONPATH = (Resolve-Path ../../design/research/public_data_audit_20261224/.deps)
$env:PYTHONUTF8 = '1'
& $py verify.py lab2 paired2 results
& $py verify.py lab2 paired2_contract contract
~~~

从 requests.csv 的 id 找到 private/lab2/paired2/trace0.json 或 trace180.json 中的请求。candidate 指同一次运行的前序请求，choose 和 output 的 batch 连接 batches.json。channels.json 记录共同可读检查、逻辑发布与消息处理。计时采用本机单调时钟纳秒，远端仅返回批次耗时，不跨机器相减。参考集按截止分钟查 private/lab2/ref*.json。匹配明细见 match*.json 和 gaps*.json。版本索引和页面表在 lab.db。主对照与补充实验不互相预热。

## 从源文件复建

已有本机中间库时可从 build.py 开始，用新的实验目录名。要重建原始中间库，在干净副本内准备 private/，按 coverage.json 的地址顺序下载完整 1 月及 2 月事件文件，保存为 private/jan.tsv.bz2 和 private/feb.tsv.bz2 并比对摘要。不要覆盖上次转储。检查审计目录的原文件已就位。依次执行，每一步须成功才继续。

~~~powershell
& $py extract.py 0
& $py extract.py 1
& $py bodies.py
& $py events.py 01
& $py events.py 02
& $py independent.py 01
& $py independent.py 02
& $py build.py repeat
& $py controls.py repeat
& $py search.py repeat
~~~

## 真实推理

复跑前先检查 gpu02 的 GPU 1 和 2 均空闲、用户目录容量足够，确认有本地模型和既有 vLLM 环境。只上传 worker.py 到新建的私有目录。SSH 输入输出传输任务描述、工具选择和聚合数据。没有上传正文、个人信息或评分答案。进程只在会话中运行，标准输入关闭后退出。无常驻 HTTP 服务，不修改公共环境。

~~~powershell
& $py trial.py repeat paired --contract
& $py score.py repeat paired repeat_result
& $py score.py repeat paired_contract repeat_contract
& $py verify.py repeat paired repeat_result
& $py verify.py repeat paired_contract repeat_contract
~~~

严格组、仅通知组与主动核验组均以租户和完整自然语言问题为键，语言分别运行，每组每语言容量 1 MiB，按序列化估算，按最近使用顺序淘汰。依赖核验以页面或整个页号段版本进行，段版本覆盖新增、移出和修订计数变化。版本指纹和检索索引已预建，发布时检查二者均可读后切换指针。没有模拟工具耗时或人为添加睡眠。受控晚通知在判定之后放行，另有本地真实消息传输时长。预建成本和在线读取计时分开报告。没有测量独立部署的网络版本服务或集群吞吐。
