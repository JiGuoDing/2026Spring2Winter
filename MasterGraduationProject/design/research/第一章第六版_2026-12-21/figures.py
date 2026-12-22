"""Build eight chapter figures and seven tables. --section11 renders only the revised panel."""
from pathlib import Path
import csv,json,hashlib,sys
import matplotlib as mpl
mpl.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
import numpy as np
H=Path(__file__).resolve().parent
root=H.parents[2]
out=root/'thesis/ch1/figures/v6'
out.mkdir(parents=True,exist_ok=True)
M='exp_motivation/review_20261222/evidence/'
A='sim/results/v5_tool_formal_20261221_review/stats/'
B='sim/results/v5_exp2_combined_20261221_r2_review/stats/'
C='docs/operations/exp3_formal_20261220_1553/tables/'
sources={}
def read(path):
    p=root/path
    sources[path]=hashlib.sha256(p.read_bytes()).hexdigest()
    with p.open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
m=[r for r in read(M+'risk.csv') if r['rule']!='instant']
profiles=[r for r in read(M+'costs.csv') if int(r['n'])==300]
for name in ('totals','subject','capacity','updates'):
    read(M+name+'.csv')
a={(r['env'],r['method']):r for r in read(A+'metrics.csv') if r['case']=='gate' and r['stream']=='all'}
b={(r['env'],int(r['capacity']),r['method']):r for r in read(B+'metrics.csv') if r['stream']=='all'}
c=[r for r in read(C+'deliveries.csv') if r['role']=='target']
g={(r['phase'],r['arm']):r for r in read(C+'groups.csv')}
e=[r for r in read(C+'event_medians.csv') if r['phase']=='controlled' and r['subset']=='all_runs' and r['baseline']=='DepGraph-Strong']
assert len(e)==18 and len(c)==640 and len(a)==21 and len(b)==72
arms=['Full-Reexec','DepGraph-Base','DepGraph-Strong','DARP']
names=['完整重执行','基本依赖图','增强依赖图','按需局部修复']
aut=[r for r in c if r['phase']=='autonomous']
ok=[k for k in sorted(set(r['event'] for r in aut)) if all(r['dual']=='True' for r in aut if r['event']==k)]
assert len(ok)==13
def aggregate(arm):
    rows=[r for r in aut if r['arm']==arm and r['event'] in ok]
    assert len(rows)==52
    return {k:sum(float(r[k]) for r in rows) for k in ('calls','sql','rag','wall_ms','model_ms','backend_ms','other_ms')}
d=[aggregate(arm) for arm in arms]
assert [r['calls'] for r in d]==[360,200,172,140]
env=['normal','heavy']
cap=1036217
lru='unified_lru_v5'
old='unified_gdsf_avoided'
new='unified_gdsf_combined'
fixed='fixed_gdsf_combined'
models={lru:'LRU','unified_gdsf_cover':'覆盖包 GDSF',old:'重算成本改进','unified_gdsf_shared':'仅增加共享分摊','unified_gdsf_selective':'仅增加选择性淘汰','priority':'无条件优先淘汰',fixed:'同估值固定分区',new:'组合改进'}
gates={'v4_exact_only':'仅精确复用','v4_fixed_cosine':'固定余弦阈值','v5_structure_only':'仅结构门控','v5_lightweight_feedback':'原反馈门控','subject_only':'增加业务对象校验','exposure_only':'增加自适应时效','fixed60':'对象校验与固定 60 分钟','fixed120':'对象校验与固定 120 分钟','adaptive':'对象校验与自适应时效'}
def val(r,k):return float(r[k])
def fmt(r,k):return f'{val(r,k):.2f}'
def table(cols,rows):
    return '\n'.join('| '+' | '.join(map(str,row))+' |' for row in [cols,['---']+['---:']*(len(cols)-1),*rows])
tables={}
tables[1]=table(['回答复用策略','每百安全复用','每百误用','均值 / ms','P95 / ms'],
 [[label,*[fmt(a['normal',k],f) for f in ('safe_per100','unsafe_per100','mean_ms','p95_ms')]] for k,label in gates.items()])
def pair(method,key):
    return ' / '.join((fmt(r,key) if key.endswith('ms') else str(int(val(r,key)))) for r in [b[x,cap,method] for x in env])
tables[2]=table(['留存策略','均值 / ms','安全复用次数','误用次数'],[[label,*[pair(k,f) for f in ('mean_ms','safe','unsafe')]] for k,label in models.items()])
tables[3]=table(['留存策略','SQL 次数','检索次数','P95 / ms'],[[models[k],*[pair(k,f) for f in ('sql','rag','p95_ms')]] for k in (lru,old,new)])
rows=[]
for z in sorted({key[1] for key in b}):
    for j,x in enumerate(env):
        t=b[x,z,new]
        diff=lambda k: f"{100*(1-val(t,'mean_ms')/val(b[x,z,k],'mean_ms')):.2f}%"
        rows.append([f"{z:,} · "+['常规','高成本'][j],*[diff(k) for k in (lru,old,fixed)],f"{int(t['unsafe'])-int(b[x,z,lru]['unsafe']):+d}"])
tables[4]=table(['预算 / B 与成本档','较 LRU','较重算成本改进','较固定分区','误用较 LRU / 次'],rows)
tables[5]=table(['方法','受控 SQL','受控检索','受控合计','自主合计','自主交付 / s','自主双通过'],
 [[label,*[g['controlled',k][f] for f in ('sql','rag','calls')],g['autonomous',k]['calls'],f"{val(g['autonomous',k],'wall_ms')/1000:.2f}",g['autonomous',k]['dual']+'/72'] for k,label in zip(arms,names)])
tables[6]=table(['方法','SQL','检索','合计','后端 / s','交付 / s'],[[label,*[int(r[k]) for k in ('sql','rag','calls')],*[f'{r[k]/1000:.2f}' for k in ('backend_ms','wall_ms')]] for r,label in zip(d,names)])
assert [r['model'] for r in profiles]==['qwen3.8-27b (xhigh)','gemma-4-26b-a4b']
cost_table=table(['模型配置','规划 / s','检索 / s','工具网关 / s','回答生成 / s','外部阶段占比'],
    [[name,*[f'{val(r,k)/1000:.2f}' for k in ('plan_ms','rag_ms','act_ms','resp_ms')],
      fmt(r,'external_pct')+'%'] for name,r in zip(['Qwen3.8-27B（xhigh）','Gemma-4-26B-A4B'],profiles)])
tables={1:cost_table,**{k+1:v for k,v in tables.items()}}
mpl.rcParams.update({'font.family':'Microsoft YaHei','font.size':10,'svg.hashsalt':'thesis-chapter-1-v6','pdf.fonttype':42,'axes.spines.top':False,'axes.spines.right':False,'axes.spines.left':False,'axes.spines.bottom':False,'axes.axisbelow':True,'axes.unicode_minus':False,'xtick.major.size':0,'ytick.major.size':0})
blue='#185681';teal='#007769'; amber='#a54c11'; dark='#172e42';grey='#627384'
mpl.rcParams.update({'text.color':dark,'xtick.color':dark,'ytick.color':dark,'axes.labelcolor':dark})
data={}
def save(i,fig,values):
    data[i]=values
    stem='fig1-1-risk' if i==1 else f'fig1-{i}'
    if i!=1 and '--section11' in sys.argv:
        plt.close(fig)
        return
    for ext in ['svg','pdf','png']:
        meta={'Date':None} if ext=='svg' else {'CreationDate':None,'ModDate':None} if ext=='pdf' else {}
        fig.savefig(out/f'{stem}.{ext}',bbox_inches='tight',pad_inches=.08,dpi=300,metadata=meta)
    plt.close(fig)
def axis(ax,labels,title):
    ax.set_yticks(range(len(labels)),labels)
    ax.invert_yaxis()
    ax.grid(axis='x',color='#dae2e6',lw=.7)
    ax.set_title(title,fontsize=10.5,pad=10)
assert [r['rule'] for r in m]==['similarity','subject_ok','visible']
assert all(int(r['total'])==7199 and int(r['candidates'])==5065 for r in m)
fig,aa=plt.subplots(1,2,figsize=(6.5,1.66),gridspec_kw={'wspace':.21})
for j,(key,title) in enumerate([('safe','每百次请求有效复用次数'),('unsafe','每百次请求误用次数')]):
    ax=aa[j]
    vals=[100*val(r,key)/val(r,'total') for r in m]
    ax.barh(range(3),vals,color=[blue,amber][j],height=.49)
    axis(ax,['仅按相似度','再核对业务对象','再核对可见版本'] if j==0 else ['']*3,title)
    ax.set(xlim=(0,[70,21][j]),xticks=[[0,20,40,60],[0,5,10,15,20]][j])
    for y,v in enumerate(vals):ax.text(v+[1.25,.4][j],y,f'{v:.2f}',va='center',fontsize=9.5)
save(1,fig,m)
def diagram(n,boxes,links,notes):
    fig,ax=plt.subplots(figsize=(7,2.48))
    ax.set(xlim=(0,7),ylim=(0,2.5));ax.axis('off')
    for x,y,w,title,msg,color in boxes:
        ax.add_patch(Rectangle((x,y),w,.76,edgecolor=color,facecolor='#f6f9fb',lw=1.1))
        ax.text(x+w/2,y+.52,title,ha='center',va='center',color=color,weight='bold',fontsize=10.5)
        ax.text(x+w/2,y+.22,msg,ha='center',va='center',fontsize=9.5)
    for p,q in links:ax.annotate('',q,p,arrowprops=dict(arrowstyle='->',lw=1.25,color=grey))
    for x,y,t in notes:ax.text(x,y,t,ha='center',va='center',fontsize=9,color=dark)
    save(n,fig,{'boxes':boxes,'links':links,'notes':notes})
diagram(2,[(0,1.65,1.45,'请求到达','绑定权限与参数',blue),(2.03,1.65,2.52,'判断回答复用资格','检查版本、时效与语义',blue),(5.35,1.65,1.62,'直接交付','复用已有回答',teal),(0,.08,1.45,'外部更新','通知与读取范围',amber),(2.03,.08,2.52,'沿当前依赖执行','可用步骤复用，其余重做',teal),(5.35,.08,1.62,'生成并交付','按价值选择留存',blue)],
 [((1.45,2.03),(2.03,2.03)),((4.55,2.03),(5.35,2.03)),((3.29,1.65),(3.29,.84)),((1.45,.46),(2.03,.46)),((4.55,.46),(5.35,.46)),((.72,.84),(2.3,1.65))],[(4.95,2.22,'通过'),(3.93,1.27,'无合格回答'),(.82,1.36,'标记失效')])
diagram(3,[(0,1.61,1.48,'计划','已驻留',teal),(1.8,1.61,1.48,'知识检索','证据缺失',amber),(3.6,1.61,1.48,'数据库查询','已驻留',teal),(5.4,1.61,1.48,'最终回答','需要生成',blue),(0,.52,1.48,'参数绑定','命中开销',teal),(1.8,.52,1.48,'检索与重排','执行开销',amber),(3.6,.52,1.48,'读取结果','命中开销',teal),(5.4,.52,1.48,'回答生成','生成开销',blue)],
 [((x,1.61),(x,1.28)) for x in (.74,2.54,4.34,6.14)],[(3.44,.17,'直接复用回答可节省的时间估计 ＝ 下排各步开销之和 − 直接返回开销')])

fig,ax=plt.subplots(figsize=(6.55,3.06))
pts=[]
for k,label,dx,dy in [('v5_lightweight_feedback','原反馈',7,-4),('subject_only','仅加对象',6,3),('exposure_only','仅加时效',4,5),('fixed60','固定 60 分钟',7,-4),('fixed120','固定 120 分钟',8,-3),('adaptive','联合自适应',-24,14),('v5_structure_only','仅结构',-52,-1),('v4_fixed_cosine','固定余弦',-48,7)]:
    r=a['normal',k];x,y=[val(r,f) for f in ('unsafe_per100','safe_per100')]
    pts.append([k,x,y])
    ax.scatter(x,y,s=78 if k=='adaptive' else 39,color=teal if k=='adaptive' else blue,marker='D' if k=='adaptive' else 'o')
    ax.annotate(label,(x,y),xytext=(dx,dy),textcoords='offset points',color=teal if k=='adaptive' else dark)
ax.set(xlim=(1.1,6.55),ylim=(44,77),xlabel='每百请求误用次数（越少越好）',ylabel='每百请求安全复用次数')
ax.grid(color='#dae2e6',lw=.65)
save(4,fig,pts)
def doub(ax,labels,values,title,limits,places):
    for j,col in enumerate([blue,'#de9660']):
        y=np.arange(len(labels))+(j-.5)*.34
        ax.barh(y,values[j],height=.30,color=col,label=['常规','高成本'][j],edgecolor=dark,lw=.4,hatch=['','///'][j])
        for row,v in zip(y,values[j]):
            ax.annotate(f'{v:.{places}f}',(v,row),xytext=(3 if v>=0 else -3,0),textcoords='offset points',va='center',ha='left' if v>=0 else 'right',fontsize=8.9)
    axis(ax,labels,title)
    ax.set_xlim(*limits)
    ax.axvline(0,color=grey,linewidth=.7)
def legend(fig,ax):
    fig.legend(*ax.get_legend_handles_labels(),loc='lower center',bbox_to_anchor=(.5,-.07),frameon=False,ncol=2)
fig,aa=plt.subplots(1,2,figsize=(5.72,3.15),gridspec_kw={'wspace':.16})
keys=[lru,old,'unified_gdsf_shared','unified_gdsf_selective',new]
plots=[]
for j,key in enumerate(['mean_ms','p95_ms']):
    vs=[[val(b[x,cap,k],key) for k in keys] for x in env]
    plots.append([key,keys,vs])
    doub(aa[j],[models[k] for k in keys] if not j else ['']*len(keys),vs,['平均时延（ms）','第 95 百分位（ms）'][j],(0,[2980,10400][j]),0)
legend(fig,aa[0]);save(5,fig,plots)
fig,aa=plt.subplots(1,2,figsize=(6.25,2.93),gridspec_kw={'wspace':.10})
plots=[]
for j,ref in enumerate([lru,old]):
    vs=[[val(b[x,cap,ref],k)-val(b[x,cap,new],k) for k in ['plan_ms','rag_ms','act_ms','resp_ms']] for x in env]
    plots.append([ref,vs])
    doub(aa[j],['规划','检索','SQL','生成'] if not j else ['']*4,vs,['相对 LRU 节省（ms）','相对重算成本改进节省（ms）'][j],(-180,279),1)
legend(fig,aa[0]);save(6,fig,plots)
fig,ax=plt.subplots(figsize=(5.62,2.8))
ev=[r for r in e if float(r['calls'])>0]
assert [r['event'] for r in ev]==['E01','E04','E10','E12','E13','E16']
for i,r in enumerate(ev):
    t='SQL' if val(r,'sql') else '检索'
    v=val(r,'calls');isok=r['event'] in ok
    ax.barh(i,v,height=.55,color=blue if t=='SQL' else teal,hatch='' if isok else '///',edgecolor='white')
    ax.text(v+.05,i,f'{t} {v:.0f} 次'+('' if isok else ' *'),va='center')
axis(ax,['月报增补说明','无关包材通知','单区库存变更','区域异常通告','仓配新增通告','四月发票更新'],'每轮较增强依赖图减少的后端调用次数')
ax.set(xlim=(0,3.8),xticks=[0,1,2,3])
save(7,fig,ev)
fig,ax=plt.subplots(figsize=(5.6,2.65))
offset=np.zeros(4)
for j,(k,label,col) in enumerate([('model_ms','模型等待',blue),('backend_ms','后端访问',teal),('other_ms','其他','#d4a265')]):
    v=np.array([r[k]/1000 for r in d])
    ax.barh(range(4),v,left=offset,label=label,height=.57,color=col,hatch=['','///','...'][j],edgecolor='white',lw=.3)
    if j==0:
        for i,t in enumerate(v):ax.text(t/2,i,f'{t:.1f}',color='white',ha='center',va='center')
    offset+=v
for i,t in enumerate(offset):ax.text(t+7,i,f'{t:.2f}',va='center')
axis(ax,names,'共同通过的 13 个事件，四轮累计交付时间（s）')
ax.set_xlim(0,900)
ax.legend(loc='upper center',bbox_to_anchor=(.5,-.1),ncol=3,frameon=False)
save(8,fig,d)
(H/'chart-data.json').write_text(json.dumps(dict(sha256=sources,figures=data,tables=tables,common=ok),ensure_ascii=False,indent=2)+'\n',encoding='utf8')
print('Chapter inventory: 8 figures, 7 tables. Common events:',ok)
