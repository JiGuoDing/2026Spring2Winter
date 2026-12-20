"""Ordering only. No evaluation data, event keys or target plans."""
import re

def norm(sql):
    return ' '.join(sql.strip().rstrip(';').split())

class Gate:
    def __init__(self, online, log):
        self.task=online['task_id']
        self.sql={s['step_id']:s for s in online['sql_steps']}
        self.rag={s['step_id']:s for s in online['rag_steps']}
        self.controls={k for k,s in self.rag.items() if s['role']=='control'}
        self.controls.update(k for k,s in self.sql.items() if s['branch']=='control')
        if self.task=='T2':
            self.controls.update(self.rag)
        if self.task=='T5' and any(d['sub_topic']=='warehouse_exception'
                                   for d in online['notification']['changed_docs']):
            self.controls.add('ops/warehouse_exception')
        self.done=set()
        self.log=log
        self.log['ordering']=[]
        self.log['required']=sorted(self.controls)
        self.log['deferred']=0
        self.log['before_planning']={k:len(log.get(k,())) for k in ('sql_executed','rag_executed')}
        self.turn=0
        self.requests={}

    def prompt(self):
        if not self.controls:
            return ''
        return ('\n按依赖分轮。先发出控制查询 '+', '.join(sorted(self.controls))+
                '，使用原控制模板及完整范围。读回控制结果后，自行决定分支并构造相关查询。'
                '时间与币种仅按新规明确修改。旧模板和默认过滤服从最新政策，逐项核对日期、币种与作废标识（is_deleted=1 为作废行）。'
                '独立步骤可同批提交。若工具反馈暂缓，读到证据后重新判断并发起必要查询。'
                '排名只展开本轮前三名。分区通告引出的新查询应在读回通告之后发起。'
                '同类新增分支沿用对应模板的字段和过滤方式。'+
                ('本任务每个检索和查询均先等待排名。' if self.task in ('T3','T4') else '')+
                '检索结果中 current 是现行规则，reference 是背景资料，不改变业务口径。回答简明，注明口径和出处。')

    def before_turn(self,rag,sql):
        # Only results that have already reached the next model request are eligible.
        self.turn+=1
        for key,(name,args) in self.requests.items():
            if name=='rag_search' and key in rag:
                sub=args.get('sub_topic')
                for item in rag[key]['items']:
                    if item.get('source')=='reference':
                        continue
                    if (args.get('domain'),sub)==('supply','region_sla') and args.get('region_scope')==item.get('region_scope'):
                        self.done.add('sla/'+str(item['region_scope']))
                    if (args.get('domain'),sub)==('ops','warehouse_exception'):
                        self.done.add('ops/warehouse_exception')
                    for sid in self.controls & self.rag.keys():
                        filters=self.rag[sid]['rag_filters']
                        if all(args.get(k)==v for k,v in filters.items() if k!='permission'):
                            self.done.add(sid)
            if name=='sql_query' and key in sql and sql[key]['rows']:
                for sid in self.controls & self.sql.keys():
                    if norm(args['sql'])==norm(self.sql[sid]['sql']):
                        self.done.add(sid)
        self.requests.clear()
        self.log['missing_controls']=sorted(self.controls-self.done)

    def defer(self,name,args):
        key=args.get('step_id','')
        pending=self.controls-self.done
        text=args.get('sql','')
        wait=set()
        if name=='sql_query':
            template=next((s for s in self.sql.values() if norm(s['sql'])==norm(text)),None)
            # An unchanged rank is the control itself. Fixed totals may be requested independently.
            rank=template and template['branch']=='control'
            independent=(template and template['branch']=='fixed' and
                         (self.task=='T6' or (self.task=='T5' and template['step_id']=='sql_t5_sales')))
            if not rank and not independent:
                wait.update(pending)
            if self.task=='T4' and not rank and 'fact_deliveries' in text.lower():
                regions=re.findall(r"region_code\s*=\s*['\"](RG\d+)['\"]",text,re.I)
                wait.update({'sla/'+r.upper() for r in regions}-self.done)
                if not regions and not any(s.startswith('sla/') for s in self.done):
                    wait.add('当前大区履约通告')
        elif name=='rag_search':
            if self.task in ('T3','T4'):
                wait.update(pending)
            if self.task=='T5' and args.get('sub_topic') not in ('refund_policy','warehouse_exception'):
                wait.update(pending)
            if self.task=='T6' and args.get('sub_topic') not in ('finance_standard','audit_threshold'):
                wait.update(pending)
        self.log['ordering'].append(dict(turn=self.turn,step=key,ready=sorted(self.done),wait=sorted(wait)))
        if wait:
            self.log['deferred']+=1
            return '暂缓，未执行。请先取得以下控制信息，下一轮根据实际证据重新决策：'+', '.join(sorted(wait))
        self.requests[key]=(name,args)
        return None
