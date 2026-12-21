"""Isolated result-identity experiment, preserving the locked historical simulator."""
import csv, gzip, json, os, sys, hashlib
from collections import Counter, defaultdict
from pathlib import Path
from sim import formal_combined as old, formal_costs as fc
from sim.tool_costs import validate as val
from sim.formal_costs import read,digest,ROOT,V12_DIR,PROFILE,TEST_STREAMS,ENV,stem

OUT=ROOT/'sim/results'/os.environ.get('REKEY_BATCH','result_key_v2_20261221')
DATA=OUT/'holdout'
NEW=('v1_test_7','v1_test_8','v1_test_9')
SQL={r['key']:r['sql'] for r in read(PROFILE/'protocol.json')['sql']}
def lines(p):
    with p.open(encoding='utf8') as f:
        return list(map(json.loads,f))
def dump(p,obj):
    with p.open('x',encoding='utf8') as f:
        json.dump(obj,f,ensure_ascii=False,indent=2)
def table(p,rows):
    rows=list(rows)
    with p.open('x',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=dict.fromkeys(k for r in rows for k in r))
        w.writeheader()
        w.writerows(rows)
def readcsv(p):
    with (gzip.open(p,'rt',encoding='utf8') if p.suffix=='.gz' else p.open(encoding='utf-8-sig')) as f:
        return list(csv.DictReader(f))
def stamps(paths):
    return {p.relative_to(ROOT).as_posix():digest(p) for p in sorted(set(paths)) if p.is_file() and '__pycache__' not in p.parts}
def source(s):
    return DATA if s in NEW else V12_DIR
def requests(s):
    return lines(source(s)/'streams'/f'{s}.jsonl')
def check_history():
    fc.verify(PROFILE)
    assert digest(PROFILE/'SHA256SUMS')==fc.LOCK
    for d in (old.OLD,old.EXP,fc.VALDIR):
        assert fc.manifest(d)==(d/'SHA256SUMS').read_text(encoding='utf8'),d
    paths=[*V12_DIR.rglob('*'),*(ROOT/'thesis').rglob('*.md'),old.OLD/'SHA256SUMS',old.EXP/'SHA256SUMS',
           PROFILE/'SHA256SUMS',fc.VALDIR/'SHA256SUMS',*[ROOT/x for x in read(PROFILE/'profile.json')['inputs']]]
    assert digest(next((ROOT/'thesis/ch1').glob('*改后初稿_第六版.md'))).upper()=='FDBA3DC5A03299E883D19E6D25A9D4A433731754609A8796675C882425BD334F'
    return stamps(paths)
