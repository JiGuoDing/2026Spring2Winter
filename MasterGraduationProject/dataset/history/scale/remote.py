"""Send a signed runtime. Actual dependent arguments never come from the generator."""
from hashlib import sha256
import json
import subprocess
from chain import remote
from functools import lru_cache
from expanded.remote import Pair as OrderedPair, HOSTS
from unified.remote import HISTORY, ROOT, WHEEL, WHEEL_SHA, _close, _receive, _send

@lru_cache(maxsize=2)
def _payload(host):
    files=dict(remote._payload(host))
    paths=["scale/worker.py"]
    family="wiki" if host=="gpu04" else "finance"
    paths+=["scale/"+family+".py"]
    paths+=[p.relative_to(HISTORY).as_posix() for p in sorted((HISTORY/"scale/sql").glob(family+"_*.sql"))]
    if host=="gpu04":
        paths+=["scale/roster.py"]
        paths+=["results/scale_sources/universe_"+key for key in ("manifest.json","pages.parquet","traffic.parquet","edits.parquet")]
    files.update({k:(HISTORY/k).read_bytes() for k in paths})
    return files

class Pair(OrderedPair):
    """Use with Pair() as pair, then pair.batch([(tool,params,at,tenant,scope), ...])."""

    def _connect(self, host):
        files = _payload(host)
        manifest = {name: sha256(data).hexdigest() for name, data in files.items()}
        worker = files["scale/worker.py"]
        command = (f"cd {ROOT} && exec nice -n 15 env CUDA_VISIBLE_DEVICES='' OMP_NUM_THREADS=1 "
                   "OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 /data1/jgd/software/miniconda3/bin/python "
                   f"-B -I -u -c 'import sys;exec(sys.stdin.buffer.read({len(worker)}))'")
        proc = subprocess.Popen(["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=12",
                                 "-o", "ServerAliveInterval=12", "-o", "ServerAliveCountMax=3", host, command],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self._stack.callback(_close, proc)
        proc.stdin.write(worker)
        _send(proc, dict(host=host, files=manifest, sizes={n: len(b) for n, b in files.items()},
                         wheel=WHEEL, wheel_sha256=WHEEL_SHA))
        for name in _receive(proc, host)["wanted"]:
            proc.stdin.write(files[name])
        proc.stdin.flush()
        receipt = _receive(proc, host)
        expected = sha256(json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        if (receipt["host"] != host or receipt["files"] != manifest or receipt["manifest_sha256"] != expected
                or receipt["directory"] != ROOT + "/scale_20261228/" + expected
                or receipt["wheel_sha256"] != WHEEL_SHA or receipt["threads"] != 1):
            raise RuntimeError(f"Invalid {host} receipt")
        entries = json.loads(files["business/catalog/catalog.json"])["entries"]
        expected_tools = {k: v["sql_sha256"] for k, v in entries.items()
                          if k.startswith("filings/") == (host == "gpu05")}
        if host=="gpu04":
            from chain.wiki import SQL_HASHES
            from scale.wiki import SQL_HASHES as EXTRA
        else:
            from chain.finance import SQL_HASHES
            from scale.finance import SQL_HASHES as EXTRA
        expected_tools.update(SQL_HASHES)
        expected_tools.update(EXTRA)
        if receipt["sql_hashes"] != expected_tools:
            raise RuntimeError(f"Unexpected {host} SQL set")
        self._procs[host] = proc
        self.manifest[host] = receipt
