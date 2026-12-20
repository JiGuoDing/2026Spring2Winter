"""Optional remote tool transport. No connection or model on import."""
from __future__ import annotations

import atexit
import http.client
import json
import socket
import subprocess
import time
from pathlib import Path

import exp3_engine as eng

REMOTE = "/data1/jgd/workplace/agent_tools_20261216"
SCALE = "/data1/jgd/workplace/agent_scale_20261216"


def service_records(lines):
    """Read even older concurrent servers that may join two objects on one line."""
    decoder = json.JSONDecoder()
    for raw in lines:
        line = raw.decode("utf-8", errors="replace").strip()
        while line.startswith('{"id":'):
            record, end = decoder.raw_decode(line)
            yield record
            line = line[end:].lstrip()


def read_service_log(folder, count=10000):
    if folder not in (REMOTE, SCALE) or not isinstance(count, int) or count < 1:
        raise ValueError("Invalid log source")
    for attempt in range(3):
        try:
            data = subprocess.check_output(
                ["ssh", "-T", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
                 "-o", "ConnectTimeout=10", "gpu04", f"tail -n {count} {folder}/service.log"],
                timeout=20)
            return list(service_records(data.splitlines()))
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            if attempt == 2:
                raise


class RemoteTools:
    matches_filter = staticmethod(eng.MetadataFilteredRetriever.matches_filter)

    def __init__(self, output: Path, *, scale=False, shared=None, isolated=None):
        self.scale = scale
        remote, port_remote = (SCALE, 18765) if scale else (REMOTE, 18764)
        if isolated is not None:
            import re
            remote, port_remote = isolated
            if not re.fullmatch(r'/data1/jgd/workplace/check_[a-z0-9_]+',remote) or not 1024 <= port_remote <= 65535:
                raise ValueError("Invalid isolated endpoint")
        self.trace = output / ("gpu04_scale_calls.jsonl" if scale else "gpu04_calls.jsonl")
        output.mkdir(exist_ok=True, parents=True)
        self.calls = []
        self.tunnel = None
        self.http = None
        self.owner = shared is None
        if shared is not None:
            if shared.scale != scale:
                raise ValueError("Cannot mix backends")
            self.tunnel, self.auth, self.status = shared.tunnel, shared.auth, shared.status
            self.http = http.client.HTTPConnection("127.0.0.1", shared.http.port, timeout=60)
            return
        for _ in range(3):
            with socket.socket() as temp:
                temp.bind(("127.0.0.1", 0))
                port = temp.getsockname()[1]
            self.tunnel = subprocess.Popen([
                "ssh", "-T", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
                "-o", "ExitOnForwardFailure=yes", "-o", "ConnectTimeout=12",
                "-o", "ServerAliveInterval=20", "-o", "ServerAliveCountMax=3",
                "-L", f"127.0.0.1:{port}:127.0.0.1:{port_remote}", "gpu04",
                f"cat {remote}/service.auth && cat >/dev/null"
            ], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            self.auth = self.tunnel.stdout.readline().decode("ascii").strip()
            if self.auth.startswith("Bearer ") and len(self.auth) == 71:
                break
            self.close()
        else:
            raise ConnectionError("Cannot establish authenticated gpu04 tunnel")
        self.http = http.client.HTTPConnection("127.0.0.1", port, timeout=45)
        atexit.register(self.close)
        self.status = self.request("health")
        if scale and self.status.get("backend") != "gpu04-scale":
            raise RuntimeError("Wrong backend")

    def close(self):
        if self.http is not None:
            self.http.close()
        if self.tunnel is not None and self.owner:
            self.tunnel.stdin.close()
            self.tunnel.stdout.close()
            try:
                self.tunnel.wait(timeout=10)
            except subprocess.TimeoutExpired:
                # This is the client-owned port forward only, never the server.
                self.tunnel.terminate()
                self.tunnel.wait(timeout=5)
            self.tunnel = None

    def request(self, name, **params):
        if self.tunnel is None or self.tunnel.poll() is not None:
            raise ConnectionError("gpu04 tunnel closed")
        start = time.perf_counter()
        self.http.request("POST", "/tools/" + name, json.dumps(params).encode(),
                          {"Authorization": self.auth, "Content-Type": "application/json"})
        response = self.http.getresponse()
        data = response.read()
        if response.status != 200:
            raise RuntimeError(f"gpu04 {name} HTTP {response.status}")
        obj = json.loads(data)
        elapsed = round((time.perf_counter() - start) * 1000, 4)
        entry = dict(tool=name, id=obj["id"], client_ms=elapsed, service_ms=obj["service_ms"])
        if name == "sql":
            # The executor timer excludes transport. Keep it out of the cached payload.
            entry["database_ms"] = obj["result"]["elapsed_ms"]
        if self.scale and name == "rag":
            entry.update(obj["result"]["candidates"])
            entry["rerank_ms"] = obj["result"]["timings_ms"]["rerank"]
        self.calls.append(entry)
        with self.trace.open("a", encoding="utf-8") as f:
            print(json.dumps(entry), file=f)
        result = obj["result"]
        if name == "rag":
            result["timings_ms"]["total"] = elapsed
        if name == "sql":
            result["elapsed_ms"] = elapsed
        return result

    def retrieve(self, *, docs_store, query_text, rag_filters, top_k=8):
        return self.request("rag", catalog=eng.sha256_json(docs_store),
                            query=query_text, filters=rag_filters,
                            permission=rag_filters["permission"], top_k=top_k)


class RemoteExecutor(eng.Exp3Executor):
    def _make_rag_key(self, *, st, perm, doc_vers):
        key = super()._make_rag_key(st=st, perm=perm, doc_vers=doc_vers)
        if not self.retriever.scale:
            return key
        # Static reference material is immutable during one run. Keep the
        # original permission and dynamic read scope, not just the top hits.
        return (*key, self.retriever.status["revision"])

    def _execute_sql(self, db, sql, permission):
        return self.retriever.request("sql", snapshot=db.relative_to(eng.EXP_DIR).as_posix(),
                                      sql=sql, permission=permission)

    def _build_public_table_schema(self, tgt_cat):
        return self.retriever.request("schema", tables=sorted(tgt_cat["tables"]))
