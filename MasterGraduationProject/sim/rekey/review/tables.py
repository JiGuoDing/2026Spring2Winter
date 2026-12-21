"""Produce a compact, auditable reader's guide to the full pair matrices."""
from .collect import *
TITLE={G:'联合门控',BASE:'原反馈门控','subject_only':'仅增对象校验','exposure_only':'仅增时效',
       'fixed60':'对象＋60 分钟','fixed120':'对象＋120 分钟','adaptive_60_cap':'预算 1.25','adaptive_120_cap':'预算 2.5',
       'v4_exact_only':'仅精确','v5_structure_only':'仅结构','v4_fixed_cosine':'固定余弦',
       LRU:'统一池 LRU',TARGET:'组合改进',AVOID:'重算成本改进',F:'同估值固定分区',old.SHARED:'仅共享分摊',
       old.SELECTIVE:'仅选择性淘汰','priority':'无条件优先淘汰','unified_gdsf_cover':'覆盖包 GDSF',
       'unified_gdsf_group':'成本分组','unified_gdsf_global':'全局成本','unified_gdsf_residual':'剩余成本',
       'fixed_gdsf_avoided':'固定分区重算成本'}
CNAME={'gate':'分类配额','tight':'10%','main':'25%','wide':'50%','original':'旧配额'}
ENVNAME={'normal':'常规','heavy':'高成本'}
def num(r,k):return f'{float(r[k]):.2f}'
def ci(r,k):return '～'.join(num(r,f'{k}_500_{v}') for v in ['lo','hi'])
def tables(label):
    title='原三流' if label=='original' else '独立三流'
    metrics=readcsv(D/(label+'_metrics.csv'))
    pairs=readcsv(D/(label+'_pairs.csv'))
    rows=[r for r in metrics if r['sample']==label]
    merged=[r for r in pairs if r['sample']==label]
    lines=[f'# {title}复核表','每档合并 45,000 个请求，时间单位为毫秒。每百安全复用与每百误用均以全部请求为分母，命中内误用以直接复用的回答为分母。降幅为正表示目标平均时延较低。区间是块长 500 的流内配对 95% 区间。']
    def table0(header,content):
        text='| '+' | '.join(header.split())+' |\n|'+'---|'*len(header.split())+'\n'
        table_rows=list(content)
        assert table_rows and all(len(x)==len(header.split()) for x in table_rows)
        lines.append(text+'\n'.join('| '+' | '.join(str(x) for x in row)+' |' for row in table_rows))
    for e in ENV:
        lines.append('## '+ENVNAME[e]+'档')
        for c in ['gate','main']:
            lines.append('### '+('分类配额下的回答复用' if c=='gate' else '主容量下的留存策略'))
            group=[r for r in rows if r['env']==e and r['case']==c]
            table0('策略 每百安全复用 每百误用 命中内误用% 任务错配 静默过期 交集 均值 P95 SQL调用 检索调用 工具命中',
               ([TITLE.get(r['method'],r['method']),*[num(r,k) for k in ['safe100','risk100','hit_risk_pct']],
                 *[r[k] for k in ['mismatch','stale','both']],num(r,'mean_ms'),num(r,'p95_ms'),r['sql'],r['rag'],r['tool_hits']] for r in group))
            if c=='main':
                lines.append('### 主容量的开销与驻留')
                lines.append('模型阶段为规划及回答生成。各阶段时间按全部请求平均。管理耗时从宿主机计时器读取，受并行负载影响，单列且不叠加到模拟时延。驻留字节为时间加权均值。')
                table0('策略 模型次数 规划 回答 模型等待 SQL 检索 管理 总驻留B 超窗B 检索B',
                   ([TITLE[r['method']],r['model_calls'],*[num(r,k) for k in ['plan_ms','resp_ms','llm_wait_ms','act_ms','rag_ms']],
                     f"{float(r['management_ms']):.4f}",*[round(float(r[k])) for k in ['used_bytes','expired_bytes','rag_bytes']]] for r in group))
        lines.append('### 主要配对对照')
        lines.append('新增与消除指相对于参照的回答误用次数。安全差为计数差，风险区间按每百请求计算。')
        keep=[r for r in merged if r['env']==e and ((r['contrast']=='gate' and r['reference'] in (BASE,'fixed60','fixed120')) or
             r['contrast'] in ('validation_cap','pool') and r['case'] in ('main','gate') or
             r['contrast']=='strategy' and (r['reference'] in (LRU,AVOID,F) or r['case']=='main' and r['reference'] in (old.SHARED,old.SELECTIVE,'priority')))]
        table0('预算 目标 参照 时延降幅% 降幅区间% 安全差 新增 消除 误用净差 风险差区间',
           ([CNAME[r['case']],TITLE[r['target']],TITLE[r['reference']],num(r,'saved_pct'),ci(r,'saved_pct'),
              r['safe_change'],r['new_bad'],r['removed_bad'],r['bad_change'],ci(r,'risk100')] for r in keep))
        lines.append('### 逐流主容量比较')
        table0('流 参照 时延降幅% P95差 误用净差 SQL差 检索差',
           ([r['sample'],TITLE[r['reference']],num(r,'saved_pct'),num(r,'p95_delta_ms'),r['bad_change'],r['sql_change'],r['rag_change']]
            for r in pairs if r['sample']!=label and r['env']==e and r['case']=='main' and r['contrast']=='strategy' and r['reference'] in (LRU,AVOID,F)))
    lines.append(f'完整数据见 [{label}_metrics.csv]({label}_metrics.csv) 和 [{label}_pairs.csv]({label}_pairs.csv)，其中还包含旧容量、逐流结果、管理开销与不同分块长度的区间。')
    with (D/(label+'.md')).open('x',encoding='utf8') as f:f.write('\n\n'.join(lines)+'\n')
if __name__=='__main__':
    for label in sys.argv[1:]:tables(label)
