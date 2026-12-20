"""Generate the invoice comparison from all accepted rows, with separate timing boundaries."""
import csv
from pathlib import Path
import sys
import matplotlib
matplotlib.use('Agg')
from matplotlib import pyplot as plt,font_manager
from matplotlib.patches import Patch


def draw(tables,dest):
    assert not dest.exists()
    with (tables/'runs.csv').open(encoding='utf-8-sig')as f:
        rows=[r for r in csv.DictReader(f)if r['event']=='E16']
    assert len(rows)==16
    font=Path('C:/Windows/Fonts/msyh.ttc')
    if font.is_file():
        font_manager.fontManager.addfont(font)
        plt.rcParams['font.sans-serif']=[font_manager.FontProperties(fname=font).get_name()]
    else:
        plt.rcParams['font.sans-serif']=['Noto Sans CJK SC','Microsoft YaHei']
    plt.rcParams['axes.unicode_minus']=False
    colors=['#006B60','#CE7620','#516698','#96A1AE']
    labels=['SQL 等待','知识检索等待','模型推理','其他']
    names=['完整重执行','基础依赖图','增强依赖图','按需局部修复']
    fig,axes=plt.subplots(2,2,figsize=(14.5,8.1))
    fig.subplots_adjust(left=.133,right=.962,top=.752,bottom=.151,wspace=.46,hspace=.52)
    fg='#122B45'
    fig.text(.034,.928,'四月发票与审计细则更新后，哪些工作仍需重做？',fontsize=21,color=fg,weight='bold')
    fig.text(.035,.866,'单次联调  /  横轴为更新至交付的秒数  /  方法后列出实际 SQL 与检索调用数  /  两种负载分别定标',fontsize=11.2,color=fg)
    fig.legend(handles=[Patch(facecolor=c,label=t)for c,t in zip(colors,labels)],loc='upper right',
               bbox_to_anchor=(.968,.963),ncol=2,frameon=False,fontsize=10.7)
    for col,(profile,title) in enumerate([('normal','原负载'),('heavy','高负载')]):
        group=[r for r in rows if r['backend']==profile]
        high=max(float(r['wall_ms'])/1000 for r in group)*1.19
        for j,(phase,caption)in enumerate([('controlled','固定计划，隔离工具执行'),('autonomous','26B 自主规划与生成')]):
            ax=axes[j,col]
            items=sorted([r for r in group if r['phase']==phase],key=lambda x:int(x['position']))
            assert len(items)==4
            for i,r in enumerate(items):
                pos=0
                for key,color in zip(['sql_ms','rag_ms','model_ms','other_ms'],colors):
                    cost=float(r[key])/1000
                    ax.barh(i,cost,left=pos,height=.58,color=color)
                    pos+=cost
                assert abs(pos-float(r['wall_ms'])/1000)<1e-5
                ax.text(pos+high*.014,i,f'{pos:.2f}',ha='left',va='center',fontsize=10,color=fg)
            ax.set_yticks(range(4),[f"{label}   {r['sql']} / {r['rag']}"for label,r in zip(names,items)])
            ax.set_xlim(0,high)
            ax.set_ylim(3.59,-.59)
            ax.tick_params(axis='both',labelsize=10,colors=fg,length=0,pad=6)
            ax.set_axisbelow(True)
            ax.grid(axis='x',color='#E1E7EA')
            ax.spines[:].set_visible(False)
            ax.set_title(title+'   ·   '+caption,loc='left',color=fg,fontsize=12.5,pad=12,weight='bold')
    fig.text(.035,.044,'基态构建另计。服务端时间包含在客户端等待中。每组仅执行一次，回答质量待独立评阅。',fontsize=10.5,color='#42566B')
    fig.savefig(dest,dpi=150)
    plt.close(fig)


if __name__=='__main__':
    draw(Path(sys.argv[1]),Path(sys.argv[2]))
