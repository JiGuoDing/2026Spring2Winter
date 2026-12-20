"""Experiment three. Instrument actual execution, never pass evaluation data to the gate."""
from . import protocol
from .overview_policy import OverviewGate
from .runtime import Engine, eng, clock, elapsed, timing, digest, TransportError


def warm_metrics(t):
    # This residual also includes decoding and bookkeeping. It is not a pure index timer.
    t['non_remote_ms']=t['wall_ms']-sum(c['client_ms'] for c in t['gpu04'])
    return t


class TrialGate(OverviewGate):
    """Recover an omitted optional branch only for a unique unchanged public slot."""
    def defer(self,name,args):
        reason=super().defer(name,args)
        if reason or 'branch' in args:
            return reason
        sid=args.get('step_id')
        step=None
        if name=='sql_query' and sid in self.sql:
            old=self.sql[sid]
            if isinstance(args.get('sql'),str) and old['sql'].strip().removesuffix(';')==args['sql'].strip().removesuffix(';'):
                step=old
        elif name=='rag_search' and sid in self.rag:
            old=self.rag[sid]
            filters=old['rag_filters']
            if (args.get('query_text')==old['query_text'] and
                args.get('permission',filters['permission'])==filters['permission'] and
                all(args.get(k)==filters.get(k) for k in ('domain','sub_topic','region_scope','store_scope'))):
                step=old
        if step and step.get('branch','fixed')!='fixed':
            args['branch']=step['branch']
            self.log.setdefault('inherited_branch',[]).append(dict(turn=self.turn,step=sid,branch=step['branch']))
        return reason


class TrialEngine(Engine):
    gate_factory=TrialGate

    def warmup_base_state(self,online_visible,arm):
        self.trace=[]
        calls=self.retriever.calls
        pos=len(calls)
        started=clock()
        state=super().warmup_base_state(online_visible,arm)
        self.last_warm=warm_metrics(timing(calls[pos:],[],elapsed(started)))
        self.last_warm['metadata_bytes']=state.dependency_bytes
        return state

    def prepare(self,ov,arm):
        state=self.warmup_base_state(ov,arm)
        return state,self.last_warm

    def apply_update(self,state,online_visible):
        pos=len(self.retriever.calls)
        started=clock()
        result=super().apply_update(state,online_visible)
        self.mark_ms=elapsed(started)
        assert pos==len(self.retriever.calls)
        self.marked={kind:[r.step_id for r in getattr(state,kind+'_by_slot').values()
                           if r.pending_verification] for kind in ('sql','rag')}
        return result

    def _make_sql_key(self,**kw):
        self.key=super()._make_sql_key(**kw)
        return self.key

    def _make_rag_key(self,**kw):
        self.key=super()._make_rag_key(**kw)
        return self.key

    def _run_sql_step(self,**kw):
        return self._trace('sql',super()._run_sql_step,kw)

    def _run_rag_step(self,**kw):
        return self._trace('rag',super()._run_rag_step,kw)

    def _trace(self,kind,fn,kw):
        st,state,log=kw['st'],kw['state'],kw['log']
        label=kind+'_reused'
        before=len(log[label])
        pos=len(self.retriever.calls)
        self.key=None
        item=dict(kind=kind,step=st['step_id'],branch=st.get('branch','fixed'),
                  args=st,permission=kw['perm'],action='error')
        self.trace.append(item)
        try:
            value=fn(**kw)
        finally:
            item['calls']=[x['id'] for x in self.retriever.calls[pos:]]
        hit=len(log[label])>before
        item.update(action='reuse' if hit else 'read',key=self.key)
        if hit:
            if kw['arm']=='DepGraph-Base':
                rec=getattr(state,kind+'_by_slot')[(item['branch'],item['step'])]
            else:
                rec=getattr(state,kind+'_by_canon')[self.key]
            item.update(origin=rec.step_id,origin_branch=rec.branch,origin_generation=rec.generation,
                        current_generation=state.generation,source_key=rec.canonical_key,
                        source_permission=rec.permission,pending=rec.pending_verification,
                        same_result=value is rec.result)
            if item['calls'] or rec.pending_verification or rec.canonical_key!=self.key or rec.permission!=kw['perm'] or value is not rec.result:
                raise TransportError('Unsafe reuse')
        if kind=='sql':
            item.update(result=digest([value['columns'],value['rows']]),rows=value['rows'],columns=value['columns'])
        else:
            item['documents']=[(x['doc_id'],x['version'],x['permission'],x['chunk_id'],digest(x['text']),
                                x.get('source')) for x in value['items']]
        return value

    def deliver(self,ov,state,*,base=False):
        self.trace=[]
        self.marked={}
        record=super().deliver(ov,state,base=base)
        record.update(trace=self.trace,marked=self.marked)
        record['timing']['update_ms_included']=0 if base else self.mark_ms
        return record

    def controlled(self,ev,arm):
        ov=ev['online_visible']
        self.trace=[]
        result=self.run_event(online_visible=ov,arm=arm,mode='controlled')
        calls=self.retriever.calls
        count=sum(len(t['calls']) for t in self.trace)
        segment=calls[-count:] if count else []
        assert [x['id'] for x in segment]==[c for t in self.trace for c in t['calls']]
        result.update(trace=self.trace,marked=self.marked,timing=timing(segment,[],result['total_wall_ms']))
        result['timing'].update(dependency_bytes=result['dependency_bytes'],update_ms_included=self.mark_ms)
        # Legacy index_build_ms contains base I/O. Never publish it as registration.
        result.pop('index_build_ms',None)
        passed=protocol.grade(self,ev,result)
        if not passed or set(result['active_branches'])!=set(ev['eval_only']['expected_branches_target']):
            raise ValueError('Controlled oracle mismatch '+ov['event_id']+' '+arm)
        return dict(arm=arm,task=ov['task_id'],structure=ov['structure_type'],warm=self.last_warm,
                    target=result,steps=passed,calls=count,wall=result['total_wall_ms'],
                    inclusive=result['total_wall_ms']+self.last_warm['wall_ms'])


def rubric(engine,events):
    return {k+suffix:protocol.facts(engine,v,base) for k,v in events.items()
            for suffix,base in [('',False),('/v0',True)]}
