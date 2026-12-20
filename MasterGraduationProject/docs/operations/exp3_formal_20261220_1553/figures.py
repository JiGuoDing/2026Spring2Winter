"""Regenerate formal descriptive figures solely from the verified final tables."""
from pathlib import Path
import csv,sys
import numpy as np
import matplotlib
matplotlib.use('Agg')
from matplotlib import pyplot as plt, font_manager
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm
from matplotlib.patches import Rectangle
from collections import defaultdict
root,out=map(Path,sys.argv[1:])
out.mkdir(exist_ok=False)
for p in [Path('C:/Windows/Fonts/msyh.ttc'),Path('C:/Windows/Fonts/msyhbd.ttc')]:
    if p.exists():font_manager.fontManager.addfont(str(p))
installed={f.name for f in font_manager.fontManager.ttflist}
families=[font for font in ('Microsoft YaHei','Noto Sans CJK SC','DejaVu Sans') if font in installed]
plt.rcParams.update({'font.family':families,'font.size':11,
    'axes.unicode_minus':False,'axes.edgecolor':'none','text.color':'#142d3b',
    'xtick.color':'#465d6e','ytick.color':'#142d3b','figure.facecolor':'white','pdf.fonttype':42})
def read(name):
    with (root/(name+'.csv')).open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def save(fig,name):
    for ext in ['png','pdf']:
        with (out/(name+'.'+ext)).open('xb')as stream:
            fig.savefig(stream,dpi=160,format=ext)
    plt.close(fig)
arms=['Full-Reexec','DepGraph-Base','DepGraph-Strong','DARP']
labels=['完整重执行','基础依赖图','增强依赖图','本文方法']
navy='#16394b';grey='#546a76';green='#157b71'
groups={r['arm']:r for r in read('groups') if r['phase']=='autonomous'}
assert all(int(groups[a]['n'])==72 for a in arms)
fig,axes=plt.subplots(2,1,figsize=(10.8,6.8))
fig.subplots_adjust(left=.156,right=.91,top=.77,bottom=.14,hspace=.71)
fig.text(.048,.933,'自主执行的交付时延分解',size=19,weight='bold',color=navy)
fig.text(.048,.878,'每种方法 72 次执行的均值，含未通过回答评阅的任务。两幅图使用独立横轴，单位为秒。',color=grey)
stages=[('model_ms','模型等待','#597695'),('sql_ms','SQL','#e3a049'),('rag_ms','知识库检索','#18877a'),('other_ms','其他开销','#a9a2bc')]
for idx,ax in enumerate(axes):
    offset=np.zeros(4)
    for key,text,color in stages[idx:]:
        vals=np.array([float(groups[a][key])/72000 for a in arms])
        ax.barh(np.arange(4),vals,left=offset,height=.59,color=color,label=text)
        offset+=vals
    for j,v in enumerate(offset):ax.text(v+.012*max(offset),j,f'{v:.3f}',va='center',weight='bold',fontsize=11)
    ax.set_yticks(range(4),labels)
    ax.invert_yaxis()
    ax.set_axisbelow(True);ax.grid(axis='x',color='#e5ecef')
    ax.set_xlim(0,max(offset)*1.10)
    ax.tick_params(length=0,pad=7)
    ax.set_title(['完整端到端交付时延','扣除模型等待后的时间分解（放大）'][idx],loc='left',size=12,weight='bold',pad=12)
fig.legend(*axes[0].get_legend_handles_labels(),loc='center right',bbox_to_anchor=(.942,.817),ncol=4,frameon=False,columnspacing=1.5,handlelength=1.2,fontsize=10)
fig.text(.048,.033,'注　其他开销包括字段请求、更新处理、缓存管理与本地编排。初态构建成本另列。下图不是另一组端到端测量。',color=grey,size=9.5)
save(fig,'latency')
names=['月报增补说明','仅退款表更新','整体快照更新','无关通知','退款窗口扩大','全局口径改变','门店榜单稳定','门店进出','风险分支切换','单区分区更新','大区进出','大区异常通告','仓配新增通告','库存核验迁移','撤销仓配','四月发票更新','提高审计门槛','改查取消回款']
records=read('event_medians')
keys=['controlled','autonomous']
cell={(r['phase'],r['event'],r['baseline']):float(r['calls']) for r in records if r['phase']in keys and r['method']=='DARP' and r['subset']=='all_runs'}
assert len(cell)==108
fig,axes=plt.subplots(1,2,figsize=(10.5,9.8))
fig.subplots_adjust(left=.237,right=.967,top=.80,bottom=.11,wspace=.08)
fig.text(.046,.942,'每次更新后，本文方法减少了多少次后端调用？',size=18,weight='bold',color=navy)
fig.text(.046,.900,'基线减去本文方法，同一事件四轮配对差的中位数。正数为减少，负数为增加，0 为持平。',size=10.5,color=grey)
limit=max(abs(v)for v in cell.values())
cmap=LinearSegmentedColormap.from_list('difference',['#ab4935','#f0f4f5','#0d7368'])
for i,ax in enumerate(axes):
    vals=np.array([[cell[keys[i],f'E{j:02}',a]for a in arms[:3]]for j in range(1,19)])
    ax.imshow(vals,aspect='auto',cmap=cmap,norm=TwoSlopeNorm(vmin=-limit,vcenter=0,vmax=limit))
    ax.set_title(['受控执行','模型自主执行'][i],weight='bold',size=13,pad=13,color=navy)
    ax.xaxis.set_ticks_position('top')
    ax.set_xticks(range(3),labels[:3],fontsize=10)
    ax.set_yticks(range(18),[f'{j+1:02}    {n}'for j,n in enumerate(names)] if not i else ['']*18,fontsize=10.4)
    ax.tick_params(length=0,pad=7)
    for j in range(18):
        for k in range(3):
            v=vals[j,k]
            ax.text(k,j,f'{v:g}',ha='center',va='center',size=11,weight='bold',color='white' if abs(v)>.56*limit else ('#7b8b92' if v==0 else navy))
    for y in np.arange(.5,17.6):ax.axhline(y,color='white',lw=3 if int(y+.5)%3==0 else .85)
    for x in [.5,1.5]:ax.axvline(x,color='white',lw=1.2)
fig.text(.046,.056,'每个单元格的对比对象是列标题所示基线。仅计交付期 SQL 与知识库检索。未按回答质量筛选。',size=10,color=grey)
fig.text(.046,.029,'四轮用于检查顺序与时间稳定性，不能视为四个独立业务场景。',size=10,color=grey)
save(fig,'by_event')
