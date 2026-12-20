"""Controlled workload figure derived from actual matched requests, no latency projection."""
from pathlib import Path
from collections import Counter,defaultdict
import sys
from .trial_audit import read_phase
from .window_analysis import contrast

NAMES={'E01':'月报补充说明','E04':'无关包材通知','E10':'大区库存局部更新',
       'E12':'大区异常通告','E13':'仓配新规','E16':'四月发票更新'}


def chart(root,out):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    from matplotlib.patches import Patch
    font=next(f for f in ['Microsoft YaHei','Noto Sans CJK SC','SimHei']if
              any(x.name==f for x in font_manager.fontManager.ttflist))
    plt.rcParams.update({'font.family':font,'text.color':'#192F43','axes.labelcolor':'#345266',
        'axes.spines.top':False,'axes.spines.right':False,'axes.spines.left':False,
        'axes.spines.bottom':False,'axes.axisbelow':True,'xtick.color':'#577385',
        'ytick.color':'#203A4D','axes.unicode_minus':False})
    lock,_,rows=read_phase(root,'controlled','scale',False,set())
    counts=defaultdict(Counter)
    saved=defaultdict(Counter)
    both=0
    for case in lock['cases']:
        ev=case['event']
        block={r['arm']:r for r in rows if r['event']==ev}
        assert all(r['steps']for r in block.values())
        for arm,x in block.items():
            counts[arm].update(c['tool']for c in x['target']['timing']['gpu04'])
        for p in contrast('controlled',block['DepGraph-Strong'],block['DARP']):
            assert p['category']!='added'
            if p['category']=='removed':
                saved[ev][p['tool']]+=p['before_ms']/1000
            else:
                both+=p['delta_ms']/1000
    keys=sorted(saved,key=lambda e:-sum(saved[e].values()))
    assert set(keys)==set(NAMES)
    fig=plt.figure(figsize=(11.8,6.2),facecolor='white')
    fig.text(.046,.905,'更新后还要访问多少次后端？',size=19,weight='bold')
    fig.text(.046,.84,'受控联调   /   18 个更新事件，每种方法单轮执行，固定目标计划，按交付阶段统计',size=11,color='#526978')
    colors=['#3C648E','#168079']
    fig.legend(handles=[Patch(color=c,label=l)for c,l in zip(colors,['SQL 查询','知识检索'])],
               loc='upper right',bbox_to_anchor=(.96,.958),frameon=False,ncol=2)
    left=fig.add_axes([.157,.26,.295,.42])
    right=fig.add_axes([.672,.26,.278,.42])
    fig.text(.046,.733,'各方法的实际访问次数',size=13,weight='bold')
    fig.text(.518,.733,'相对增强依赖图，跳过的请求原本耗时多久？',size=13,weight='bold')
    for ax,values,labels,ticks,end,fmt in [
          (left,list(counts.values()),['完整重执行','基础依赖图','增强依赖图','按需局部修复'],[0,50,100,150],158,'{:.0f}'),
          (right,[saved[k] for k in keys],[NAMES[k] for k in keys],[0,1,2],2.65,'{:.2f} 秒')]:
        ax.set_xlim(0,end)
        ax.set_xticks(ticks)
        ax.grid(axis='x',color='#E1E9ED',lw=.7)
        ax.tick_params(length=0,pad=8)
        ax.set_yticks(range(len(values)),labels)
        ax.invert_yaxis()
        for i,v in enumerate(values):
            x=0
            for color,tool in zip(colors,['sql','rag']):
                w=v[tool]
                ax.barh(i,w,left=x,height=.57,color=color)
                if ax==left:
                    ax.text(x+w/2,i,str(w),ha='center',va='center',color='white',size=10)
                x+=w
            ax.text(x+end*.025,i,fmt.format(x),va='center',size=10)
    avoided=sum(sum(x.values())for x in saved.values())
    fig.text(.046,.114,f'6 个事件减少访问，另 12 个持平。跳过请求的基线等待共 {avoided:.2f} 秒，双方共同请求的等待差为 {both:+.2f} 秒，实际后端净节省 {avoided+both:.2f} 秒。',size=11)
    fig.text(.046,.058,'右图按增强依赖图的实测客户端等待求和。两图均不包含初态构建、模型推理和字段查询。',size=10,color='#526978')
    with out.open('xb')as f:
        fig.savefig(f,dpi=148,format='png')
    plt.close(fig)


if __name__=='__main__':
    chart(Path(sys.argv[1]),Path(sys.argv[2]))
