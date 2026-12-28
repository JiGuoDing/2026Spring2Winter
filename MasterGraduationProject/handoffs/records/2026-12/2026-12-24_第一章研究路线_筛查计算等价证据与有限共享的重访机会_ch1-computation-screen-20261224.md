<!-- handoff-v1 {"artifacts":[{"mutability":"immutable","path":"experiments/vcache_screen_20261224/README.md","role":"report","sha256":"a99fefd83c73e782363be639831ec99856ef28fcb3d77dffd42bbc9ea1398070","size":12101},{"mutability":"immutable","path":"experiments/vcache_screen_20261224/tables/shortlist.csv","role":"snapshot","sha256":"f75662ebbe0ddd846e4b66ec9ad5d40e57eb8b0a328f515fcb4878f3fc810994","size":9891}],"event":"2026-12-24","id":"ch1-computation-screen-20261224","kind":"live","open_items":[{"blocking":false,"id":"ch1-v6-citations","status":"deferred","summary":"全论文合稿时统一第 1.0 节文献编号，核对 Yang 等、Mohamed 等新增来源及其发表信息。","trigger":"全论文合稿阶段"},{"blocking":false,"id":"ch1-v6-layout","status":"deferred","summary":"尚未按学校模板终排，需核对公式、表宽、图号、图中文字和分页。","trigger":"学位论文套模板终排"},{"blocking":false,"id":"ch1-v6-archive-hashes","status":"open","summary":"历史交接全库校验仍有缺口。先核对 holdout-v2-20261221 缺的 v1_long_v12 问法文件，再区分换行差异与 chapter-v6-20261221 旧清单、制图数据的版本差异。旧记录和历史摘要保持原样。","trigger":"全库证据验收或换机时"},{"blocking":false,"id":"ch1-s11-review-next","status":"open","summary":"已讨论第 1.2 节并重点诊断第 1.2.1 节。其余方法、实验和整章的独立盲审待安排。","trigger":"作者安排下一轮审阅时"}],"parents":["ch1-feedback-signals-20261224"],"recorded":"2026-12-24T18:54:52+08:00","sources":["thesis/ch1/第一章_改后初稿_第六版.md","session:作者要求先实验、不改正文，随后保存讨论并搁置反馈路线。"],"status":"本阶段完成","summary":"有重访机会，未证明学习增益。原日程经硬校验的自然重算未观察到任务冲突。","task":"第一章研究路线","title":"筛查计算等价证据与有限共享的重访机会"} -->
# 筛查计算等价证据与有限共享的重访机会

**第一章研究路线** · 本阶段完成 · 当次 · [返回索引](../../README.md)

事件 2026-12-24　记录 2026-12-24T18:54:52+08:00

有重访机会，未证明学习增益。原日程经硬校验的自然重算未观察到任务冲突。

前序　[核对历史反馈消融与过期风险信号](2026-12-24_第一章研究路线_核对历史反馈消融与过期风险信号_ch1-feedback-signals-20261224.md)

## 本次增量

参考 vCache 的局部学习思想，作者讨论的方案只使用正常重算中可完整核验的结构化计算，允许双向调整，同权限等价条目间有限共享。纯容量淘汰后由驻留方保留，到双方较早失效时停止。验证流与原日程、十轮随机日程共 67 次回放，201 份日志与归档一致。

## 截至本阶段的任务状态

原日程 90,000 次请求中 7,578 对自然重算，174 对过期、无任务错配。严口径下只看原条目、扩展至同时驻留、再允许淘汰后延续，各覆盖 241、471、742 次原拒绝且离线有效的后续请求。最后一组还含 12 次过期风险。预设 SQL 无法证明独立等价。未训练、未实测新策略、未调用真实后端。

## 下一步与验收

完整机制将增加证据生命周期、空间计量与实验负担，先检验无反馈静态规则，保留核验候选。

## 依据

- [第一章_改后初稿_第六版.md](../../../thesis/ch1/第一章_改后初稿_第六版.md)
- 会话证据　作者要求先实验、不改正文，随后保存讨论并搁置反馈路线。

## 产出与快照

| 路径 | 角色 | 可变性 | 大小 | SHA256 |
|---|---|---|---|---|
| [README.md](../../../experiments/vcache_screen_20261224/README.md) | report | immutable | 12101 | a99fefd83c73 |
| [shortlist.csv](../../../experiments/vcache_screen_20261224/tables/shortlist.csv) | snapshot | immutable | 9891 | f75662ebbe0d |

## 未决与已关闭事项

### 未决事项

- `ch1-v6-citations` [deferred · 非阻塞] 全论文合稿时统一第 1.0 节文献编号，核对 Yang 等、Mohamed 等新增来源及其发表信息。（触发：全论文合稿阶段）
- `ch1-v6-layout` [deferred · 非阻塞] 尚未按学校模板终排，需核对公式、表宽、图号、图中文字和分页。（触发：学位论文套模板终排）
- `ch1-v6-archive-hashes` [open · 非阻塞] 历史交接全库校验仍有缺口。先核对 holdout-v2-20261221 缺的 v1_long_v12 问法文件，再区分换行差异与 chapter-v6-20261221 旧清单、制图数据的版本差异。旧记录和历史摘要保持原样。（触发：全库证据验收或换机时）
- `ch1-s11-review-next` [open · 非阻塞] 已讨论第 1.2 节并重点诊断第 1.2.1 节。其余方法、实验和整章的独立盲审待安排。（触发：作者安排下一轮审阅时）
