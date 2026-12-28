"""Separate discussion and query frames. No imputation of dates or intent."""
from crosscheck import *
from collections import defaultdict
topics=read('community')
queries={x['section']:x for x in read('sql_audit')}
route={x['section']:x['route'] for x in read('sample200')}
notes={x['section']:x for x in read('diagnostics30')}
out=[]
for x in topics:
 i=x['section'];q=queries.get(i,{})
 if i not in route and not q and i not in notes:continue
 t=q.get('registered','')
 why='未抽到关联查询或无链接' if not q else '接口未确认已发布，排除'
 level='暂不纳入'
 if t:
  level='仅登记时间'
  why='未完成业务定义和时点复算'
  if not q['db']:why='缺显式目标库'
  elif q['parsed']=='0':why='静态解析失败'
  elif q['status']=='failed':why='运行失败，另列'
  elif 'unknown' in q['groups']:why='含待识别依赖'
  elif 'links' in q['groups']:why='历史关系表待核验'
  elif 'logs' in q['groups']:why='日志或受限视图待核验'
  elif q['groups']=='event':why='需核准历史字段与筛选语义'
 if i in notes and notes[i]['dependency'] in ('受限','调试'):
  level='暂不纳入';why=notes[i]['threat']
 if i=='114':
  level='可改造候选';why='核对创建口径与时间边界，见 title_case.csv'
 if i=='637':
  level='可改造候选';why='仅验证派生计算，缺符合筛选条件的关联运行时点'
 out.append(dict(section=i,topic_year=x['day'][:4],route=route.get(i,''),qid=q.get('query',''),run=q.get('run',''),year=t[:4],db=q.get('db',''),status=q.get('status',''),disposition=level,reason=why,admitted=0))
write('decisions.csv',out)
print('dispositions',len(out),Counter(x['disposition'] for x in out))
stats=[]
for field,rows in [('topic_year',[x for x in out if x['route']]),('route',[x for x in out if x['route']]),('db',[x for x in out if x['qid']]),('year',[x for x in out if x['qid']])]:
 for k in sorted(set(x[field] for x in rows)):
  group=[x for x in rows if x[field]==k]
  stats.append(dict(frame='topic' if field in ('route','topic_year') else 'query',dimension=field,group=k or 'missing',n=len(group),sampled_query=sum(bool(x['qid']) for x in group),timestamp=sum(bool(x['year']) for x in group),complete=sum(x['status']=='complete' for x in group),static_parse=sum(queries[x['section']]['parsed']=='1' for x in group if x['qid']),admitted=0))
write('coverage.csv',stats)
strata=[]
for a in range(8):
 for flag in (0,1):
  group=[x for x in topics if x['section'][0]==str(a) and int(bool(x['quarry']))==flag]
  if not group:continue
  k=sum(x['sample']=='1' for x in group)
  strata.append(dict(archive=a,linked=flag,topics=len(group),draw=k,share=k/len(group)))
write('strata.csv',strata)
print('with questions',sum(int(x['unique_in_zip'])>0 for x in read('finance_originals')))
print('topic links',sum(bool(x['year'])for x in out if x['route']))
print('query-site overlap',Counter((bool(x['db']),bool(x['year']))for x in out if x['qid']))
print('title-run',next(x for x in out if x['section']=='114'))

