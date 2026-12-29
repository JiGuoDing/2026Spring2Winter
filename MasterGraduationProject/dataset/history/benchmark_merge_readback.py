"""Retry only the separate control read. DuckDB emits progress before its JSON."""
from concurrent.futures import ThreadPoolExecutor
from benchmark_merge import BATCHES,check_parts,m,dump,rpc


def reread(n):
    assert n in BATCHES
    row=m.result(f'benchmark_merge{n}_merge')
    spec=row['spec']
    ack=row['merge']['ack']
    assert spec['end']==n and spec['benchmark'] and not spec['shadow']
    assert not (m.R/f'benchmark_merge{n}_readback.json').exists()
    reply=rpc('gpu04','readback',spec,ack=ack)
    check_parts(reply['partitions'],row['merge']['report']['opening_ids'])
    assert reply['partitions']==row['merge']['report']['checked']
    dump(f'{n}_readback',dict(end=n,readback=reply,finished=m.now(),retry=True))
    print(n,reply,flush=True)


if __name__=='__main__':
    with ThreadPoolExecutor(max_workers=3) as workers:
        list(workers.map(reread,(n for n in BATCHES if not (m.R/f'benchmark_merge{n}_readback.json').exists())))
