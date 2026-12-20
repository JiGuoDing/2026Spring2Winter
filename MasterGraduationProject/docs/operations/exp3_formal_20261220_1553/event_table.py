from pathlib import Path
from collections import Counter
import csv,sys
folder=Path(sys.argv[1])
def read(name):
    with (folder/'tables'/(name+'.csv')).open(encoding='utf-8-sig',newline='')as f:return list(csv.DictReader(f))
names=['月报增补说明','仅退款表更新','整体快照更新','无关包材通知','退款窗口扩大','币种与冲正口径改变','门店榜单稳定','门店退出与补入','门店重排与风险分支切换','单区分区更新','大区进出','大区异常通告','仓配新增通告','库存核验迁移','撤销仓配分支','四月发票更新','提高审计门槛','改查取消回款']
arms=['Full-Reexec','DepGraph-Base','DepGraph-Strong','DARP']
tasks=read('tasks')
events=[r for r in read('event_medians') if r['method']=='DARP' and r['subset']=='all_runs']
A=['# 逐事件工作量与交付差值','',
'每个事件独立从基态开始。以下调用量是**每轮**更新后实际发出的 SQL 和知识库检索请求，四轮的分类计数逐一核对相同。“少用时间”是同轮基线减本文方法，再取四轮差值的中位数，正值表示节省，负值表示增加。各列分别计算中位数，不能将其相加。','',
'按[主报告](README.md)的统一口径，全量保留所有事件。受控阶段没有模型回答。自主执行中标为未过的事件也列出原始工作量，但不纳入同质量主比较。“持平”要求调用数逐轮相等且交付中位差处于容差内。','']
for phase,label in [('controlled','受控执行'),('autonomous','模型自主执行')]:
    A+=['## '+label,'','| 事件 | 完整重执行 | 基本依赖图 | 增强依赖图 | 本文方法 | 对增强少查 SQL | 对增强少检索 | 对增强少用后端时间 ms | 对增强少用交付时间 ms | 结果 |','|---|---:|---:|---:|---:|---:|---:|---:|---:|---|']
    B=['','### 三个基线的交付差值','','| 事件 | 对完整重执行 ms | 对基本依赖图 ms | 对增强依赖图 ms | 同质量主比较 |','|---|---:|---:|---:|---|']
    for i,name in enumerate(names,1):
        e=f'E{i:02d}'
        x=[r for r in tasks if r['event']==e and r['phase']==phase]
        d={r['baseline']:r for r in events if r['phase']==phase and r['event']==e}
        assert len(x)==16 and len(d)==3 and all(r['steps']=='True' for r in x)
        nums=[]
        for arm in arms:
            g=[v for v in x if v['arm']==arm]
            assert len(g)==4 and len({(v['sql'],v['rag'])for v in g})==1
            nums.append(g[0]['calls'])
        r=d[arms[2]]
        status='持平' if r['descriptive_tie']=='True' else ('少调用' if float(r['calls'])>0 else ('同调用、更快' if float(r['wall_ms'])>0 else '同调用、更慢'))
        A.append('| '+' | '.join([name+' '+e,*nums,str(int(float(r['sql']))),str(int(float(r['rag']))),f"{float(r['backend_ms']):+.1f}",f"{float(r['wall_ms']):+.1f}",status])+' |')
        quality='不涉及回答' if phase=='controlled' else ('纳入' if all(v['dual']=='True'for v in x)else '回答未过')
        B.append('| '+' | '.join([name+' '+e,*[f"{float(d[arm]['wall_ms']):+.1f}"for arm in arms[:3]],quality])+' |')
    A+=B+['']
A+=['## 逐项回查','','- [方法与轮次明细](tables/tasks.csv)及[原始配对差](tables/pairs.csv)包含全部调用与时间。','- [步骤归因](tables/attribution.csv)列出增减的请求。受控比较没有未解释的调用差。自主基本依赖图对本文方法有 28 条差异须结合[规划前核验明细](plan_check/different_plan.csv)解释。','- [四轮范围](diagnostics/rounds.csv)区分中位数与每轮增减，[任务和影响类型](tables/sensitivity.csv)给出按类别和排除单个任务族后的结果。[逐事件留一复算](diagnostics/leave_one_out.csv)仅用于检查特定事件的影响。']
with Path(sys.argv[2]).open('x',encoding='utf8',newline='\n')as f:f.write('\n'.join(A)+'\n')
