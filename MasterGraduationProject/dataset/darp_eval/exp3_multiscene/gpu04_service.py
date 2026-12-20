"""Loopback-only read-only tools for the pinned experiment-three assets."""
import hmac
import json
import os
import secrets
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import exp3_engine as eng


def records(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


class Tools:
    expected_snapshots = 9
    sql_timeout = eng.executor.TIMEOUT_SECONDS

    def __init__(self):
        base = eng.EXP_DIR
        docs = records(base / "docs/docs_v0.jsonl")
        changes = {}
        for d in records(base / "docs/docs_events.jsonl"):
            changes.setdefault(d["event_id"], []).append(d)
        self.catalog = {eng.sha256_json(docs): docs}
        for delta in changes.values():
            active = eng.build_active_docs(docs, delta)
            self.catalog[eng.sha256_json(active)] = active
        self.snapshots = {"db/base_v0.sqlite": base / "db/base_v0.sqlite"}
        for path in (base / "db/events").glob("E[0-9][0-9].sqlite"):
            self.snapshots[path.relative_to(base).as_posix()] = path
        if len(self.snapshots) != self.expected_snapshots or not all(p.is_file() for p in self.snapshots.values()):
            raise RuntimeError("Missing SQL snapshots")
        # This deployment uses the same dense model as the local engine, no reranker.
        retriever = eng.MetadataFilteredRetriever(threads=2)
        if not retriever.use_onnx:
            raise RuntimeError("Missing dense retrieval model")
        self.engine = eng.Exp3Executor(
            contract=json.loads((base / "SCHEMA_CONTRACT.json").read_text(encoding="utf-8")),
            docs_v0=docs, docs_by_eid=changes, retriever=retriever,
        )

    def dispatch(self, name, params):
        if name == "health":
            return {"snapshots": len(self.snapshots), "catalogs": len(self.catalog), "dense": True}
        if name == "schema":
            return self.engine._build_public_table_schema({"tables": dict.fromkeys(params["tables"])})
        if params.get("permission") not in eng.PRIV_MAP:
            raise ValueError("Unknown permission")
        if name == "sql":
            return eng.executor.execute(str(self.snapshots[params["snapshot"]]), params["sql"],
                                        timeout_s=self.sql_timeout)
        if name == "rag" and 1 <= params["top_k"] <= 30:
            filters = dict(params["filters"], permission=params["permission"])
            return self.engine.retriever.retrieve(
                docs_store=self.catalog[params["catalog"]], query_text=params["query"],
                rag_filters=filters, top_k=params["top_k"],
            )
        raise ValueError("Unknown operation")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    # Flush headers and body together at the end of each response.
    wbufsize = 32768
    disable_nagle_algorithm = True

    def log_message(self, *args):
        pass

    def do_POST(self):
        if not hmac.compare_digest(self.headers.get("Authorization", ""), self.server.auth):
            self.send_error(403)
            return
        try:
            size = int(self.headers["Content-Length"])
            if not 0 < size <= 131072:
                raise ValueError
            params = json.loads(self.rfile.read(size))
            name = self.path.removeprefix("/tools/")
            start = time.perf_counter()
            result = self.server.tools.dispatch(name, params)
            elapsed = round((time.perf_counter() - start) * 1000, 4)
            request_id = secrets.token_hex(12)
            body = json.dumps(dict(id=request_id, service_ms=elapsed, result=result),
                              ensure_ascii=False, allow_nan=False).encode()
        except (KeyError, ValueError, TypeError, AttributeError):
            self.send_error(400, "Invalid tool request")
            return
        print(json.dumps(dict(id=request_id, tool=name, service_ms=elapsed, bytes=len(body))), flush=True)
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--scale", action="store_true")
    scale = parser.parse_args().scale
    if scale:
        from scaled_retrieval import ScaleTools
    os.umask(0o077)
    with ThreadingHTTPServer(("127.0.0.1", 18765 if scale else 18764), Handler) as server:
        server.tools = ScaleTools() if scale else Tools()
        server.auth = "Bearer " + secrets.token_hex(32)
        Path("service.auth").write_text(server.auth + "\n", encoding="ascii")
        Path("service.pid").write_text(str(os.getpid()), encoding="ascii")
        print("ready", os.getpid(), flush=True)
        server.serve_forever()
