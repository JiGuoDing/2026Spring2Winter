<!-- handoff-v1 {"artifacts":[{"mutability":"mutable","path":"exp_motivation/review_20261222/README.md","role":"report","sha256":"06c74e5ed1fe97651a7f899cfa06cd243a4c9b96042ecc097c80dbc35c975b29","size":12908},{"mutability":"mutable","path":"exp_motivation/review_20261222/reproduce.md","role":"report","sha256":"116c892106e3de8659b5637a2c1eac7d23bf34a0c4f2c45b81478f8a2b82ce4e","size":3887},{"mutability":"mutable","path":"exp_motivation/review_20261222/verify.py","role":"repro-script","sha256":"14bb4052d65f9a91a04bf791933f6c75c4a11805cbab3eef7bc07d50de638d44","size":2650},{"mutability":"immutable","path":"exp_motivation/review_20261222/evidence/manifest.json","role":"snapshot","sha256":"8b1651b5b32a05fe426987356a68dbd941e1fcb65c0b1988ce1cc06d1639b25f","size":9755},{"mutability":"immutable","path":"exp_motivation/review_20261222/evidence/inputs.json","role":"snapshot","sha256":"7af9490fa1ad4ee7142bcec7486891e860b3c70af6b2dc3efe48dd4575b16180","size":36333},{"mutability":"immutable","path":"exp_motivation/review_20261222/evidence/totals.csv","role":"snapshot","sha256":"e9fa19917ee5cac7460488b8031d976b22a99772e57ceda05e65017dfbdddfc7","size":1777},{"mutability":"immutable","path":"exp_motivation/review_20261222/evidence/costs.csv","role":"snapshot","sha256":"d1fc6efadc96decd98c4206bd9a74d62d90445f03c58f96da4fa4a70d714bdac","size":317},{"mutability":"immutable","path":"exp_motivation/review_20261222/evidence/risk.csv","role":"snapshot","sha256":"2cf4d10d70963ce8244d0fa9fe7eabca2070cf790993e6d6d2ba6212474cdba3","size":381},{"mutability":"immutable","path":"exp_motivation/review_20261222/evidence/capacity.csv","role":"snapshot","sha256":"2708fe25dffd1e8847c79f9b7a88327bf716f7ce196c476ff69af9403127cf5f","size":429},{"mutability":"immutable","path":"exp_motivation/review_20261222/evidence/updates.csv","role":"snapshot","sha256":"f5f52559f8273b8600d245523a69f68388339a9afe93e4eace53dcbfb6e7cb30","size":130},{"mutability":"immutable","path":"exp_motivation/review_20261222/evidence/audit.json","role":"snapshot","sha256":"17301c1322162c6fe8f47116f7d5e5394b5785b030a681e187403cc01c525f72","size":326},{"mutability":"immutable","path":"design/research/第一章第六版_2026-12-21/history/before-section-1.1.zip","role":"snapshot","sha256":"b13033abeae10de3837f4e300a2e9eb9efa3896fda41dae15468a0d4e82fd12f","size":47172}],"event":"2026-12-22","id":"motivation-evidence-20261222","kind":"live","parents":["holdout-v2-20261221"],"recorded":"2026-12-22T12:47:28+08:00","roles":{"executor":"Codex","verification":"对照本会话决议、活动稿和版本快照，未进行外部人工评审"},"sources":["session:用户选择“复用现有数据，补充必要的受控实验”，先做复核和补验。","exp_motivation/review_20261222/protocol.md","sim/results/result_key_v2_20261221/review/original_metrics.csv","sim/results/result_key_v2_20261221/review/independent_metrics.csv"],"status":"动机证据已复核","summary":"原组和独立组回答未命中后至少复用一步的比例分别为 36.19% 和 26.55%。固定候选、分区和更新诊断用于解释研究动机。","task":"数据集与动机实验","title":"复核回答未命中后的复用机会并完成受控补验"} -->
# 复核回答未命中后的复用机会并完成受控补验

**数据集与动机实验** · 动机证据已复核 · 当次 · [返回索引](../../README.md)

事件 2026-12-22　记录 2026-12-22T12:47:28+08:00

原组和独立组回答未命中后至少复用一步的比例分别为 36.19% 和 26.55%。固定候选、分区和更新诊断用于解释研究动机。

前序　[冻结独立请求序列与新问法](2026-12-21_数据集与动机实验_冻结独立请求序列与新问法_holdout-v2-20261221.md)

角色　executor: Codex · verification: 对照本会话决议、活动稿和版本快照，未进行外部人工评审

## 本次增量

对同一批 300 个请求的两种历史配置分解组件成本。复用新键下精确匹配对照，按请求去重，分开统计计划、检索和只读查询。验证流固定 5,065 个候选，核对业务对象和可见版本。另核对固定分区淘汰和文档级更新配对。与主稿写作分线登记，研究用途见第一章研究路线。

## 截至本阶段的任务状态

两组各 45,000 个请求。回答未命中后中间复用为 13,036/36,024 和 9,492/35,756。独立组过滤条件未正确绑定，计划复用为零。3,803 次发生淘汰的写入中 2,140 次全局仍有足够空间。2,791 对请求与更新中 1,689 对未直接引用改动片段，含生效前请求。均不能直接解释为算法节省比例。证据已保存在本地，未提交。原检查锁定的是改写前论文，直接对活动稿运行会出现输入版本差异。

## 下一步与验收

查数先看复核说明和原表。使用导师意见修订目录的 verify_results.py 按版本检查动机输入和产物，第六版旧正文从 before-section-1.1.zip 读取。保持原始批次和历史清单不变。

## 依据

- 会话证据　用户选择“复用现有数据，补充必要的受控实验”，先做复核和补验。
- [protocol.md](../../../exp_motivation/review_20261222/protocol.md)
- [original_metrics.csv](../../../sim/results/result_key_v2_20261221/review/original_metrics.csv)
- [independent_metrics.csv](../../../sim/results/result_key_v2_20261221/review/independent_metrics.csv)

## 产出与快照

| 路径 | 角色 | 可变性 | 大小 | SHA256 |
|---|---|---|---|---|
| [README.md](../../../exp_motivation/review_20261222/README.md) | report | mutable | 12908 | 06c74e5ed1fe |
| [reproduce.md](../../../exp_motivation/review_20261222/reproduce.md) | report | mutable | 3887 | 116c892106e3 |
| [verify.py](../../../exp_motivation/review_20261222/verify.py) | repro-script | mutable | 2650 | 14bb4052d65f |
| [manifest.json](../../../exp_motivation/review_20261222/evidence/manifest.json) | snapshot | immutable | 9755 | 8b1651b5b32a |
| [inputs.json](../../../exp_motivation/review_20261222/evidence/inputs.json) | snapshot | immutable | 36333 | 7af9490fa1ad |
| [totals.csv](../../../exp_motivation/review_20261222/evidence/totals.csv) | snapshot | immutable | 1777 | e9fa19917ee5 |
| [costs.csv](../../../exp_motivation/review_20261222/evidence/costs.csv) | snapshot | immutable | 317 | d1fc6efadc96 |
| [risk.csv](../../../exp_motivation/review_20261222/evidence/risk.csv) | snapshot | immutable | 381 | 2cf4d10d7096 |
| [capacity.csv](../../../exp_motivation/review_20261222/evidence/capacity.csv) | snapshot | immutable | 429 | 2708fe25dffd |
| [updates.csv](../../../exp_motivation/review_20261222/evidence/updates.csv) | snapshot | immutable | 130 | f5f52559f827 |
| [audit.json](../../../exp_motivation/review_20261222/evidence/audit.json) | snapshot | immutable | 326 | 17301c132216 |
| [before-section-1.1.zip](../../../design/research/第一章第六版_2026-12-21/history/before-section-1.1.zip) | snapshot | immutable | 47172 | b13033abeae1 |
