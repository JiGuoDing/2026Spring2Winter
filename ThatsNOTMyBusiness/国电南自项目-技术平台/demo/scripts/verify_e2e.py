# -*- coding: utf-8 -*-
"""后端全链路 11 项接口回归验收脚本（注意：运行开始与结束时会重置基线业务数据，独立审计历史保留）。"""
import http.cookiejar
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:18090"
KEY_FILE = Path(os.environ.get("DEMO_KEY_FILE", "/data1/jgd/tenant-platform-demo/run/demo_access.key"))


def load_demo_key() -> str:
    env_k = os.environ.get("DEMO_PRESENTER_KEY", "").strip()
    if env_k:
        return env_k
    if KEY_FILE.exists():
        return KEY_FILE.read_text(encoding="utf-8").strip()
    return ""


class Client:
    def __init__(self, demo_key: str = ""):
        self.cj = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cj))
        self.csrf = ""
        self.demo_key = demo_key

    def req(self, method: str, path: str, body=None, headers=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        hdrs = {"Content-Type": "application/json"}
        if self.demo_key:
            hdrs["X-Demo-Key"] = self.demo_key
        if method not in ("GET", "HEAD") and self.csrf:
            hdrs["X-CSRF-Token"] = self.csrf
        if headers:
            hdrs.update(headers)
        r = urllib.request.Request(BASE + path, data=data, headers=hdrs, method=method)
        try:
            with self.opener.open(r, timeout=15) as resp:
                raw = resp.read().decode("utf-8")
                obj = json.loads(raw) if raw.startswith("{") or raw.startswith("[") else raw
                if isinstance(obj, dict) and obj.get("csrf_token"):
                    self.csrf = obj["csrf_token"]
                return resp.status, obj
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8")
            try:
                obj = json.loads(raw)
            except Exception:
                obj = {"detail": raw}
            return e.code, obj


def main():
    demo_key = load_demo_key()
    assert demo_key, f"Missing demo presenter key (env DEMO_PRESENTER_KEY or {KEY_FILE})"

    # [0] Health minimal, PG role restricted, anonymous control-plane blocked, URL dummy key probe rejected
    anon = Client(demo_key="")
    st_u, _ = anon.req("GET", "/api/demo/users")
    st_x, _ = anon.req("GET", "/api/xray")
    st_r, _ = anon.req("POST", "/api/demo/reset")
    assert st_u == 401 and st_x == 401 and st_r == 401, (st_u, st_x, st_r)
    anon.req("GET", "/admin/?k=invalid_url_probe_key")
    st_q, _ = anon.req("GET", "/api/demo/users")
    assert st_q == 401, st_q
    st_h, h = anon.req("GET", "/api/health")
    assert st_h == 200 and h["ok"] and h["gpu_disabled"] and "audit_events_count" not in h["pg"], h
    assert h["pg"]["biz_role_super"] is False and h["pg"]["biz_role_bypassrls"] is False, h
    print("PASS [0] Health minimal, PG role restricted, anon control-plane blocked (401)")

    c = Client(demo_key=demo_key)
    st, u = c.req("POST", "/api/auth/login-as", {"user_id": "u-super"})
    assert st == 200 and u["audience"] == "admin", u
    st, _ = c.req("POST", "/api/demo/reset")
    assert st == 200, "Initial clean reset failed"

    try:
        # [1] BDRS veto, Class-A + external_crd 400, quota/QPS block, footprint block, L3 svc-maint/svc-oa block, child < parent 400, invalid industry_code 422
        st, b = c.req("POST", "/admin/api/bdrs/preview", {"b_score": 1, "d_score": 2, "r_score": 2, "s_score": 1, "veto_flags": ["secret_data"], "trust_class": "A"})
        assert st == 200 and b["resulting_tier"] == "L3", b
        st, err_a_crd = c.req("POST", "/admin/api/bdrs/preview", {"b_score": 2, "d_score": 2, "r_score": 2, "s_score": 2, "veto_flags": ["external_crd"], "trust_class": "A"})
        assert st == 400, (st, err_a_crd)
        st, err_q = c.req("POST", "/admin/api/tenants", {
            "tenant_name": "超额CPU板块", "parent_id": "hd01000000", "industry_code": "OV",
            "cpu_limit": 12, "api_qps_limit": 20, "service_ids": ["svc-maint"],
        })
        assert st == 400 and "父子配额" in err_q["detail"], (st, err_q)
        st, err_qps = c.req("POST", "/admin/api/tenants", {
            "tenant_name": "超额QPS板块", "parent_id": "hd01000000", "industry_code": "QP",
            "cpu_limit": 6, "api_qps_limit": 50, "service_ids": ["svc-maint"],
        })
        assert st == 400 and "窗口请求" in err_qps["detail"], (st, err_qps)
        st, err_fp = c.req("POST", "/admin/api/tenants", {
            "tenant_name": "开销超额板块", "parent_id": "hd01000000", "industry_code": "FP",
            "cpu_limit": 2, "api_qps_limit": 20, "service_ids": ["svc-maint", "svc-recalc"],
        })
        assert st == 400 and "服务开销" in err_fp["detail"], (st, err_fp)
        st, err_l0 = c.req("POST", "/admin/api/tenants", {
            "tenant_name": "低档越界板块", "parent_id": "hd01000000", "industry_code": "LZ",
            "cpu_limit": 2, "api_qps_limit": 20, "b_score": 1, "d_score": 1, "r_score": 1, "s_score": 1, "service_ids": [],
        })
        assert st == 400 and "安全基线" in err_l0["detail"], (st, err_l0)
        st, err_m = c.req("POST", "/admin/api/tenants", {
            "tenant_name": "强隔离工单冲突", "parent_id": "hd01000000", "industry_code": "L3",
            "cpu_limit": 6, "veto_flags": ["secret_data"], "service_ids": ["svc-maint"],
        })
        assert st == 400 and "模式 B" in err_m["detail"], (st, err_m)
        st, err_oa = c.req("POST", "/admin/api/tenants", {
            "tenant_name": "强隔离跳转冲突", "parent_id": "hd01000000", "industry_code": "OA",
            "cpu_limit": 6, "veto_flags": ["secret_data"], "service_ids": ["svc-recalc", "svc-oa"],
        })
        assert st == 400 and "受控代理" in err_oa["detail"], (st, err_oa)
        st, err_ic = c.req("POST", "/admin/api/tenants", {
            "tenant_name": "非法编码", "parent_id": "hd01000000", "industry_code": "a_b",
            "cpu_limit": 2, "service_ids": [],
        })
        assert st == 422, (st, err_ic)
        print("PASS [1] BDRS rules, CPU/QPS/footprint/L0-baseline/L3-maint/L3-oa/industry_code checks")

        # [2] Two-stage onboarding (hd01 48 CPU / 100 QPS, remaining 10 CPU / 40 QPS -> create 6 CPU / 20 QPS) + freeze blocks retry
        st, jb_new = c.req("POST", "/admin/api/tenants", {
            "tenant_name": "江北-储能测试", "parent_id": "jb02000000", "industry_code": "ES",
            "cpu_limit": 6, "api_qps_limit": 10, "service_ids": ["svc-recalc"],
        })
        assert st == 200, (st, jb_new)
        jb_new_tid = jb_new["tenant_id"]

        st, created = c.req("POST", "/admin/api/tenants", {
            "tenant_name": "海岚-光伏示范", "parent_id": "hd01000000", "industry_code": "PV",
            "cpu_limit": 6, "api_qps_limit": 20, "service_ids": ["svc-maint", "svc-recalc"],
            "simulate_stage2_failure_service": "svc-recalc",
        })
        assert st == 200, (st, created)
        new_tid = created["tenant_id"]
        # Freezing during Provisioning must be blocked (400)
        st_fp, _ = c.req("POST", f"/admin/api/tenants/{new_tid}/status", {"status": "Frozen"})
        assert st_fp == 400, f"Expected 400 freezing Provisioning tenant, got {st_fp}"
        for _ in range(30):
            time.sleep(0.25)
            st, ov = c.req("GET", "/admin/api/overview")
            t = next(x for x in ov["tenants"] if x["tenant_id"] == new_tid)
            recalc = next((s for s in t["subscriptions"] if s["service_id"] == "svc-recalc"), None)
            if t["status"] == "Active" and recalc and recalc["status"] == "Failed":
                break
        assert t["status"] == "Active" and recalc["status"] == "Failed", (t["status"], recalc)
        # Freeze sets Ready->Suspended, keeps Failed, and blocks retry (400)
        st, _ = c.req("POST", f"/admin/api/tenants/{new_tid}/status", {"status": "Frozen"})
        assert st == 200
        st, ov_f = c.req("GET", "/admin/api/overview")
        tf = next(x for x in ov_f["tenants"] if x["tenant_id"] == new_tid)
        sub_map = {s["service_id"]: s["status"] for s in tf["subscriptions"]}
        assert sub_map["svc-portal"] == "Suspended" and sub_map["svc-recalc"] == "Failed", sub_map
        st_ret_f, _ = c.req("POST", f"/admin/api/tenants/{new_tid}/subscriptions/svc-recalc/retry")
        assert st_ret_f == 400, f"Expected 400 retrying Failed sub on Frozen tenant, got {st_ret_f}"
        # Unfreeze restores Suspended->Ready, keeps Failed, then retry succeeds
        st, _ = c.req("POST", f"/admin/api/tenants/{new_tid}/status", {"status": "Active"})
        assert st == 200
        st, ret = c.req("POST", f"/admin/api/tenants/{new_tid}/subscriptions/svc-recalc/retry")
        assert st == 200 and ret["status"] == "Ready", (st, ret)
        print(f"PASS [2] Two-stage onboarding ({new_tid}), freeze Suspended & retry block, unfreeze & retry->Ready")

        # [3] Same-browser audience separation, no cross-region inherit, child accessible sorting (Binjiang inaccessible)
        st, _ = c.req("POST", "/api/auth/login-as", {"user_id": "u-hd-admin"})
        assert st == 200
        st, ws_hd = c.req("GET", "/t/hd01000000/api/workspace")
        assert st == 200 and ws_hd["children"][0]["accessible"] is True
        bj = next(ch for ch in ws_hd["children"] if ch["tenant_id"] == "hd01bj0002")
        assert bj["accessible"] is False, bj
        st, _ = c.req("GET", "/admin/api/overview")
        assert st == 403
        st, _ = c.req("POST", "/api/auth/switch-tenant", {"target_tenant_id": jb_new_tid})
        assert st == 403
        st, sw = c.req("POST", "/api/auth/switch-tenant", {"target_tenant_id": "hd01ne0001"})
        assert st == 200 and sw["active_tenant"] == "hd01ne0001", (st, sw)
        st, orders_mgr = c.req("GET", "/t/hd01ne0001/api/mode-a/work-orders")
        assert st == 200 and len(orders_mgr["items"]) == 4 and orders_mgr["items"][0]["masked"] is False
        print("PASS [3] Audience separation, child accessible sorting, no cross-region inherit, 4 unmasked rows")

        # [4] Mode A masking + service RBAC (field_operator denied Mode B/C) + PG FORCE RLS metadata
        st, _ = c.req("POST", "/api/auth/login-as", {"user_id": "u-dh-ops"})
        assert st == 200
        st, ws_ops = c.req("GET", "/t/hd01ne0001/api/workspace")
        assert st == 200 and "svc-recalc" not in ws_ops["allowed_services"] and "svc-oa" not in ws_ops["allowed_services"], ws_ops["allowed_services"]
        st_op_mb, _ = c.req("POST", "/t/hd01ne0001/api/mode-b/recalc", {"points": 1000})
        st_op_mc, _ = c.req("POST", "/t/hd01ne0001/api/mode-c/oa-redirect")
        assert st_op_mb == 403 and st_op_mc == 403, (st_op_mb, st_op_mc)
        st, orders_ops = c.req("GET", "/t/hd01ne0001/api/mode-a/work-orders")
        assert st == 200 and len(orders_ops["items"]) == 2 and orders_ops["items"][0]["masked"] is True
        assert orders_ops["process_pid"] == orders_mgr["process_pid"]
        st, rls = c.req("GET", "/t/hd01ne0001/api/mode-a/rls-check")
        assert st == 200 and rls["passed"] and rls["relforcerowsecurity"] and rls["total_rows_admin"] == 4
        assert rls["visible_with_valid_context"] == 2 and rls["visible_without_context"] == 0, rls
        print(f"PASS [4] Mode A shared PID={orders_ops['process_pid']}, field_operator RBAC 403, org RLS (2/4)")

        # [5] Cross-tenant 403, spoofed header ignored (audited), CSRF mismatch 403, auditor readonly 403
        st, x403 = c.req("GET", "/t/jb02ne0001/api/mode-a/work-orders", headers={"X-Tenant-Id": "jb02ne0001"})
        assert st == 403, (st, x403)
        st_csrf, _ = c.req("POST", "/t/hd01ne0001/api/mode-a/work-orders", {
            "org_id": "org-hd-dhwf", "title": "伪造CSRF", "device_code": "X1",
        }, headers={"X-CSRF-Token": "wrong_csrf_token"})
        assert st_csrf == 403
        c_aud = Client(demo_key=demo_key)
        c_aud.req("POST", "/api/auth/login-as", {"user_id": "u-auditor"})
        st_aud_list, aud_rows = c_aud.req("GET", "/admin/api/audit?tenant_id=hd01ne0001")
        assert st_aud_list == 200 and any(ev["action"] == "SPOOFED_HEADER_IGNORED" for ev in aud_rows["items"]), "Missing SPOOFED_HEADER_IGNORED audit"
        st, ro403 = c_aud.req("POST", "/admin/api/tenants/hd01ne0001/status", {"status": "Frozen"})
        st_rst, _ = c_aud.req("POST", "/api/demo/reset")
        assert st == 403 and st_rst == 403
        print("PASS [5] Cross-tenant 403, spoofed header ignored & audited, CSRF 403, auditor readonly & reset 403")

        # [6] Rate limit 429 isolation
        rl_hit = 0
        for _ in range(22):
            st, _ = c.req("GET", "/t/hd01ne0001/api/mode-a/work-orders")
            if st == 429:
                rl_hit += 1
        assert rl_hit >= 1, "Expected 429 rate limit hit"
        c_exp = Client(demo_key=demo_key)
        c_exp.req("POST", "/api/auth/login-as", {"user_id": "u-expert"})
        c_exp.req("POST", "/api/auth/switch-tenant", {"target_tenant_id": "jb02ne0001"})
        st, jb = c_exp.req("GET", "/t/jb02ne0001/api/mode-a/work-orders")
        assert st == 200 and len(jb["items"]) == 1, (st, jb)
        print(f"PASS [6] Real 429 rate limit ({rl_hit} blocked) while jb02ne0001 returned 200")

        # [7] Freeze blocks immediately & blocks switch-tenant
        c_adm = Client(demo_key=demo_key)
        c_adm.req("POST", "/api/auth/login-as", {"user_id": "u-super"})
        st, _ = c_adm.req("POST", "/admin/api/tenants/jb02ne0001/status", {"status": "Frozen"})
        assert st == 200
        st, frz = c_exp.req("GET", "/t/jb02ne0001/api/mode-a/work-orders")
        assert st == 403
        st, sw_frz = c_exp.req("POST", "/api/auth/switch-tenant", {"target_tenant_id": "jb02ne0001"})
        assert st == 403
        st, _ = c_adm.req("POST", "/admin/api/tenants/jb02ne0001/status", {"status": "Active"})
        assert st == 200
        st, back = c_exp.req("GET", "/t/jb02ne0001/api/mode-a/work-orders")
        assert st == 200 and len(back["items"]) == 1
        print("PASS [7] Freeze blocks 403 & switch-tenant 403; unfreeze restores Ready & preserves data")

        # [8] Wait for sliding-window recovery, then Mode B isolation, masked occupied_by_other, 409, admin reclaim, fail-reap 503
        print("  waiting 10.5s for sliding-window rate-limit recovery on hd01ne0001...")
        time.sleep(10.5)
        c_exp.req("POST", "/api/auth/switch-tenant", {"target_tenant_id": "hd01ne0001"})
        st, mb = c_exp.req("POST", "/t/hd01ne0001/api/mode-b/recalc", {"points": 12000})
        assert st == 200 and mb["process_isolated"] and mb["lazy_started"] and mb["worker_pid"] != mb["main_pid"], (st, mb)

        c_hd = Client(demo_key=demo_key)
        c_hd.req("POST", "/api/auth/login-as", {"user_id": "u-hd-admin"})
        c_hd.req("POST", "/api/auth/switch-tenant", {"target_tenant_id": new_tid})
        st, ws_other = c_hd.req("GET", f"/t/{new_tid}/api/workspace")
        assert st == 200 and ws_other["mode_b"]["occupied_by_other"] is True and ws_other["mode_b"]["worker_pid"] is None and ws_other["mode_b"]["bound_tenant_id"] is None, ws_other["mode_b"]
        st, hijack_res = c_hd.req("POST", f"/t/{new_tid}/api/mode-b/recalc", {"points": 500})
        assert st == 409 and "hd01ne0001" not in hijack_res["detail"], (st, hijack_res)
        st, stop_hijack = c_hd.req("POST", f"/t/{new_tid}/api/mode-b/stop")
        assert st == 409 and "hd01ne0001" not in stop_hijack["detail"], (st, stop_hijack)

        st, rec_res = c_adm.req("POST", "/admin/api/mode-b/stop")
        assert st == 200 and rec_res["stopped"]
        st, mf = c_exp.req("POST", "/t/hd01ne0001/api/mode-b/start", {"simulate_fail": True})
        assert st == 503 and "已回收子进程" in mf["detail"], (st, mf)
        st, ma_ok = c_exp.req("GET", "/t/hd01ne0001/api/mode-a/work-orders")
        assert st == 200 and len(ma_ok["items"]) == 4
        st, mb2 = c_exp.req("POST", "/t/hd01ne0001/api/mode-b/recalc", {"points": 6000})
        assert st == 200 and mb2["worker_pid"] != mb2["main_pid"]
        st, stop_res = c_exp.req("POST", "/t/hd01ne0001/api/mode-b/stop")
        assert st == 200 and stop_res["stopped"]
        print(f"PASS [8] Mode B PID={mb['worker_pid']}->{mb2['worker_pid']}, masked occupancy, 409, admin reclaim, fail-reap 503 (Mode A 200)")

        # [9] Mode C redirect vs controlled proxy
        st, c_oa = c_exp.req("POST", "/t/hd01ne0001/api/mode-c/oa-redirect")
        assert st == 200 and c_oa["passes_platform_gateway"] is False
        st, c_fin = c_exp.req("GET", "/t/hd01ne0001/api/mode-c/finance-proxy")
        assert st == 200 and c_fin["passes_platform_gateway"] is True
        print("PASS [9] Mode C redirect vs controlled proxy verified")

        # [10] Audit SHA-256 chain (incl. MODE_B_START_FAILED & MODE_B_INSTANCE_STARTED) + tamper sim + SQLSTATE 42501 & TRUNCATE check
        st, v_ok = c_adm.req("POST", "/admin/api/audit/verify")
        assert st == 200 and v_ok["valid"] is True and v_ok["checked_events"] >= 5, v_ok
        st, aud_hd = c_adm.req("GET", "/admin/api/audit?tenant_id=hd01ne0001")
        actions = {e["action"] for e in aud_hd["items"]}
        assert "MODE_B_INSTANCE_STARTED" in actions and "MODE_B_START_FAILED" in actions, actions
        st, v_bad = c_adm.req("POST", "/admin/api/audit/verify?tamper_simulation=true")
        assert st == 200 and v_bad["valid"] is False and len(v_bad["failures"]) >= 1
        st, pp = c_adm.req("GET", "/admin/api/audit/permission-probe")
        assert st == 200 and pp["update"]["blocked"] and pp["update"]["sqlstate"] == "42501"
        assert pp["delete"]["blocked"] and pp["delete"]["sqlstate"] == "42501"
        assert pp["truncate"]["blocked"] is True
        print(f"PASS [10] Audit SHA-256 ({v_ok['checked_events']} events), Mode B audit trail, tamper detected, 42501 + TRUNCATE denied")
    finally:
        c_rst = Client(demo_key=demo_key)
        c_rst.req("POST", "/api/auth/login-as", {"user_id": "u-super"})
        st, _ = c_rst.req("POST", "/api/demo/reset")
        assert st == 200, f"Cleanup reset failed: {st}"

    print("ALL_11_E2E_CHECKS_PASSED")


if __name__ == "__main__":
    main()
