"""Online transport and event execution. Grading happens after the timed request."""
import copy
import hashlib
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import model

ROOT = Path(__file__).resolve().parents[1]
EXP = ROOT/'dataset/darp_eval/exp3_multiscene'
sys.path.insert(0, str(EXP))
import exp3_engine as eng
import run_exp3_multiscene as old
from gpu04_client import RemoteTools, RemoteExecutor, SCALE, read_service_log

clock = time.perf_counter


def elapsed(start):
    return round(1000*(clock()-start), 4)


def encode(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',',':')).encode()


def digest(obj):
    return hashlib.sha256(encode(obj)).hexdigest()


def save(path, obj):
    tmp = path.with_suffix(path.suffix+'.partial')
    tmp.write_bytes(encode(obj)+b'\n')
    tmp.replace(path)


def read(path):
    return json.loads(path.read_bytes())


def append(path, obj):
    with path.open('ab') as fp:
        fp.write(encode(obj)+b'\n')


class TransportError(RuntimeError):
    pass


class ModelFailure(RuntimeError):
    pass


class Client:
    def __init__(self, root):
        self.base, self.key = model.connect(root)
        self.cards = read(model.profile(root))[2]
        self.turns = []
        self.notice = None
        self.thinking = False
        self.output_limit = eng.AGENT_OUTPUT_LIMIT

    def chat(self, *, messages, tools=None, temperature=0., max_tokens=eng.AGENT_OUTPUT_LIMIT):
        outgoing = list(messages)
        if tools:
            # Explicitly supply the identical public update, including for Full-Reexec.
            content = json.loads(outgoing[1]['content'])
            content['notification_summary'] = self.notice
            outgoing[1] = dict(outgoing[1], content=encode(content).decode())
        body = dict(model=model.NAME, messages=outgoing, temperature=temperature,
                    max_tokens=self.output_limit if tools else max_tokens,
                    chat_template_kwargs={'enable_thinking':self.thinking})
        if tools:
            body.update(tools=tools, tool_choice='auto')
        req = urllib.request.Request(self.base+'/chat/completions', data=encode(body),
            headers={'Content-Type':'application/json','Authorization':'Bearer '+self.key})
        start = clock()
        try:
            with urllib.request.urlopen(req,timeout=eng.AGENT_TIMEOUT_S) as response:
                result = json.load(response)
        except urllib.error.HTTPError as exc:
            if exc.code in (400,422):
                self.turns.append(dict(error=exc.code, latency_ms=elapsed(start)))
                raise ModelFailure('model request rejected '+str(exc.code)) from exc
            raise TransportError('model HTTP '+str(exc.code)) from exc
        duration = elapsed(start)
        usage = result['usage']
        cached = (usage.get('prompt_tokens_details') or {}).get('cached_tokens',0) or 0
        choice = result['choices'][0]
        message = choice['message']
        has_thought = any([bool(message.pop(k,None)) for k in ('reasoning','reasoning_content')])
        if cached or (has_thought and not self.thinking):
            raise TransportError('Unexpected prefix cache or reasoning')
        if any(x in (message.get('content') or '') for x in ('<|channel>thought','<think>','<channel|>')):
            raise TransportError('Unparsed reasoning channel')
        self.turns.append(dict(latency_ms=duration, cached_tokens=cached, max_tokens=body['max_tokens'],
                               thought_present=has_thought, thinking=self.thinking,
                               prompt=usage['prompt_tokens'], generated=usage['completion_tokens'],
                               input_hash=digest(outgoing[:2]), choice=choice))
        return dict(choice=choice, latency_ms=duration, cached_tokens=cached)


class Tools(RemoteTools):
    def request(self, name, **params):
        try:
            data = super().request(name, **params)
        except Exception as exc:
            self.failure = 'remote failure: '+name
            raise TransportError(self.failure) from exc
        self.calls[-1]['input'] = digest(params)
        if name == 'sql':
            self.calls[-1]['result'] = digest(eng._strip_non_deterministic_fields(data))
        return data


def timing(calls, turns, total):
    def service(k):
        return sum(c['service_ms'] for c in calls if c['tool']==k)
    model_ms = sum(x['latency_ms'] for x in turns)
    remote_ms = sum(c['client_ms'] for c in calls)
    return dict(wall_ms=total, model_client_ms=model_ms, sql_server_ms=service('sql'),
                rag_server_ms=service('rag'), schema_server_ms=service('schema'),
                transport_and_codec_ms=remote_ms-sum(x['service_ms'] for x in calls),
                local_residual_ms=total-model_ms-remote_ms, gpu04=calls, inference=turns)


class Engine(RemoteExecutor):
    def _run_sql_step(self, **kw):
        start = clock()
        try:
            return super()._run_sql_step(**kw)
        except Exception as exc:
            kw['log'].setdefault('failed_sql',[]).append(
                dict(step=kw['st']['step_id'], error=str(exc), ms=elapsed(start)))
            raise

    def prepare(self, ov, arm):
        idx = len(self.retriever.calls)
        start = clock()
        state = self.warmup_base_state(ov, arm)
        secs = elapsed(start)
        calls = self.retriever.calls[idx:]
        return state, timing(calls, [], secs)

    def deliver(self, ov, state, *, base=False):
        api = self.retriever
        model_client = self.llm_client
        idx, step = len(api.calls), len(model_client.turns)
        model_client.notice = ov['notification']
        start = clock()
        if not base:
            self.apply_update(state, ov)
        update = elapsed(start) if not base else 0
        try:
            record = self._run_replay_on_state(online_visible=ov, arm=state.arm,
                                               state=state, mode='autonomous',base_only=base)
        except (ModelFailure, KeyError, TypeError, ValueError) as exc:
            if not isinstance(exc,ModelFailure) and not any(
                    t.get('choice',{}).get('message',{}).get('tool_calls')
                    for t in model_client.turns[step:]):
                raise
            record = dict(answer_text='', sql_results={}, rag_results={},
                          log=dict(model_failure=str(exc),sql_executed=[],rag_executed=[],
                                   sql_reused=[],rag_reused=[],fallbacks=0))
        total = elapsed(start)
        if getattr(api,'failure',None):
            raise TransportError(api.failure)
        record['timing'] = timing(api.calls[idx:],model_client.turns[step:],total)
        record['timing']['update_ms_included'] = update
        record['timing']['dependency_bytes'] = state.dependency_bytes
        return record


def base_view(ov):
    return dict(ov,target_db=ov['base_db'],target_version_catalog=ov['base_version_catalog'],
                notification=dict(event_id=ov['event_id']+'_base_v0',timestamp=ov['notification']['timestamp'],
                                  snapshot_bumped=False,changed_docs=[],changed_tables=[],changed_partitions=[]))


def engine(root, folder):
    contract, docs, changes, events = old._load_dataset()
    api = Tools(folder,scale=True)
    if api.status['snapshots']!=9 or api.status['background']!=90910:
        raise TransportError('backend mismatch')
    runner = Engine(contract=contract,docs_v0=docs,docs_by_eid=changes,
                    retriever=api,llm_client=Client(root))
    return runner,events


def verify_logs(calls):
    requested = {c['id']:c for c in calls}
    if len(requested)!=len(calls):
        raise TransportError('duplicate client request')
    rows = [x for x in read_service_log(SCALE) if x['id'] in requested]
    if len(rows)!=len(calls) or {x['id'] for x in rows}!=set(requested):
        raise TransportError('missing or duplicate server records')
    for row in rows:
        c = requested[row['id']]
        if (row['tool'],row['service_ms']) != (c['tool'],c['service_ms']):
            raise TransportError('server measurement mismatch')
    return rows
