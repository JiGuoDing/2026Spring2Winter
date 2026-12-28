# -*- coding: utf-8 -*-
"""模式 B（独占部署）独立子进程 Worker：通过 stdin/stdout JSON 行协议与主进程交互。

显式设置 CUDA_VISIBLE_DEVICES=""，仅使用少量 CPU 计算合成风电测点偏差。
"""
import json
import math
import os
import sys
import time

os.environ["CUDA_VISIBLE_DEVICES"] = ""


def handle_recalc(tenant_id: str, points: int) -> dict:
    t0 = time.perf_counter()
    count = max(100, min(int(points), 50000))
    anomalies = 0
    total_dev = 0.0
    for i in range(count):
        expected = 1500.0 + 300.0 * math.sin(i * 0.03)
        actual = expected + (240.0 if i % 97 == 0 else (i % 19 - 9) * 2.1)
        dev = abs(actual - expected)
        total_dev += dev
        if dev > 150.0:
            anomalies += 1
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "ok": True,
        "tenant_id": tenant_id,
        "worker_pid": os.getpid(),
        "points_processed": count,
        "anomaly_points": anomalies,
        "avg_deviation_kw": round(total_dev / count, 2),
        "elapsed_ms": elapsed_ms,
        "gpu_used": False,
    }


def main() -> None:
    bound_tenant = os.environ.get("MODE_B_TENANT_ID", "unknown")
    bound_service = os.environ.get("MODE_B_SERVICE_ID", "svc-recalc")
    ready_msg = {
        "event": "ready",
        "worker_pid": os.getpid(),
        "tenant_id": bound_tenant,
        "service_id": bound_service,
        "started_at": time.time(),
    }
    sys.stdout.write(json.dumps(ready_msg, ensure_ascii=False) + "\n")
    sys.stdout.flush()

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            cmd = json.loads(line)
        except json.JSONDecodeError:
            resp = {"ok": False, "error": "invalid_json"}
        else:
            op = cmd.get("op")
            if op == "ping":
                resp = {"ok": True, "worker_pid": os.getpid(), "tenant_id": bound_tenant}
            elif op == "recalc":
                if cmd.get("tenant_id") != bound_tenant:
                    resp = {"ok": False, "error": "tenant_mismatch_in_worker"}
                else:
                    resp = handle_recalc(bound_tenant, cmd.get("points", 12000))
            elif op == "shutdown":
                resp = {"ok": True, "worker_pid": os.getpid(), "bye": True}
                sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
                sys.stdout.flush()
                break
            else:
                resp = {"ok": False, "error": f"unknown_op:{op}"}
        sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
