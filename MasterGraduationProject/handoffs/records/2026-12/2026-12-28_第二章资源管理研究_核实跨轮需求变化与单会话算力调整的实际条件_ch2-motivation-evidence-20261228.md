<!-- handoff-v1 {"artifacts":[{"mutability":"mutable","path":"thesis/ch2/第二章_2.1问题背景与分析_执行反馈下的异构计算资源分配_工作稿.md","role":"deliverable","sha256":"595449b6a1328f68d556c75e7aa3754a88afd963251e0b69342aa749fe8a57f5","size":12800},{"mutability":"mutable","path":"design/ch2/第一章结果复用与第二章计算资源分配_2026-12-28/README.md","role":"report","sha256":"0695e1d602924e5bb72adf03d2dc48fc91601fe759bd6fbc0060c720330de4fa","size":19118},{"mutability":"mutable","path":"design/ch2/第一章结果复用与第二章计算资源分配_2026-12-28/pair_archived_requests.py","role":"repro-script","sha256":"a4f29f5e9010d22ad73dc29850c85a4a3c98ae7f144779f258972a58649f463e","size":3691},{"mutability":"mutable","path":"design/ch2/第一章结果复用与第二章计算资源分配_2026-12-28/第一章仿真配对核对.csv","role":"snapshot","sha256":"476d2f5277e8ba8e5b3743dc4dc623788f81abef92b65008aa4161d8ec92692f","size":3394},{"mutability":"mutable","path":"design/ch2/执行反馈下的异构计算资源分配_动机证据_2026-12-28/README.md","role":"report","sha256":"ddbc6555c102ee7c7fef291472de46dabe4744efde3f9fcc55bff503d5ec967b","size":21312},{"mutability":"mutable","path":"design/ch2/执行反馈下的异构计算资源分配_动机证据_2026-12-28/等资源请求到达再调整何时会损失性能.md","role":"report","sha256":"c5b1f0a2227534461367ba5b70370f22704debba25aee0a55f4f3cb7bfc8f0a9","size":14917},{"mutability":"mutable","path":"design/ch2/执行反馈下的异构计算资源分配_动机证据_2026-12-28/执行反馈何时值得改变当前计算分配_文献与证据复核.md","role":"report","sha256":"eb9766a9f9542e0deeae8800c59b83be36fdb72c9cb7a9a9fff9c67ac04d8bfb","size":27850},{"mutability":"mutable","path":"design/ch2/执行反馈下的异构计算资源分配_动机证据_2026-12-28/共享GPU能否让单个智能体更早发出工具调用.md","role":"report","sha256":"6a620beff88e3e3e6a802768b05d7c39f7e48e6247d8fa2959281484483ee3e1","size":15792},{"mutability":"mutable","path":"design/ch2/执行反馈下的异构计算资源分配_动机证据_2026-12-28/固定并发数和执行顺序时，哪些计算资源可以调整.md","role":"report","sha256":"8599b124b0f00cc89b5a106b6d41e31ea85ccb3f0773aec0a08cd34366961924","size":20491},{"mutability":"mutable","path":"design/ch2/执行反馈下的异构计算资源分配_动机证据_2026-12-28/recount.py","role":"repro-script","sha256":"4beee15bb1608e8cfa21fff8b388a133cd1da632ded343f345fe25771a35dcb1","size":5768},{"mutability":"mutable","path":"design/ch2/执行反馈下的异构计算资源分配_动机证据_2026-12-28/同轮工具批次核对.csv","role":"snapshot","sha256":"b0feedfcece95fe4039823fe6fa4a48a7f42cadd02f6666a9a2813a93cf67ef2","size":18570},{"mutability":"mutable","path":"design/ch2/执行反馈下的异构计算资源分配_动机证据_2026-12-28/recount_tool_generation.py","role":"repro-script","sha256":"faf0454912f44e044dd698829adbbd4c82f9ac7bd4aebb3a87894d2aa086d81d","size":2681},{"mutability":"mutable","path":"design/ch2/执行反馈下的异构计算资源分配_动机证据_2026-12-28/工具指令生成与预填充核对.csv","role":"snapshot","sha256":"19a4a813325de81352dc17933ecd5ae68a16db40f1ca00c139c306aaf8a1dcae","size":8207},{"mutability":"mutable","path":"design/ch2/执行反馈下的异构计算资源分配_动机证据_2026-12-28/第一章推理服务日志核对.json","role":"snapshot","sha256":"85802ed01ed765e70a457d1e762df85d99ec16fa6016f7a106586a2c4940a9b8","size":780},{"mutability":"mutable","path":"design/ch2/执行反馈下的异构计算资源分配_动机证据_2026-12-28/recount_first_feedback.py","role":"repro-script","sha256":"b44b0dc35ab483f5f1e23ef964801ca555f255671c24efe1e410aa7034848d44","size":4897},{"mutability":"mutable","path":"design/ch2/执行反馈下的异构计算资源分配_动机证据_2026-12-28/首次推理前的待核验状态与实际访问.csv","role":"snapshot","sha256":"464d756bf79370af37c8bd08958aaa16ed47c97b92d6b5bb2d79d8527cd6528a","size":17915},{"mutability":"mutable","path":"design/ch2/执行反馈下的异构计算资源分配_动机证据_2026-12-28/session_time_breakdown.py","role":"repro-script","sha256":"d4e050842e3ee79c6c5c57605ca0a9cd20c58600fd9f5756dc5df2558c151852","size":5291},{"mutability":"mutable","path":"design/ch2/执行反馈下的异构计算资源分配_动机证据_2026-12-28/第一章自主执行各环节耗时.csv","role":"snapshot","sha256":"8e4b3d9ac50b6a51e1a70bfe81692955083bf0787b62de0b2e95d21de22c7d17","size":10717}],"event":"2026-12-28","id":"ch2-motivation-evidence-20261228","kind":"live","open_items":[{"blocking":true,"id":"agent-resource-problem","status":"open","summary":"跨轮需求变化已有证据。仍待确认哪些可见信息足以改变分配决定，并让整体交付受益。","trigger":"在解释创新空间前，排除已知负载、输入长度和工具进度足以解释的情形。"},{"blocking":false,"id":"ch2-resource-control","status":"open","summary":"需要区分实际可调的计算能力、同批工作组合、并发数和先后次序。工具侧能否按会话调配 CPU 仍待核实。","trigger":"论证两类资源协同分配前，说明双方各自可调的条件与影响。"},{"blocking":false,"id":"agent-queueing-fit","status":"deferred","summary":"排队论仅作候选，当前没有选定方法。","trigger":"作者同意讨论方法且已确认存在可避免的排队损失时，再判断适用性。"}],"parents":["ch2-framework-20261228"],"recorded":"2026-12-28T22:02:50+08:00","roles":{"author":"作者确认研究边界，Codex 整理","executor":"Codex","verification":"只读复算同轮工具、模型生成、首轮反馈、环节耗时及仿真配对。五张表分别为 140、140、72、84、24 行，与保存结果逐行相符。"},"sources":["design/ch2/第二章研究问题再梳理_执行反馈下的资源分配与持续请求流调度_2026-12-28.md","docs/operations/exp3_formal_20261220_1553/README.md","docs/operations/exp3_formal_20261220_1553/evidence/receipts.zip","dual_run/model.py","dual_run/runtime.py","dataset/darp_eval/exp3_multiscene/exp3_engine.py","dual_run/isolated.py","session:作者要求结合第一章和已有研究说明为何不等请求到达再分配，核实固定并发与顺序后能调整的计算资源。要求所有中文自然、准确，避免生硬直译。","session:参照作者指定的三份近期云盘报告并复核论文，报告链接及查阅范围见两章衔接文档。"],"status":"第 2.1 节已有工作稿，直接调速的前提未成立","summary":"退款核验表明，相似的推理请求可能对应不同的后续工具工作。原部署无法为同批普通解码序列分别指定算力，单并发数据也无法证明多会话分配收益。","task":"第二章资源管理研究","title":"核实跨轮需求变化与单会话算力调整的实际条件"} -->
# 核实跨轮需求变化与单会话算力调整的实际条件

**第二章资源管理研究** · 第 2.1 节已有工作稿，直接调速的前提未成立 · 当次 · [返回索引](../../README.md)

事件 2026-12-28　记录 2026-12-28T22:02:50+08:00

退款核验表明，相似的推理请求可能对应不同的后续工具工作。原部署无法为同批普通解码序列分别指定算力，单并发数据也无法证明多会话分配收益。

前序　[确定异构计算资源分配与多会话并发调度的研究框架](2026-12-28_第二章资源管理研究_确定异构计算资源分配与多会话并发调度的研究框架_ch2-framework-20261228.md)

角色　author: 作者确认研究边界，Codex 整理 · executor: Codex · verification: 只读复算同轮工具、模型生成、首轮反馈、环节耗时及仿真配对。五张表分别为 140、140、72、84、24 行，与保存结果逐行相符。

## 本次增量

完成第 2.1 节中第一项研究的背景与分析工作稿，整理三份云盘报告与相关论文。退款核验首轮均提出两项检索，按不同更新情形实际检索零、一、两次。待核验条目在首轮前可见，具体生成的工具指令仍未知。历史结果复用改变了后续实际工作。单纯改变当前算力通常先影响工作到达时间，不能直接推断智能体改变了行动。

确认原部署的限制。两张 A6000 用张量并行运行一个模型，前缀缓存关闭，工具在另一台机器逐项执行。701 个推理日志采样点中没有发现排队。客户端等待含模型调用以外的时间。普通解码同批执行时，现有程序无法单独调快其中一条序列。此前独立调速和收益反转的算例仅说明成立条件。检索重排是工具侧值得核查的计算环节，增加 CPU 后的实际加速未知。

## 截至本阶段的任务状态

作者确认《面向流式智能体的异构计算资源分配与多会话并发调度》。第一项研究讨论执行反馈下的异构计算资源分配，分别考察工具反馈与结果复用如何改变跨轮资源需求、算力分配如何影响会话执行效率。第二项研究讨论持续请求流下的多会话并发调度，分别考察会话反复访问推理与工具资源时的系统承载能力、会话内并行与跨会话服务公平性。

已有证据支持跨轮工作量和到达时间存在差异。提前判断有价值，还需证明当前决定造成的影响会持续到下轮，等请求实际到达再调整已无法补回损失。若资源可无代价即时转移，或后续等待完全抵消加速，提前判断可能没有收益。第一章正式交付、历史仿真、外部论文和条件推演分别标注。分配带来的净收益仍是 TBD。工作树 main，基点 accc54c，研究记录与工作稿尚未提交。只做归档复核，未重跑模型或改动冻结数据。

## 下一步与验收

围绕“算力分配对会话执行效率的影响”，先明确实际能改变的资源，再分析对本会话与其他会话的交付影响。检查固定同时执行的工作和服务次序之后能否改变处理速度。若增益来自并发数或排序，按并发调度解释。保持已确认的框架，不把纸面假设写成实测。

## 依据

- [第二章研究问题再梳理_执行反馈下的资源分配与持续请求流调度_2026-12-28.md](../../../design/ch2/第二章研究问题再梳理_执行反馈下的资源分配与持续请求流调度_2026-12-28.md)
- [README.md](../../../docs/operations/exp3_formal_20261220_1553/README.md)
- [receipts.zip](../../../docs/operations/exp3_formal_20261220_1553/evidence/receipts.zip)
- [model.py](../../../dual_run/model.py)
- [runtime.py](../../../dual_run/runtime.py)
- [exp3_engine.py](../../../dataset/darp_eval/exp3_multiscene/exp3_engine.py)
- [isolated.py](../../../dual_run/isolated.py)
- 会话证据　作者要求结合第一章和已有研究说明为何不等请求到达再分配，核实固定并发与顺序后能调整的计算资源。要求所有中文自然、准确，避免生硬直译。
- 会话证据　参照作者指定的三份近期云盘报告并复核论文，报告链接及查阅范围见两章衔接文档。

## 产出与快照

| 路径 | 角色 | 可变性 | 大小 | SHA256 |
|---|---|---|---|---|
| [第二章_2.1问题背景与分析_执行反馈下的异构计算资源分配_工作稿.md](../../../thesis/ch2/第二章_2.1问题背景与分析_执行反馈下的异构计算资源分配_工作稿.md) | deliverable | mutable | 12800 | 595449b6a132 |
| [README.md](../../../design/ch2/第一章结果复用与第二章计算资源分配_2026-12-28/README.md) | report | mutable | 19118 | 0695e1d60292 |
| [pair_archived_requests.py](../../../design/ch2/第一章结果复用与第二章计算资源分配_2026-12-28/pair_archived_requests.py) | repro-script | mutable | 3691 | a4f29f5e9010 |
| [第一章仿真配对核对.csv](../../../design/ch2/第一章结果复用与第二章计算资源分配_2026-12-28/第一章仿真配对核对.csv) | snapshot | mutable | 3394 | 476d2f5277e8 |
| [README.md](../../../design/ch2/执行反馈下的异构计算资源分配_动机证据_2026-12-28/README.md) | report | mutable | 21312 | ddbc6555c102 |
| [等资源请求到达再调整何时会损失性能.md](../../../design/ch2/执行反馈下的异构计算资源分配_动机证据_2026-12-28/等资源请求到达再调整何时会损失性能.md) | report | mutable | 14917 | c5b1f0a22275 |
| [执行反馈何时值得改变当前计算分配_文献与证据复核.md](../../../design/ch2/执行反馈下的异构计算资源分配_动机证据_2026-12-28/执行反馈何时值得改变当前计算分配_文献与证据复核.md) | report | mutable | 27850 | eb9766a9f954 |
| [共享GPU能否让单个智能体更早发出工具调用.md](../../../design/ch2/执行反馈下的异构计算资源分配_动机证据_2026-12-28/共享GPU能否让单个智能体更早发出工具调用.md) | report | mutable | 15792 | 6a620beff88e |
| [固定并发数和执行顺序时，哪些计算资源可以调整.md](../../../design/ch2/执行反馈下的异构计算资源分配_动机证据_2026-12-28/固定并发数和执行顺序时%EF%BC%8C哪些计算资源可以调整.md) | report | mutable | 20491 | 8599b124b0f0 |
| [recount.py](../../../design/ch2/执行反馈下的异构计算资源分配_动机证据_2026-12-28/recount.py) | repro-script | mutable | 5768 | 4beee15bb160 |
| [同轮工具批次核对.csv](../../../design/ch2/执行反馈下的异构计算资源分配_动机证据_2026-12-28/同轮工具批次核对.csv) | snapshot | mutable | 18570 | b0feedfcece9 |
| [recount_tool_generation.py](../../../design/ch2/执行反馈下的异构计算资源分配_动机证据_2026-12-28/recount_tool_generation.py) | repro-script | mutable | 2681 | faf0454912f4 |
| [工具指令生成与预填充核对.csv](../../../design/ch2/执行反馈下的异构计算资源分配_动机证据_2026-12-28/工具指令生成与预填充核对.csv) | snapshot | mutable | 8207 | 19a4a813325d |
| [第一章推理服务日志核对.json](../../../design/ch2/执行反馈下的异构计算资源分配_动机证据_2026-12-28/第一章推理服务日志核对.json) | snapshot | mutable | 780 | 85802ed01ed7 |
| [recount_first_feedback.py](../../../design/ch2/执行反馈下的异构计算资源分配_动机证据_2026-12-28/recount_first_feedback.py) | repro-script | mutable | 4897 | b44b0dc35ab4 |
| [首次推理前的待核验状态与实际访问.csv](../../../design/ch2/执行反馈下的异构计算资源分配_动机证据_2026-12-28/首次推理前的待核验状态与实际访问.csv) | snapshot | mutable | 17915 | 464d756bf793 |
| [session_time_breakdown.py](../../../design/ch2/执行反馈下的异构计算资源分配_动机证据_2026-12-28/session_time_breakdown.py) | repro-script | mutable | 5291 | d4e050842e3e |
| [第一章自主执行各环节耗时.csv](../../../design/ch2/执行反馈下的异构计算资源分配_动机证据_2026-12-28/第一章自主执行各环节耗时.csv) | snapshot | mutable | 10717 | 8e4b3d9ac50b |

## 未决与已关闭事项

### 未决事项

- `agent-resource-problem` [open · 阻塞] 跨轮需求变化已有证据。仍待确认哪些可见信息足以改变分配决定，并让整体交付受益。（触发：在解释创新空间前，排除已知负载、输入长度和工具进度足以解释的情形。）
- `ch2-resource-control` [open · 非阻塞] 需要区分实际可调的计算能力、同批工作组合、并发数和先后次序。工具侧能否按会话调配 CPU 仍待核实。（触发：论证两类资源协同分配前，说明双方各自可调的条件与影响。）
- `agent-queueing-fit` [deferred · 非阻塞] 排队论仅作候选，当前没有选定方法。（触发：作者同意讨论方法且已确认存在可避免的排队损失时，再判断适用性。）
