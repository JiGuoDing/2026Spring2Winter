# -*- coding: utf-8 -*-
"""模式 B（独占部署）单实例按需延迟启动管理器。

瘦身版约束：同一时间最多拉起 1 个真实独立 Python 子进程（零 GPU），
具备 asyncio 互斥锁、健康握手、超时清理与主进程退出回收，严防残留孤儿进程。
"""
import asyncio
import json
import os
import sys
import time
from typing import Any

from fastapi import HTTPException

from . import config
from .db import admin_conn
from .metering import record_usage


class ModeBManager:
    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._proc: asyncio.subprocess.Process | None = None
        self._tenant_id: str | None = None
        self._service_id: str = "svc-recalc"
        self._started_at: float | None = None
        self._last_result: dict[str, Any] | None = None

    def _is_alive(self) -> bool:
        return self._proc is not None and self._proc.returncode is None

    def status(self, tenant_id: str | None = None, *, include_result: bool = True) -> dict[str, Any]:
        alive = self._is_alive()
        same_tenant = alive and (tenant_id is None or self._tenant_id == tenant_id)
        occupied_by_other = alive and tenant_id is not None and self._tenant_id != tenant_id
        expose_detail = same_tenant and include_result
        return {
            "running": alive,
            "bound_tenant_id": self._tenant_id if (alive and not occupied_by_other) else None,
            "bound_to_current": same_tenant,
            "occupied_by_other": occupied_by_other,
            "worker_pid": self._proc.pid if (alive and self._proc and not occupied_by_other and include_result) else None,
            "main_pid": os.getpid(),
            "uptime_sec": round(time.time() - self._started_at, 1) if (alive and self._started_at and not occupied_by_other and include_result) else 0.0,
            "last_result": self._last_result if expose_detail else None,
        }

    def _update_db_state(self, tenant_id: str, runtime_state: str) -> None:
        try:
            with admin_conn() as conn, conn.cursor() as cur:
                cur.execute(
                    "UPDATE tenant_subscription SET runtime_state=%s, updated_at=NOW() WHERE tenant_id=%s AND service_id=%s",
                    (runtime_state, tenant_id, self._service_id),
                )
        except Exception as exc:
            print(f"[mode_b_manager] WARN: failed to update runtime_state for {tenant_id}: {exc}", file=sys.stderr)

    async def _terminate_proc(self, proc: asyncio.subprocess.Process) -> bool:
        if proc.returncode is not None:
            return True
        try:
            proc.terminate()
            await asyncio.wait_for(proc.wait(), timeout=2.5)
        except BaseException:
            if proc.returncode is None:
                proc.kill()
                try:
                    await asyncio.wait_for(proc.wait(), timeout=2.5)
                except BaseException:
                    pass
        return proc.returncode is not None

    def _assert_tenant_active(self, tenant_id: str) -> None:
        with admin_conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT status FROM platform_tenant WHERE tenant_id = %s", (tenant_id,))
            row = cur.fetchone()
            if not row or row["status"] != "Active":
                st = row["status"] if row else "Missing"
                raise HTTPException(status_code=403, detail=f"租户当前状态为 {st}，禁止启动模式 B 独占实例")

    async def _start_locked(self, tenant_id: str, *, simulate_fail: bool = False) -> dict[str, Any]:
        # 锁内二次核验租户状态，防止排队期间租户被冻结仍完成启动
        self._assert_tenant_active(tenant_id)
        if self._is_alive() and self._tenant_id != tenant_id:
            raise HTTPException(
                status_code=409,
                detail="测点复算实例正被其他单位使用，请稍后再试或由平台管理员停止当前实例",
            )
        if not simulate_fail and self._is_alive() and self._tenant_id == tenant_id:
            return self.status(tenant_id)
        if simulate_fail and self._is_alive() and self._tenant_id == tenant_id:
            await self._stop_locked()

        env = os.environ.copy()
        env["CUDA_VISIBLE_DEVICES"] = ""
        env["MODE_B_TENANT_ID"] = tenant_id
        env["MODE_B_SERVICE_ID"] = self._service_id

        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            str(config.MODE_B_WORKER_SCRIPT),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=env,
        )
        try:
            assert proc.stdout is not None
            raw = await asyncio.wait_for(proc.stdout.readline(), timeout=config.MODE_B_TIMEOUT_SEC)
            if not raw:
                raise RuntimeError("模式 B 子进程未返回就绪信号")
            ready = json.loads(raw.decode("utf-8"))
            if ready.get("event") != "ready" or ready.get("tenant_id") != tenant_id:
                raise RuntimeError(f"模式 B 握手异常: {ready}")
            if simulate_fail:
                failed_pid = proc.pid
                exited = await self._terminate_proc(proc)
                if not exited:
                    raise HTTPException(
                        status_code=500,
                        detail=f"模拟模式 B 故障时子进程 PID={failed_pid} 未能确认退出，请人工核查",
                    )
                raise HTTPException(
                    status_code=503,
                    detail=f"模拟模式 B 独占实例握手失败并已回收子进程 PID={failed_pid}（共享业务可用性请独立复核）",
                )
        except HTTPException:
            exited = await self._terminate_proc(proc)
            if not exited:
                raise HTTPException(status_code=500, detail=f"模式 B 子进程 PID={proc.pid} 未能确认退出")
            raise
        except BaseException as exc:
            exited = await self._terminate_proc(proc)
            if isinstance(exc, asyncio.CancelledError):
                raise
            suffix = "已回收" if exited else f"未能确认退出(PID={proc.pid})"
            raise HTTPException(status_code=500, detail=f"模式 B 独占实例启动失败（{suffix}）: {exc}") from exc

        self._proc = proc
        self._tenant_id = tenant_id
        self._started_at = time.time()
        self._last_result = None
        self._update_db_state(tenant_id, "Running")
        return self.status(tenant_id)

    async def start_and_verify(self, tenant_id: str, *, simulate_fail: bool = False) -> dict[str, Any]:
        async with self._lock:
            return await self._start_locked(tenant_id, simulate_fail=simulate_fail)

    async def run_recalc(self, tenant_id: str, points: int = 12000) -> dict[str, Any]:
        async with self._lock:
            lazy_started = not (self._is_alive() and self._tenant_id == tenant_id)
            if lazy_started:
                await self._start_locked(tenant_id)
            assert self._proc is not None and self._proc.stdin is not None and self._proc.stdout is not None
            try:
                payload = json.dumps({"op": "recalc", "tenant_id": tenant_id, "points": points}) + "\n"
                self._proc.stdin.write(payload.encode("utf-8"))
                await self._proc.stdin.drain()
                raw = await asyncio.wait_for(self._proc.stdout.readline(), timeout=config.MODE_B_TIMEOUT_SEC)
                if not raw:
                    raise RuntimeError("模式 B 子进程意外退出")
                res = json.loads(raw.decode("utf-8"))
                if not res.get("ok"):
                    raise RuntimeError(f"独占实例复算失败: {res}")
            except BaseException as exc:
                await self._stop_locked()
                if isinstance(exc, asyncio.CancelledError):
                    raise
                raise HTTPException(status_code=500, detail=f"独占实例复算异常，已销毁异常通道并回收子进程: {exc}") from exc
            self._last_result = res
            # 仅记录 API 调用次数；实例存活时长仅在停止回收时统一计量，避免与任务耗时重复累计
            record_usage(tenant_id, self._service_id, api_calls=1, mode_b_seconds=0.0)
            return {
                "service_id": self._service_id,
                "delivery_mode": "B",
                "mode_label": "模式 B（独占部署 · 按需延迟启动）",
                "main_pid": os.getpid(),
                "worker_pid": res["worker_pid"],
                "process_isolated": res["worker_pid"] != os.getpid(),
                "lazy_started": lazy_started,
                "result": res,
            }

    async def _stop_locked(self) -> dict[str, Any]:
        old_pid = self._proc.pid if self._proc else None
        old_tid = self._tenant_id
        uptime = (time.time() - self._started_at) if self._started_at else 0.0
        if self._proc and self._proc.returncode is None:
            exited = False
            try:
                if self._proc.stdin is not None:
                    self._proc.stdin.write((json.dumps({"op": "shutdown"}) + "\n").encode("utf-8"))
                    await self._proc.stdin.drain()
                await asyncio.wait_for(self._proc.wait(), timeout=2.5)
                exited = self._proc.returncode is not None
            except BaseException:
                exited = await self._terminate_proc(self._proc)
            if not exited:
                raise HTTPException(
                    status_code=500,
                    detail=f"模式 B 子进程 PID={old_pid} 未能确认退出，已保留实例引用待排查",
                )
        if old_tid:
            self._update_db_state(old_tid, "Stopped")
            if uptime > 0:
                record_usage(old_tid, self._service_id, api_calls=0, mode_b_seconds=round(uptime, 2))
        self._proc = None
        self._tenant_id = None
        self._started_at = None
        self._last_result = None
        return {"stopped": True, "old_pid": old_pid, "old_tenant_id": old_tid, "uptime_sec": round(uptime, 1)}

    async def stop_if_owner(self, tenant_id: str) -> dict[str, Any]:
        """锁内按租户条件回收（供冻结路径调用，杜绝锁外判断后误停其他租户实例）。"""
        async with self._lock:
            if not (self._is_alive() and self._tenant_id == tenant_id):
                return {"stopped": False, "skipped": True, "old_pid": None, "old_tenant_id": None}
            return await self._stop_locked()

    async def stop(
        self,
        *,
        tenant_id: str | None = None,
        force_platform: bool = False,
        expected_tenant_id: str | None = None,
        expected_pid: int | None = None,
    ) -> dict[str, Any]:
        async with self._lock:
            if (expected_tenant_id is None) != (expected_pid is None):
                raise HTTPException(
                    status_code=400,
                    detail="防误停校验须同时提供 expected_tenant_id 与 expected_pid",
                )
            alive = self._is_alive()
            if expected_tenant_id is not None or expected_pid is not None:
                cur_tid = self._tenant_id if alive else None
                cur_pid = (self._proc.pid if self._proc else None) if alive else None
                if (expected_tenant_id is not None and cur_tid != expected_tenant_id) or (
                    expected_pid is not None and cur_pid != expected_pid
                ):
                    raise HTTPException(
                        status_code=409,
                        detail="当前运行中的复算实例已发生变化或已停止，请刷新状态后重试",
                    )
            if not force_platform and tenant_id is not None and alive and self._tenant_id != tenant_id:
                raise HTTPException(
                    status_code=409,
                    detail="无权停止其他单位正在使用的复算实例",
                )
            return await self._stop_locked()


mode_b_manager = ModeBManager()
