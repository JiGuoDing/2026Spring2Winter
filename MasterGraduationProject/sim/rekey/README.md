# 实验一、二的 SQL 结果身份修复与复验

本入口专用于实测成本驱动的离散事件回放。原 `sim.formal_costs` 和 `sim.formal_combined` 继续复现旧口径。需要正确区分 SQL 结果时使用 `sim.rekey.run`。运行目录由环境变量 REKEY_BATCH 指定，正式交付为 `sim/results/result_key_v2_20261221`。

## 调用契约

- 同一个工具类别可以执行不同 SQL。保留 act_key 供工具注册、计划绑定、难度与既有门控使用。在线结果缓存只接触已准备的 SQL 签名、有效权限和快照。目录依据 140 个只读查询构造，逐项核对任务 SQL。其余 60 题没有 SQL 步骤。两种问法可指向同一条调用。
- 固定版本为 result/v2，工具为 sql.read/1，数据源为 business/v12。完整 SQL 按原样序列化，日期、筛选、分组、限制等字面值全部保留。本批次 SQL 已含字面值，额外类型化绑定列表为空。标量绑定必须带匹配的类型。签名为紧凑 JSON 的 UTF-8 SHA-256 十六进制串。实际驻留键为签名、权限、快照三元组，按原容量公式计入字符串 UTF-8 长度、128 B 头、96 B 元数据和 1,024 B 固定结果假设。外部调用目录不作为缓存副本计入。这里的字节是模型估计，不代表数据库真实行宽或 Python 进程内存。
- 授权可见范围按数据集的三档 permission 区分。tenant 位于评测标签中，不进入线上。真实多租户部署必须将可见租户、行级范围和数据版本纳入身份，缺失时关闭复用。此实现针对封闭的只读工作负载，signature 的 readonly 是受信目录的声明，不能替代真实 SQL 权限检查。未知文本或未知范围旁路缓存，正式样本缺少目录映射时整组阻断。未使用 task_id、真值、未来更新信息决策。线上只通过问法取得既定模拟调用，不模拟语言模型自由生成 SQL。
- q125、q161、q178 等耗时代理只影响服务时长。相同代理不合并身份。潜在成本按相同流、请求、阶段、种子生成，仅实际调用计费。高成本档沿用冻结的实测分布，未注入延时。
- `runtime.py` 在独立进程中从冻结函数生成三个临时函数。替换点须唯一匹配，原始文件由标定清单校验。变更逐行列在批次的 `patch.diff`。结果键在命中、写回、访问频率、请求历史、剩余成本、容量标定和驻留索引中一致。GDSF 沿用原有准入、回滚和共享块计价。历史锁与当前入口分开校验。请勿在长驻服务中并发调用此适配器。

## 复现

从项目根目录使用带 NumPy、onnxruntime 和 tokenizers 的 Python，保持断言开启。所有命令在本地执行，不调用模型服务器或业务后端。使用全新的目录名。下列命令逐条检查退出码，失败时停止。正式回放并行度可按内存调整。

```powershell
$env:PYTHONHASHSEED='0'
$env:PYTHONUTF8='1'
$env:PYTHONIOENCODING='utf-8'
$env:PYTHONDONTWRITEBYTECODE='1'
$env:OPENBLAS_NUM_THREADS='1'
$env:OMP_NUM_THREADS='1'
$env:REKEY_BATCH='result_key_v2_reproduction_01'
python -m sim.rekey.history
python -m sim.rekey.holdout skeleton prepare embed
python -m sim.rekey.calibrate
python -m sim.rekey.run validate 6
python -m sim.rekey.preflight
python -m sim.rekey.run lock
python -m sim.rekey.run original 10
python -m sim.rekey.run independent 10
python -m sim.rekey.run repeat 8
python -m sim.rekey.review.collect
python -m sim.rekey.review.semantics
python -m sim.rekey.review.fixtures
python -m sim.rekey.review.pairs original independent
python -m sim.rekey.review.explain original independent
python -m sim.rekey.review.tables original independent
python -m sim.rekey.review.seal
python -m sim.rekey.review.seal verify
```

历史核对使用交付时的第六版稿件指纹。未来论文或锁定输入发生变化时，请在对应历史版本中复现，避免直接跳过完整性断言。已完成组以 .pass 标识。中断后仅在输入锁不变、无部分写入的条件下重入原命令。部分写入或 .failure 需保全原现场并隔离后另开目录。审计表和封存清单使用排他创建，不会直接覆盖已有文件。

## 读证据

1. `historical.json` 固定历史身份，`historical.csv` 逐组列出旧记录疑点。whole 表示整流同键计费来源中既没有相同 SQL，也没有相同结果真值。future_only 表示最早的可能匹配在未来。unresolved 包括曾出现匹配或同时到达但无法证明已经写回且仍驻留的样本。三项和为 hit。仅整流均无匹配计入保守下界。
2. `skeleton` 记录使用旧检索索引、独立种子固定的请求及更新骨架。正式输入在 `holdout`。原骨架的更新离线扇出标签只描述选取更新时的参考负载，未按新问法重选更新。实际回放使用新问法重建的可见检索结果。语义核对清单、解析差异和原始任务分别在 holdout/semantics.csv、review/wording.csv 和 dataset/tasks/tasks.jsonl。
3. `validation` 存放两档时效网格、无容量压力的驻留轨迹与两套模拟器的联调输出。`protocol.json` 记录 702 组配置、对照方向、复跑清单及主要输入摘要。每条流的缓存从空状态启动。
4. `runs` 下按 流__成本档__容量__策略 定位。csv.gz 是逐请求事件，tools.gz 记录每次实际收费及等待，events.gz 记录 SQL 来源和生命周期，space.npz 为写回、更新或快照边界后的四类字节数，evictions.gz 为适用策略的超窗回收记录。json 保存模拟器和计费诊断。space 按时间、回答、计划、工具、检索排列。以事件间隔积分核对时间加权占用。峰值另由模拟器逐次准入检查。repeat 中复跑比较解压后的请求、计费、回收、来源和容量轨迹，宿主运行时间不做逐位比较。
5. SQL 事件按文件行序处理，同时间也保持先后。hit 依次包含时刻、请求、来源、写回时刻、代次、签名、权限、快照。签名查 calls.json。write / refresh 包含时刻、来源、代次、签名、权限、快照。drop 包含时刻、来源、写回时刻、代次和原因。miss、reject、invalidated、bypass 记录未命中、准入失败、完成时依赖或快照已失效、禁止缓存。临时回收未提交时不产生删除。核验按请求重新查任务 SQL、授权及快照并重建驻留，不靠两个签名相等判定。
6. review 目录按 original 和 independent 分表。metrics 为绝对值，pairs 的变化量为目标减参照，saved_pct 为 100 × (1 − 目标均值 / 参照均值)。每组含三条流和合并行，P95 使用合并请求的最近秩索引 round(0.95 × (n−1))。区间只对合并行计算，分别在三流内按连续非重叠块有放回配对重采样 10,000 次，主块长 500，敏感性为 50 和 1,500。风险差按每百请求计。filtered_saved_pct 是事后剔除任一方误用的配对结果，保留此前缓存状态影响。误用是仿真回答复用标签，不能等同于生成回答事实正确率。
