"""Recompute both simulations, including a separately labelled 70% legacy control."""
import csv
import dataclasses
import gzip
import json
import sys
from pathlib import Path
from unittest.mock import patch

from sim import c4_queue_and_runner as core, run_v5_experiments as exp
from sim import run_v5_gdsf as capacity, audit_v5_gdsf as checks


def replay(bundle, cfg, cost, dest):
    data = dest / f"{cfg.stream_name}_{cfg.c1_mode}.csv.gz"
    record = core.OfflineEvaluator.record_request_outcome
    ids = set()
    with gzip.open(data, 'xt', encoding='utf8', newline='') as f:
        write = csv.writer(f).writerow
        write(['req_id', 'response', 'fg_ms', 'correct', 'unsafe', 'stale'])

        def observed(evaluator, **kw):
            old = evaluator.silent_stale_hits
            record(evaluator, **kw)
            rid = kw['r_raw']['req_id']
            assert rid not in ids
            ids.add(rid)
            write([rid, kw['hit_kind'], kw['fg_ms'], evaluator.accurate_flags[-1],
                   1 - evaluator.safe_flags[-1], evaluator.silent_stale_hits - old])

        with patch.object(core.OfflineEvaluator, 'record_request_outcome', observed):
            result = core.run_simulation(bundle, cfg, cost=cost)
    assert len(ids) == 15000 and not result['known_stale_hits']
    data.with_suffix('.json').write_text(json.dumps(result, ensure_ascii=False), encoding='utf8')
    return result


def main(folder):
    folder.mkdir(parents=True, exist_ok=False)
    bundle = exp.DatasetBundle(exp.V12_DIR)
    lock = json.loads(exp.V4_LOCK.read_text('utf8'))
    hp = lock['locked_hyperparams']
    profile = "gemma-4-26b-a4b|gpu_100k"
    cost = exp.load_cost_profile(*profile.split('|'), 'prod_c1')
    assert abs(cost.repair_gold_acc_full - 29/30) < .0001
    raw = {(r['c1_mode'], r['stream']): r for r in exp._load_v4_c1_baselines()}
    labels = {m: 'v4_' + m for m in exp.V4_MODES}
    labels.update(structure_only_v5='v5_structure_only', lightweight_feedback_v5='v5_lightweight_feedback')
    saved = json.loads((exp.DEFAULT_OUT / 'summary_report.json').read_text('utf8'))
    baseline = {(r['c1_mode'], r['stream']): r for r in saved['exp1_unrounded_rows']}
    for historical in (True, False):
        dest = folder / ('reconstructed_070' if historical else 'safety')
        dest.mkdir()
        rows = []
        for mode in (exp.V4_MODES if historical else labels):
            for stream in exp.TEST_STREAMS:
                assert len(bundle.get_updates(stream)) == 200
                cfg = core.SimConfig(
                    stream_name=stream, c1_mode=mode, model_slot=profile.split('|')[0],
                    rag_mode='gpu_100k', act_mode='prod_c1', capacity_tier=.25,
                    c2_policy='route_y_c2', c3_policy='lazy_ondemand',
                    tau_cls=hp['tau_cls'], decay_gamma=hp['decay_gamma'],
                    bg_queue_mode='preemptible_idle', use_queue_c4=True,
                    arrival_compression=float(lock['operational_compression']),
                    d_slo_ms=float(lock['d_slo_ms_by_profile'][profile]),
                    fixed_eval_window_s=float(lock['fixed_eval_window_s']),
                    snapshot_boundaries_s=tuple(lock['snapshot_boundaries_s']),
                    budget_rate_ms_per_s=float(hp['budget_rate_ms_per_s_by_profile'][profile]),
                    bucket_cap_ms=float(hp['round_budget_ms_by_profile'][profile]), seed=42)
                cm = dataclasses.replace(cost, repair_gold_acc_full=.70) if historical else cost
                result = replay(bundle, cfg, cm, dest)
                row = exp._extract_exp1_row(result, labels[mode], 100*cm.repair_gold_acc_full)
                reference = (raw if historical else baseline)[mode, stream]
                fields = ['accuracy_pct','delta_acc_ucb_pct','fg_mean_ms','fg_p95_ms']
                if not historical:
                    fields += ['unsafe_reuses','silent_stale_hits','resp_exact_hits','resp_sem_hits',
                               'resp_sem_tp','known_stale_hits','good_requests']
                row['reference_differences'] = ','.join(
                    k for k in fields if abs(float(row[k])-float(reference[k])) > .001)
                print(dest.name, mode, stream, row['reference_differences'] or 'match', flush=True)
                rows.append(row)
        with (dest/'table.csv').open('x',encoding='utf8',newline='') as f:
            writer = csv.DictWriter(f,fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    out = folder/'capacity'
    out.mkdir()
    for stream in exp.TEST_STREAMS:
        for policy in capacity.POLICIES:
            r = capacity.run_one(policy, stream, bundle, out)
            print(stream, policy, r['fg_mean_ms'], flush=True)
    checks.verify(out, write=True)
    print('PASS 18 + 21 formal simulation groups', flush=True)


if __name__ == '__main__':
    main(Path(sys.argv[1]))
