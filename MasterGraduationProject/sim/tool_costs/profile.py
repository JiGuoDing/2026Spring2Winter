"""Template lookup belongs to the service-time oracle only. Policies see aggregate prices."""
from collections import defaultdict
from dataclasses import replace
import hashlib
import json
import statistics as stats

from sim.contracts import load_cost_profile
from sim.run_safe_reuse import VAL, ROOT, V12_DIR


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def enabled():
    if not __debug__:
        raise RuntimeError("Run with Python assertions enabled")


def verify(path):
    enabled()
    seen=set()
    for line in (path/'SHA256SUMS').read_text(encoding='utf8').splitlines():
        expected, name = line.split('  ', 1)
        p = path/name
        if name in seen or not p.resolve().is_relative_to(path.resolve()) or digest(p) != expected:
            raise ValueError(f"Changed calibration file {name}")
        seen.add(name)
    actual={p.relative_to(path).as_posix() for p in path.rglob('*') if p.is_file() and p!=path/'SHA256SUMS'}
    if seen!=actual or not {'profile.json','protocol.json','finished.json'}<=seen:
        raise ValueError('Incomplete calibration manifest')
    if read(path/'finished.json')['status']!='frozen':
        raise ValueError('Calibration is not frozen')
    for name, expected in read(path/'profile.json')['inputs'].items():
        p = ROOT/name
        if not p.resolve().is_relative_to(ROOT) or digest(p) != expected:
            raise ValueError(f"Changed input {name}")


def prices(sql, rag):
    # Exactly one vote per template, even if a fallback pools several templates.
    import math
    groups = defaultdict(list)
    for j in sql.values():
        for group in ('all',j['difficulty']):
            groups[group].append(j['samples'])
    if set(groups) != {'all','join','nested_agg'}:
        raise ValueError('Missing measured difficulty')
    times = [t for j in rag.values() for t in j['samples']]
    def median(pools):
        units=math.lcm(*(len(p) for p in pools))
        weighted=sorted((x,units//len(p)) for p in pools for x in p)
        n=len(pools)*units
        def rank(index):
            for value,w in weighted:
                if index<w:
                    return value
                index-=w
            raise ValueError('Empty price group')
        return (rank((n-1)//2)+rank(n//2))/2
    return dict(sql_mean={g:stats.fmean(map(stats.fmean,a)) for g,a in groups.items()},
                sql_p50={g:median(a) for g,a in groups.items()},
                rag_mean=stats.fmean(times),rag_p50=stats.median(times))


def estimate(p, env, concurrency):
    base = load_cost_profile("gemma-4-26b-a4b", "gpu_100k", "prod_c1")
    med, avg = p["sql_p50"], p["sql_mean"]
    # Only c=1 observations drive service. Bounded parallel slots add *only* waiting.
    # Concurrency probes are diagnostics, never another service-time multiplier.
    return replace(base, rag_mode="gpu04_hybrid",act_mode="gpu04_"+env,
                   rag_retrieve_ms=p["rag_p50"],act_exec_by_diff_mean=avg,
                   act_exec_by_diff_p50=med,act_exec_mean_ms=avg['all'],act_exec_p50_ms=med['all'],
                   act_sql_contention_mult=1.,act_pool_size=4,
                   act_conc_mean_ms={int(c):r['mean'] for c,r in concurrency.items()},
                   act_conc_p50_ms={int(c):r['p50'] for c,r in concurrency.items()})


class Service:
    """Deterministic potential cost per request/stage, invariant to execution order."""
    def __init__(self, profile, env, stream, queries, seed=42):
        self.env, self.stream, self.seed = env, stream, seed
        self.sql = profile['sql'][env]
        self.queries = queries
        self.rag = defaultdict(list)
        for job in profile['rag'].values():
            self.rag[job['domain'],job['permission']].extend(job['samples'])
        p = prices(self.sql, profile['rag'])
        if p != profile['prices'][env]:
            raise ValueError("Inconsistent estimator and sample pools")
        self.cost = estimate(p,env,profile['probes']['normal'])

    @classmethod
    def load(cls, path, env, stream=VAL):
        verify(path)
        tasks = {}
        with (V12_DIR/'paraphrases_2400.jsonl').open(encoding='utf8') as f:
            for row in map(json.loads,f):
                key = row['query_text']
                if key in tasks and tasks[key]!=row['task_id']:
                    raise ValueError('Ambiguous SQL workload template')
                tasks[key]=row['task_id']
        return cls(read(path/'profile.json'),env,stream,tasks)

    def sample(self, req, stage):
        if stage=='sql':
            key=self.queries[req['query_text']]
            row=self.sql[key]
            values=row['samples']
            source=row['source']
        elif stage=='rag':
            key=(req['domain'],req['permission'])
            values=self.rag.get(key)
            source='domain_permission'
            if not values:
                # Never use a higher permission class to fill an absent stratum.
                values=[v for (_,p),a in self.rag.items() if p==key[1] for v in a]
                source='permission'
            if not values:
                raise ValueError(f'No RAG permission sample {key}')
        else:
            raise ValueError(stage)
        token=f"{self.seed}|{self.stream}|{req['req_id']}|{stage}"
        idx=int.from_bytes(hashlib.blake2b(token.encode(),digest_size=8).digest(),'big')%len(values)
        return values[idx],source
