"""Single-brief, four-event exploratory replay against no-answer-cache baselines."""
import argparse
import hashlib
import json
import os
import random
import re
import shutil
import sqlite3
import statistics
import tempfile
import time
import urllib.request
from contextlib import closing
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path


BASE = Path(__file__).resolve().parents[2] / 'db/snapshots/v0.sqlite'
GROUPS = {'sales': ('sales', 'orders'), 'customer': ('refunds', 'returns'),
          'operations': ('inventory', 'shipments')}
SOURCES = {'sales': ('fact_sales_daily', 'net_amount'), 'orders': ('fact_orders', 'net_amount'),
           'refunds': ('fact_refunds', 'net_amount'), 'returns': ('fact_returns', 'net_amount'),
           'inventory': ('fact_inventory_snapshot', 'quantity'), 'shipments': ('fact_shipments', 'quantity')}
METADATA = {'sales': 'Sales and orders are separate fact tables; no row-level linkage supplied.',
            'customer': 'Refunds and returns cover different workflows; counts and amounts are not interchangeable.',
            'operations': 'Inventory is the sum of recorded quantities, not a month-end stock level; shipments are recorded quantities.'}
KEYS = (*GROUPS, 'summary')
MODEL = 'gemma-4-e2b'
ARMS = ('full', 'hybrid', 'repair')
PROMPT = """Write an operations brief in clear English for an analyst. The evidence is synthetic February vs January aggregates, rounded to whole thousands of CNY for amounts and whole units for inventory and shipments. Each series is [January, February]. It is observational: do not assert causes, business outcomes, or aligned cohorts; do not invent measurements. Prefer qualitative directions, not duplicate numeric values in prose. Write independently reusable paragraphs, no references to paragraph order. For any requested section other than summary, describe how its two indicators move and give one concrete check. For summary, write two or three sentences: explicitly compare at least two indicators across different sections using correct directions, then propose one concrete prioritized investigation naming what to inspect or join. If evidence reports incomplete coverage, state that it is a limitation and prioritize checking it. Choose from the evidence and source notes; do not infer causation. Return exactly a JSON object with requested keys and string values. No other keys. Do not write the fixed metric table; it is inserted separately."""


@dataclass(frozen=True)
class Scenario:
    name: str
    path: Path
    source_changes: tuple = ()
    note: str = METADATA['operations']


def ro(path):
    return closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro&immutable=1', uri=True))


def scenarios(tmp):
    old = Scenario('old', BASE)
    def event(name, key, pk, edit):
        db = tmp / (name + '.sqlite')
        shutil.copyfile(BASE, db)
        table = SOURCES[key][0]
        with closing(sqlite3.connect(db)) as conn, conn:
            cur = conn.execute(f"UPDATE {table} SET {edit} WHERE {pk}=(SELECT MIN({pk}) FROM {table} "
                               "WHERE date_key BETWEEN 20240201 AND 20240229 AND currency_code='CNY' AND is_deleted=0)")
            if cur.rowcount != 1:
                raise ValueError(name)
        return Scenario(name, db, (key,))
    return old, [event('sales_row','sales','sales_daily_id','net_amount=net_amount+900000'),
                 event('refund_row','refunds','refunds_id','net_amount=net_amount+300000'),
                 Scenario('inventory_note', BASE, (), METADATA['operations'] +
                          ' The warehouse audit note flags incomplete East warehouse ingestion; do not use these aggregate records to infer stockouts, and check East warehouse coverage before interpreting inventory.'),
                 event('no_effect','orders','orders_id',"updated_at='2024-04-01T00:00:00Z'")]


def fetch(case, old=None):
    series = dict(old['series']) if old else {}
    with ro(case.path) as db:
        for key in case.source_changes if old else SOURCES:
            table, col = SOURCES[key]
            scale = 1 if col == 'quantity' else 1000
            rows = db.execute(f"SELECT date_key/100 AS period, CAST(ROUND(SUM({col}) / ?,0) AS INTEGER) "
                              f"FROM {table} WHERE date_key BETWEEN 20240101 AND 20240229 "
                              "AND currency_code='CNY' AND is_deleted=0 GROUP BY period ORDER BY period", (scale,)).fetchall()
            if [r[0] for r in rows] != [202401, 202402]:
                raise ValueError('incomplete evidence')
            series[key] = [r[1] for r in rows]
    return dict(series=series, notes=dict(METADATA, operations=case.note))


def reference(case):
    with ro(case.path) as db:
        values = {}
        for key, (table, field) in SOURCES.items():
            scale = 1 if field == 'quantity' else 1000
            values[key] = [int((sum(Decimal(str(x[0])) for x in db.execute(
                f"SELECT {field} FROM {table} WHERE currency_code=? AND is_deleted=? AND date_key>=? AND date_key<?",
                ('CNY',0,start,end))) / scale).quantize(Decimal('1'), rounding='ROUND_HALF_UP'))
                           for start,end in ((20240101,20240201),(20240201,20240301))]
        return values


def bundle(ev, key):
    if key == 'summary':
        return ev
    return dict(series={k:ev['series'][k] for k in GROUPS[key]}, notes={key:ev['notes'][key]})


def changed(prior, now):
    return [k for k in KEYS if bundle(prior,k) != bundle(now,k)]


def render(ev, key):
    series = bundle(ev,key)['series']
    # Shared factual rendering. Section notes are emitted verbatim in every arm.
    return '; '.join(f'{k}: {v[0]:,} in January, {v[1]:,} in February '
                     f'({"units" if k in ("inventory","shipments") else "thousand CNY"})' for k,v in series.items()) + '. ' + ev['notes'][key]


def parse(text, keys):
    text = re.sub(r'^```(?:json)?\s*|\s*```$', '', text.strip(), flags=re.I)
    def unique(pairs):
        d = dict(pairs)
        if len(d) != len(pairs):
            raise ValueError('duplicate keys')
        return d
    try:
        d = json.loads(text, object_pairs_hook=unique)
    except ValueError:
        return None
    return d if isinstance(d,dict) and set(d)==set(keys) and all(isinstance(x,str) and len(x.split())>=5 for x in d.values()) else None


def arm(case, mode, prior, seed, call):
    start = time.perf_counter()
    ev = fetch(case, prior)
    fetched = time.perf_counter()
    calls = []
    fallback = None
    delta = changed(prior,ev) if mode == 'repair' else None

    def generate(keys):
        if not keys:
            return {}
        t = time.perf_counter()
        try:
            raw, inp, out = call(keys,ev)
            calls.append(dict(keys=keys, raw=raw, input=inp, output=out, ms=(time.perf_counter()-t)*1000))
            return parse(raw, keys)
        except (ValueError, OSError, KeyError) as exc:
            calls.append(dict(keys=keys, error=type(exc).__name__, input=None, output=None, ms=(time.perf_counter()-t)*1000))
            return None

    if mode == 'repair' and seed:
        patch = generate(delta)
        if patch is None:
            fallback = 'hybrid'
            prose = generate(['summary'])
        else:
            prose = {**seed, **patch}
    else:
        if mode == 'repair':
            fallback = 'hybrid'
        prose = generate(list(KEYS) if mode == 'full' else ['summary'])
    paragraphs = [render(ev,k) + ('\n'+prose[k] if prose and k in prose else '') for k in GROUPS]
    answer = '\n\n'.join([prose['summary'], *paragraphs]) if prose else None
    return dict(ms=(time.perf_counter()-start)*1000, evidence_ms=(fetched-start)*1000, calls=calls,
                fallback=fallback, changed=delta, answer=answer, prose=prose)


def client(url,key):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    def request(route,data=None):
        req = urllib.request.Request(url+route, data=json.dumps(data).encode() if data else None,
                                     headers={'Authorization':f'Bearer {key}','Content-Type':'application/json'})
        with opener.open(req,timeout=45) as result:
            return json.load(result)
    if MODEL not in {d['id'] for d in request('/models')['data']}:
        raise ValueError('fixed model unavailable')

    def call(keys,ev):
        # If summary is requested it needs all evidence; no old prose is included.
        subset = ev if 'summary' in keys else {k:bundle(ev,k) for k in keys}
        r=request('/chat/completions', dict(model=MODEL,temperature=0,seed=1211,max_tokens=550,
                  chat_template_kwargs={'enable_thinking':False}, messages=[{'role':'user',
                  'content':PROMPT+'\nRequested keys: '+json.dumps(keys)+'\nEvidence: '+json.dumps(subset)}]))
        return r['choices'][0]['message']['content'] or '', r['usage']['prompt_tokens'],r['usage']['completion_tokens']
    return call


def run(out, call):
    out.mkdir(parents=True,exist_ok=False)
    with tempfile.TemporaryDirectory() as tmp:
        old,cases=scenarios(Path(tmp))
        warmup=call(['summary'],fetch(old))
        begin=time.perf_counter()
        prior=fetch(old)
        raw,inp,tokens=call(list(KEYS),prior)
        seed=parse(raw,KEYS)
        cold=dict(ms=(time.perf_counter()-begin)*1000,input=inp,output=tokens,raw=raw,valid=bool(seed),
                  prose_bytes=len(json.dumps(seed,ensure_ascii=False).encode('utf8')) if seed else 0)
        refs={x.name:dict(tables=reference(x),note=x.note) for x in [old,*cases]}
        for x in cases:
            if fetch(x,prior)['series'] != refs[x.name]['tables']:
                raise ValueError('reuse disagreed with full independent evidence: '+x.name)
        manifest=dict(model=MODEL, prompt=PROMPT,cold=cold,warmup=warmup,refs=refs,
                      generation=dict(temperature=0,seed=1211,max_tokens=550,enable_thinking=False),
                      source_sha256=hashlib.sha256(BASE.read_bytes()).hexdigest(),
                      snapshots={x.name:hashlib.sha256(x.path.read_bytes()).hexdigest() for x in cases})
        (out/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf8')
        blind, mapping, rows = [], {}, []
        with (out/'runs.jsonl').open('x',encoding='utf8') as stream:
            for repeat in range(3):
                for i,case in enumerate(cases):
                    k=(repeat+i)%3
                    for mode in ARMS[k:]+ARMS[:k]:
                        result=arm(case,mode,prior,seed,call)
                        row=dict(case=case.name,repeat=repeat,arm=mode,**result)
                        rows.append(row)
                        stream.write(json.dumps(row)+'\n')
                        stream.flush()
                        print(f'{case.name}/{repeat+1}/{mode}: {result["ms"]:.0f} ms, output={bool(result["answer"])}',flush=True)
                        blind.append(dict(case=case.name,answer=result['answer']))
                        mapping[len(blind)-1]=[case.name,repeat,mode]
        # Deduplicate identical answers within an event for review, not for timings.
        order=list(range(len(blind)))
        random.Random(1618).shuffle(order)
        dedup, items, key_map = {}, [], {}
        for idx in order:
            item=blind[idx]
            key=(item['case'],item['answer'])
            if key not in dedup:
                label=f'A{len(items)+1:02d}'
                dedup[key]=label
                items.append(dict(id=label,**item))
            key_map.setdefault(dedup[key],[]).append(mapping[idx])
        for filename,body in [('review_blind.json',items),('review_key.json',key_map)]:
            (out/filename).write_text(json.dumps(body,indent=2)+'\n',encoding='utf8')
        stats={}
        for case in cases:
            group=[r for r in rows if r['case']==case.name]
            stats[case.name]={}
            for mode in ARMS:
                ran=[r for r in group if r['arm']==mode]
                hybrid=[r for r in group if r['arm']=='hybrid']
                stats[case.name][mode]=dict(ms=statistics.median(r['ms'] for r in ran),
                    delta_vs_hybrid_ms=statistics.median(r['ms']-b['ms'] for r,b in zip(ran,hybrid)),
                    input_tokens=statistics.median(sum(c['input'] for c in r['calls']) for r in ran)
                    if all(c['input'] is not None for r in ran for c in r['calls']) else None,
                    output_tokens=statistics.median(sum(c['output'] for c in r['calls']) for r in ran)
                    if all(c['output'] is not None for r in ran for c in r['calls']) else None,
                    published=sum(r['answer'] is not None for r in ran),fallbacks=sum(r['fallback'] is not None for r in ran))
        (out/'timings.json').write_text(json.dumps(stats,indent=2)+'\n',encoding='utf8')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args()
    run(args.out,client('http://127.0.0.1:8002/v1',os.environ['DARP_API_KEY']))
