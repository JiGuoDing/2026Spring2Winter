"""Client wall-time decomposition. Plot only complete verified report tables."""
import sys
from pathlib import Path
from .runtime import read


def chart(folder):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    data=read(folder/'summary.json')
    rows=[r for r in data['groups'] if r['phase']=='autonomous']
    assert len(rows)==4 and len({r['n'] for r in rows})==1
    label='Formal' if data['formal'] else 'Integration check only'
    fig,axes=plt.subplots(2,1,figsize=(9,5.6))
    fig.subplots_adjust(left=.22,right=.94,top=.79,bottom=.09,hspace=.58)
    fig.suptitle(f"{label}  /  {rows[0]['n']} tasks per method, all outcomes",fontsize=14,x=.52,y=.975)
    stages=[('model_ms','Model','#476980'),('sql_ms','SQL','#d4832b'),
            ('rag_ms','Retrieval','#168377'),('other_ms','Other incl. schema','#9a7bb4')]
    for i,ax in enumerate(axes):
        left=[0.]*len(rows)
        for k,name,color in stages[i:]:
            width=[r[k]/r['n']/1000 for r in rows]
            ax.barh(range(len(rows)),width,left=left,label=name,color=color,height=.58)
            left=[x+y for x,y in zip(left,width)]
        for j,val in enumerate(left):
            ax.text(val+.01*max(left),j,f'{val:.3f}',va='center',fontsize=9)
        ax.set_yticks(range(len(rows)),[r['arm'] for r in rows])
        ax.invert_yaxis()
        ax.set_xlim(0,max(left)*1.16)
        ax.spines[['top','right','left']].set_visible(False)
        ax.set_axisbelow(True)
        ax.grid(axis='x',alpha=.2)
        ax.set_title(['Mean delivery time (s)','Excluding model wait (s)  /  expanded axis'][i],loc='left',fontsize=11)
    fig.legend(*axes[0].get_legend_handles_labels(),loc='upper center',bbox_to_anchor=(.54,.92),ncol=4,frameon=False)
    with (folder/'latency.png').open('xb') as fp:
        fig.savefig(fp,dpi=165,format='png')
    plt.close(fig)


if __name__=='__main__':
    chart(Path(sys.argv[1]))
