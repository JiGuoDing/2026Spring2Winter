"""Operational overview policy, opt-in via executor.gate_factory.

The historic Gate remains available to reproduce the 66-task comparison.
Only an unchanged public fixed read may cross a pending overview control.
Executing a read does not assign it to a new business branch.
"""
from .dependencies import Gate


class FixedOverviewGate(Gate):
    def fixed(self, name, args):
        if self.task != 'T5' or args.get('branch', 'fixed') != 'fixed':
            return False
        step_id = args.get('step_id')
        if name == 'sql_query':
            step = self.sql.get(step_id)
            # Preserve whitespace inside literals and comments. Different SQL
            # can still execute once its controls have returned.
            sql = args.get('sql')
            return bool(step and step['branch']=='fixed' and isinstance(sql,str)
                        and step['sql'].strip().removesuffix(';') == sql.strip().removesuffix(';'))
        if name != 'rag_search':
            return False
        step = self.rag.get(step_id)
        if not step or step['branch'] != 'fixed' or args.get('query_text') != step['query_text']:
            return False
        filters = step['rag_filters']
        # The executor injects the caller's permission, never the model's.
        if 'permission' in args and args['permission'] != filters.get('permission'):
            return False
        return all(args.get(k) == filters.get(k) for k in
                   ('domain','sub_topic','region_scope','store_scope'))

    def defer(self, name, args):
        if self.task != 'T5' or not (self.controls - self.done):
            return super().defer(name,args)
        if self.fixed(name,args):
            key = args['step_id']
            self.log['ordering'].append(dict(turn=self.turn,step=key,
                                             ready=sorted(self.done),wait=[]))
            self.requests[key] = (name,args)
            self.log.setdefault('fixed_before_control',[]).append(dict(turn=self.turn,step=key))
            return None
        if name == 'sql_query':
            # The old SQL-only sales exception did not check step or branch.
            # During pending controls, use the same strict test for all reads.
            wait = sorted(self.controls - self.done)
            self.log['ordering'].append(dict(turn=self.turn,step=args.get('step_id',''),
                                             ready=sorted(self.done),wait=wait))
            self.log['deferred'] += 1
            return '暂缓，未执行。请先取得以下控制信息，下一轮根据实际证据重新决策：'+', '.join(wait)
        return super().defer(name,args)
