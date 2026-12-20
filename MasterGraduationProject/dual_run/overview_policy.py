"""Use only relevant controls for the original monthly and warehouse templates."""
from .overview_gate import FixedOverviewGate


class OverviewGate(FixedOverviewGate):
    def _original_dynamic(self, name, args):
        step_id = args.get('step_id')
        if name == 'sql_query':
            step = self.sql.get(step_id)
            sql = args.get('sql')
            return bool(step and step['branch']=='dynamic' and isinstance(sql,str)
                        and args.get('branch',step['branch'])==step['branch']
                        and step['sql'].strip().removesuffix(';')==sql.strip().removesuffix(';'))
        if name != 'rag_search':
            return False
        step = self.rag.get(step_id)
        if not step or step['branch']!='dynamic_warehouse':
            return False
        expected = step['rag_filters']
        return (args.get('branch',step['branch'])==step['branch']
                and args.get('query_text')==step['query_text']
                and args.get('permission',expected.get('permission'))==expected.get('permission')
                and all(args.get(k)==expected.get(k) for k in
                        ('domain','sub_topic','region_scope','store_scope')))

    def defer(self,name,args):
        # A new exception notice governs newly generated reads. Existing
        # templates depend on the policy deciding whether the branch survives.
        notice='ops/warehouse_exception'
        if (self.task!='T5' or notice not in self.controls or notice in self.done
                or not self._original_dynamic(name,args)):
            return super().defer(name,args)
        wait=sorted(self.controls-self.done-{notice})
        key=args['step_id']
        self.log['ordering'].append(dict(turn=self.turn,step=key,ready=sorted(self.done),wait=wait))
        if wait:
            self.log['deferred']+=1
            return (f'暂缓，{key} 尚未执行。请先读取 '+', '.join(wait)+
                    '。请根据该政策复核这个原有步骤，若未被取消或替换，请重新提交。新增通告的补查不替代原有步骤。')
        self.requests[key]=(name,args)
        return None
