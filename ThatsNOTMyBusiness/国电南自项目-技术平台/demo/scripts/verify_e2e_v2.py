# -*- coding: utf-8 -*-
"""v2 企业级多租户控制台全链路增强版 E2E 回归验收脚本（覆盖 Codex 复审全部 P0/P1/负向分支）。"""
import concurrent.futures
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
    def __init__(self, demo_key: str = "", use_header_key: bool = True):
        self.cj = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cj))
        self.csrf = ""
        self.last_request_id = ""
        self.demo_key = demo_key
        self.use_header_key = use_header_key

    def req(self, method: str, path: str, body=None, headers=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        hdrs = {"Content-Type": "application/json"}
        if self.demo_key and self.use_header_key:
            hdrs["X-Demo-Key"] = self.demo_key
        if method not in ("GET", "HEAD") and self.csrf:
            hdrs["X-CSRF-Token"] = self.csrf
        if headers:
            hdrs.update(headers)
        r = urllib.request.Request(BASE + path, data=data, headers=hdrs, method=method)
        try:
            with self.opener.open(r, timeout=15) as resp:
                self.last_request_id = resp.headers.get("X-Request-Id") or ""
                raw = resp.read().decode("utf-8")
                obj = json.loads(raw) if raw.startswith("{") or raw.startswith("[") else raw
                if isinstance(obj, dict) and obj.get("csrf_token"):
                    self.csrf = obj["csrf_token"]
                return resp.status, obj
        except urllib.error.HTTPError as e:
            self.last_request_id = e.headers.get("X-Request-Id") or ""
            raw = e.read().decode("utf-8")
            try:
                obj = json.loads(raw)
            except Exception:
                obj = {"detail": raw}
            return e.code, obj


def wait_onboarding_settled(adm: Client, tid: str, timeout_s: float = 30.0) -> dict:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        st, pr = adm.req("GET", f"/admin/api/tenants/{tid}/progress")
        assert st == 200, pr
        pending_subs = [s for s in pr["subscriptions"] if s["status"] in ("Pending", "Provisioning")]
        if pr["tenant"]["status"] == "Active" and not pending_subs:
            return pr
        time.sleep(0.35)
    raise AssertionError(f"Onboarding did not settle within {timeout_s}s for {tid}")


def main():
    demo_key = load_demo_key()
    assert demo_key, f"Missing demo presenter key (env DEMO_PRESENTER_KEY or {KEY_FILE})"

    # [1] Health v2 minimal, anon blocked, PG role restricted
    anon = Client(demo_key="")
    st_h, h = anon.req("GET", "/api/health")
    assert st_h == 200 and h["ok"] and h.get("version") == "v2" and h["gpu_disabled"], h
    assert h["pg"]["biz_role_super"] is False and h["pg"]["biz_role_bypassrls"] is False, h
    assert anon.req("GET", "/api/demo/users")[0] == 401
    assert anon.req("GET", "/api/xray")[0] == 401
    assert anon.req("POST", "/api/demo/reset")[0] == 401
    print("PASS [1] Health v2 minimal, GPU disabled, anon blocked")

    # [2] Real /api/demo/unlock cookie flow + preset-only login
    browser_c = Client(demo_key="", use_header_key=False)
    assert browser_c.req("POST", "/api/demo/unlock", {"key": "wrong-key"})[0] == 403
    assert browser_c.req("POST", "/api/demo/unlock", {"key": demo_key})[0] == 200
    st, users = browser_c.req("GET", "/api/demo/users")
    assert st == 200 and len(users["users"]) == 6, users
    preset_names = {u["display_name"] for u in users["users"]}
    assert preset_names == {"管理员A", "审计员A", "管理员B", "管理员C", "用户A", "用户B"}, preset_names
    legacy_person_names = ("陈志远", "林若兰", "周明远", "李建国", "王海峰", "张晓燕", "赵敏", "孙涛", "吴强", "李明", "吴刚", "钱伟", "周勇", "陈涛", "杨磊")
    users_blob = json.dumps(users["users"], ensure_ascii=False)
    assert not any(nm in users_blob for nm in legacy_person_names), users_blob
    assert browser_c.req("POST", "/api/auth/login-as", {"user_id": "u-js-tech1"})[0] == 403
    print("PASS [2] Real /api/demo/unlock cookie flow, anonymized designations & preset-only login enforced")

    # [3] Login super admin & clean reset + auditor read-only check
    adm = Client(demo_key=demo_key)
    assert adm.req("POST", "/api/auth/login-as", {"user_id": "u-super"})[0] == 200
    assert adm.req("POST", "/api/demo/reset")[0] == 200
    aud = Client(demo_key=demo_key)
    assert aud.req("POST", "/api/auth/login-as", {"user_id": "u-auditor"})[0] == 200
    assert aud.req("POST", "/admin/api/tenants/js01ne0001/status", {"status": "Frozen"})[0] == 403
    print("PASS [3] Super admin reset & security auditor read-only (403) OK")

    try:
        # [4] Baseline real provinces, 13 services (7/3/1/2), 12 templates, 6 pools (incl. SD/SC L2 pools)
        st, ov = adm.req("GET", "/admin/api/overview")
        assert st == 200 and len(ov["catalog"]) == 13 and len(ov["templates"]) == 12 and len(ov["pools"]) == 6, (len(ov["catalog"]), len(ov["templates"]), len(ov["pools"]))
        plat_counts = {}
        for c in ov["catalog"]:
            plat_counts[c.get("provider_platform")] = plat_counts.get(c.get("provider_platform"), 0) + 1
        assert plat_counts == {"技术平台": 7, "数据平台": 3, "人工智能平台": 1, "既有及外部系统": 2}, plat_counts
        tids = {t["tenant_id"] for t in ov["tenants"]}
        assert {"js01000000", "js01ne0001", "js01th0001", "js01ip0001", "sd02000000", "sc03000000"}.issubset(tids)
        assert "hd01000000" not in tids and "jb02000000" not in tids
        print("PASS [4] Real province baseline (10 tenants, 13 services 7/3/1/2, 12 templates, 6 pools)")

        # [5] True JWT-bound CSRF mismatch (both Cookie AND Header forged to matching fake value!)
        adm_cookies = {ck.name: ck.value for ck in adm.cj}
        forged_cookie = "; ".join(
            f"{k}={'forged_matching_csrf' if k == 'rs_csrf_token' else v}" for k, v in adm_cookies.items()
        )
        st_csrf, _ = adm.req(
            "POST", "/admin/api/tenants/js01ne0001/status", {"status": "Frozen"},
            headers={"Cookie": forged_cookie, "X-CSRF-Token": "forged_matching_csrf"},
        )
        assert st_csrf == 403, st_csrf
        print("PASS [5] True JWT-bound CSRF mismatch rejected even when Cookie==Header (403)")

        # [6] Symmetric wrong-aud JWT decoding (swap REAL admin JWT into rs_portal_session and portal JWT into rs_admin_session!)
        assert adm.req("GET", "/t/js01ne0001/api/workspace")[0] == 403
        l1 = Client(demo_key=demo_key)
        assert l1.req("POST", "/api/auth/login-as", {"user_id": "u-js-admin"})[0] == 200
        assert l1.req("GET", "/admin/api/overview")[0] == 403
        adm_jwt = next(ck.value for ck in adm.cj if ck.name == "rs_admin_session")
        prt_jwt = next(ck.value for ck in l1.cj if ck.name == "rs_portal_session")
        st_swap1, _ = anon.req("GET", "/t/js01ne0001/api/workspace", headers={"Cookie": f"rs_portal_session={adm_jwt}"})
        st_swap2, _ = anon.req("GET", "/admin/api/overview", headers={"Cookie": f"rs_admin_session={prt_jwt}"})
        assert st_swap1 in (401, 403) and st_swap2 in (401, 403), (st_swap1, st_swap2)
        print("PASS [6] Symmetric wrong-audience isolation & swapped-JWT decode rejection (401/403)")

        # [7] Pool capacity guard (js01 L1 pool free = 8, parent free = 10 -> 9 CPU L1 blocked!) + dependency preview 5.8/6 CPU
        st_pv, pv = adm.req("POST", "/admin/api/tenants/preview", {
            "tenant_name": "江苏盐城测试风电", "parent_id": "js01000000", "industry_code": "NE",
            "cpu_limit": 6, "api_qps_limit": 20, "service_ids": ["svc-maint", "svc-recalc"],
        })
        assert st_pv == 200 and pv["reserved_cpu"] == 5.8, pv
        # Adding two cross-platform Mode C proxy services keeps reserved_cpu at 5.8
        st_pv_cp, pv_cp = adm.req("POST", "/admin/api/tenants/preview", {
            "tenant_name": "江苏盐城跨平台测试", "parent_id": "js01000000", "industry_code": "NE",
            "cpu_limit": 6, "api_qps_limit": 20, "service_ids": ["svc-maint", "svc-recalc", "svc-data-query", "svc-ai-assist"],
        })
        assert st_pv_cp == 200 and pv_cp["reserved_cpu"] == 5.8, pv_cp
        st_pool, err_pool = adm.req("POST", "/admin/api/tenants/preview", {
            "tenant_name": "超池风电", "parent_id": "js01000000", "industry_code": "NE",
            "cpu_limit": 9, "api_qps_limit": 20, "service_ids": ["svc-maint"],
        })
        assert st_pool == 400 and "资源池容量" in err_pool["detail"], (st_pool, err_pool)
        st_l1_sub, _ = l1.req("POST", "/t/js01000000/api/subscriptions/preview", {"action": "subscribe", "service_id": "svc-maint"})
        assert st_l1_sub == 400, st_l1_sub
        print("PASS [7] Pool capacity guard (9>8 CPU blocked), 5.8/6 dep expansion & L1 Mode-A block OK")

        # [8] P0-01: Newly created self-managed tenant under js01000000 MUST NOT auto-grant parent L1 admin (u-js-admin)
        # Also test pool-js-l2 overflow guard (free=4 -> 8 CPU L2 blocked!)
        st_l2_ov, err_l2_ov = adm.req("POST", "/admin/api/tenants", {
            "tenant_name": "超池L2", "parent_id": "js01000000", "industry_code": "ES",
            "cpu_limit": 8, "api_qps_limit": 20, "b_score": 3, "d_score": 3, "r_score": 3, "s_score": 2,
            "service_ids": ["svc-scenario"], "self_managed_enabled": True,
        })
        assert st_l2_ov == 400 and "资源池容量" in err_l2_ov["detail"], (st_l2_ov, err_l2_ov)

        st, cr_js_sm = adm.req("POST", "/admin/api/tenants", {
            "tenant_name": "江苏自管光伏站", "parent_id": "js01000000", "industry_code": "PV",
            "cpu_limit": 4, "api_qps_limit": 20, "service_ids": ["svc-asset"], "self_managed_enabled": True,
        })
        assert st == 200, cr_js_sm
        js_sm_tid = cr_js_sm["tenant_id"]
        wait_onboarding_settled(adm, js_sm_tid)
        # Parent L1 Zhou Mingyuan MUST get 403 trying to switch into new self-managed tenant!
        assert l1.req("POST", "/api/auth/switch-tenant", {"target_tenant_id": js_sm_tid})[0] == 403

        # P0-02 + P0-03: Create L2 self-managed tenant under sc03000000 (uses pool-sc-l2, NOT L1 shared pool!)
        st_sm_pv, sm_pv = adm.req("POST", "/admin/api/tenants/preview", {
            "tenant_name": "四川自管储能站", "parent_id": "sc03000000", "industry_code": "ES",
            "cpu_limit": 8, "api_qps_limit": 20, "b_score": 3, "d_score": 3, "r_score": 3, "s_score": 2,
            "service_ids": ["svc-scenario"], "self_managed_enabled": True,
        })
        assert st_sm_pv == 200 and sm_pv["reserved_cpu"] == 6.2 and sm_pv["score"]["resulting_tier"] == "L2", sm_pv

        st, cr_sm = adm.req("POST", "/admin/api/tenants", {
            "tenant_name": "四川自管储能站", "parent_id": "sc03000000", "industry_code": "ES",
            "cpu_limit": 8, "api_qps_limit": 20, "b_score": 3, "d_score": 3, "r_score": 3, "s_score": 2,
            "service_ids": ["svc-scenario"], "self_managed_enabled": True,
            "simulate_stage2_failure_service": "svc-scenario",
        })
        assert st == 200 and cr_sm["score"]["resulting_tier"] == "L2", cr_sm
        sm_tid = cr_sm["tenant_id"]
        pr_sm = wait_onboarding_settled(adm, sm_tid)
        ov_sm = adm.req("GET", "/admin/api/overview")[1]
        sm_row = next(t for t in ov_sm["tenants"] if t["tenant_id"] == sm_tid)
        assert sm_row["pool_id"] == "pool-sc-l2", sm_row
        sc_sub = next(s for s in pr_sm["subscriptions"] if s["service_id"] == "svc-scenario")
        assert sc_sub["status"] == "Failed", sc_sub
        st_rt, rt_sm = adm.req("POST", f"/admin/api/tenants/{sm_tid}/subscriptions/svc-scenario/retry")
        assert st_rt == 200 and rt_sm["status"] == "PendingOps" and rt_sm.get("ops_ticket_no"), rt_sm
        st_c1, c1 = adm.req("POST", f"/admin/api/ops-tickets/{rt_sm['request_id']}/complete")
        assert st_c1 == 200 and c1["status"] == "Completed", c1
        st_c2, c2 = adm.req("POST", f"/admin/api/ops-tickets/{rt_sm['request_id']}/complete")
        assert st_c2 == 200 and c2.get("idempotent") is True, c2
        # Verify final subscription state is actually Ready
        pr_sm_done = adm.req("GET", f"/admin/api/tenants/{sm_tid}/progress")[1]
        assert next(s for s in pr_sm_done["subscriptions"] if s["service_id"] == "svc-scenario")["status"] == "Ready"
        # P1-R3: Full subscribe -> PendingOps -> unsubscribe cancels stale ticket -> re-subscribe
        jj_tmp = Client(demo_key=demo_key)
        assert jj_tmp.req("POST", "/api/auth/login-as", {"user_id": "u-jj-admin"})[0] == 200
        st_sb, sb_req = jj_tmp.req("POST", "/t/js01ip0001/api/subscriptions/svc-scenario/subscribe")
        assert st_sb == 200 and sb_req["status"] == "PendingApproval", sb_req
        st_ap, ap_res = adm.req("POST", f"/admin/api/approvals/{sb_req['request_id']}/decision", {"approved": True})
        assert st_ap == 200 and ap_res["status"] == "PendingOps", ap_res
        st_un, un_req = jj_tmp.req("POST", "/t/js01ip0001/api/subscriptions/svc-scenario/unsubscribe")
        assert st_un == 200, un_req
        assert adm.req("POST", f"/admin/api/approvals/{un_req['request_id']}/decision", {"approved": True})[0] == 200
        st_stale, _ = adm.req("POST", f"/admin/api/ops-tickets/{sb_req['request_id']}/complete")
        assert st_stale in (400, 409), st_stale
        # Re-subscribe after unsubscribe -> new ticket completes cleanly & old ticket still rejected
        st_sb2, sb_req2 = jj_tmp.req("POST", "/t/js01ip0001/api/subscriptions/svc-scenario/subscribe")
        assert st_sb2 == 200 and sb_req2["status"] == "PendingApproval", sb_req2
        st_ap2, ap_res2 = adm.req("POST", f"/admin/api/approvals/{sb_req2['request_id']}/decision", {"approved": True})
        assert st_ap2 == 200 and ap_res2["status"] == "PendingOps", ap_res2
        assert adm.req("POST", f"/admin/api/ops-tickets/{sb_req['request_id']}/complete")[0] in (400, 409)
        assert adm.req("POST", f"/admin/api/ops-tickets/{sb_req2['request_id']}/complete")[0] == 200
        # P1-R2: Create veto L3 tenant under sd02000000 (pool-sd-l2) & verify downgrade < L3 blocked
        st_v3, cr_v3 = adm.req("POST", "/admin/api/tenants", {
            "tenant_name": "山东涉密特批站", "parent_id": "sd02000000", "industry_code": "ES",
            "cpu_limit": 6, "api_qps_limit": 20, "b_score": 2, "d_score": 2, "r_score": 2, "s_score": 2,
            "veto_flags": ["secret_data"], "service_ids": [], "self_managed_enabled": True,
        })
        assert st_v3 == 200 and cr_v3["score"]["resulting_tier"] == "L3", cr_v3
        wait_onboarding_settled(adm, cr_v3["tenant_id"])
        st_dn, _ = adm.req("POST", f"/admin/api/tenants/{cr_v3['tenant_id']}/quota", {
            "target_cpu_limit": 6, "target_window_limit": 20, "target_tier": "L2",
        })
        assert st_dn == 400, f"Veto L3 downgrade must be blocked (400), got {st_dn}"
        print(f"PASS [8] P0-01/02/03, P1-R2 veto L3 lock & P1-R3 stale ops ticket cancelled ({st_stale}) OK")

        # [9] Freeze/unfreeze blocks EXISTING portal JWT immediately (403) + restores cleanly
        l1_fr = Client(demo_key=demo_key)
        assert l1_fr.req("POST", "/api/auth/login-as", {"user_id": "u-js-admin"})[0] == 200
        assert l1_fr.req("POST", "/api/auth/switch-tenant", {"target_tenant_id": "js01ne0001"})[0] == 200
        assert adm.req("POST", "/admin/api/tenants/js01ne0001/status", {"status": "Frozen"})[0] == 200
        assert l1_fr.req("GET", "/t/js01ne0001/api/mode-a/work-orders")[0] == 403
        assert adm.req("POST", "/admin/api/tenants/js01ne0001/status", {"status": "Active"})[0] == 200
        assert l1_fr.req("GET", "/t/js01ne0001/api/mode-a/work-orders")[0] == 200
        print("PASS [9] Freeze/unfreeze blocks EXISTING portal JWT immediately & restores cleanly")

        # [10] Live no-relogin RLS scope change (2 -> 4 -> 2) + actual masked phone/quote values + WO/asset CRUD + optimistic lock
        ops = Client(demo_key=demo_key)
        assert ops.req("POST", "/api/auth/login-as", {"user_id": "u-rd-ops"})[0] == 200
        st, wo1 = ops.req("GET", "/t/js01ne0001/api/mode-a/work-orders")
        assert st == 200 and len(wo1["items"]) == 2, len(wo1["items"])
        assert all("****" in str(i["contact_phone"]) and i["quote_amount"] == "******" for i in wo1["items"]), wo1["items"][0]

        st, mem_info = l1_fr.req("GET", "/t/js01ne0001/api/members")
        all_orgs = [o["org_id"] for o in mem_info["orgs"]]
        ops_mem = next(m for m in mem_info["members"] if m["user_id"] == "u-rd-ops")
        assert l1_fr.req("PATCH", "/t/js01ne0001/api/members/u-rd-ops", {"role_code": "field_operator", "org_ids": all_orgs, "service_ids": ops_mem["service_ids"]})[0] == 200
        assert len(ops.req("GET", "/t/js01ne0001/api/mode-a/work-orders")[1]["items"]) == 4
        assert l1_fr.req("PATCH", "/t/js01ne0001/api/members/u-rd-ops", {"role_code": "field_operator", "org_ids": ops_mem["org_ids"], "service_ids": ops_mem["service_ids"]})[0] == 200
        assert len(ops.req("GET", "/t/js01ne0001/api/mode-a/work-orders")[1]["items"]) == 2

        # Create asset + work order + status transition
        st_ast, ast = ops.req("POST", "/t/js01ne0001/api/mode-a/assets", {
            "org_id": ops_mem["org_ids"][0], "device_code": "WTG-TEST", "device_name": "测试风机",
        })
        assert st_ast == 200, ast
        st_wo, new_wo = ops.req("POST", "/t/js01ne0001/api/mode-a/work-orders", {
            "org_id": ops_mem["org_ids"][0], "asset_id": ast["item"]["asset_id"], "title": "联动测试工单",
        })
        assert st_wo == 200, new_wo
        st_st, up_wo = ops.req("PATCH", f"/t/js01ne0001/api/mode-a/work-orders/{new_wo['item']['order_id']}/status", {"status": "执行中"})
        assert st_st == 200 and up_wo["to_status"] == "执行中", up_wo
        # Non-existent PATCH member blocked (404 for real IAM user without membership), privilege escalation & foreign org blocked (403)
        assert l1_fr.req("PATCH", "/t/js01ne0001/api/members/u-jj-ops1", {"role_code": "field_operator", "org_ids": all_orgs, "service_ids": []})[0] == 404
        assert l1_fr.req("PATCH", "/t/js01ne0001/api/members/u-rd-ops", {"role_code": "platform_super_admin", "org_ids": all_orgs, "service_ids": []})[0] == 403
        assert l1_fr.req("PATCH", "/t/js01ne0001/api/members/u-rd-ops", {"role_code": "field_operator", "org_ids": ["org-sd02ne0001-01"], "service_ids": []})[0] == 403
        print("PASS [10] Live RLS 2->4->2, real masking strings, asset/WO CRUD & member guards OK")

        # [11] Disabled member immediately gets 403 & PATCH cannot re-enable
        assert l1_fr.req("POST", "/t/js01ne0001/api/members/u-rd-ops/disable")[0] == 200
        assert ops.req("GET", "/t/js01ne0001/api/mode-a/work-orders")[0] == 403
        assert l1_fr.req("PATCH", "/t/js01ne0001/api/members/u-rd-ops", {"role_code": "field_operator", "org_ids": ops_mem["org_ids"], "service_ids": ops_mem["service_ids"]})[0] == 400
        print("PASS [11] Disabled member immediately blocked (403) & PATCH cannot re-enable")

        # [12] Clean reset preserves reserved_tenant_ids & restores baseline + 4-gate quota checks (pool, db, network, tier)
        assert adm.req("POST", "/api/demo/reset")[0] == 200
        # Next ES tenant under sc03000000 MUST NOT reuse sm_tid!
        st_pv2, pv2 = adm.req("POST", "/admin/api/tenants/preview", {
            "tenant_name": "不复用编码检验", "parent_id": "sc03000000", "industry_code": "ES",
            "cpu_limit": 8, "api_qps_limit": 20, "b_score": 3, "d_score": 3, "r_score": 3, "s_score": 2,
            "service_ids": ["svc-scenario"], "self_managed_enabled": True,
        })
        assert st_pv2 == 200 and pv2["predicted_tenant_id"] != sm_tid, (pv2["predicted_tenant_id"], sm_tid)

        # Re-login l1_ne on clean baseline
        l1_ne = Client(demo_key=demo_key)
        assert l1_ne.req("POST", "/api/auth/login-as", {"user_id": "u-js-admin"})[0] == 200
        assert l1_ne.req("POST", "/api/auth/switch-tenant", {"target_tenant_id": "js01ne0001"})[0] == 200
        # Pool insufficient (16->25 => parent 47<=48, pool 35>34)
        st, qpv = l1_ne.req("POST", "/t/js01ne0001/api/quota/preview", {"target_cpu_limit": 25, "target_window_limit": 20, "target_tier": "L1"})
        assert st == 200 and qpv["decision_class"] == "HEAVY" and "POOL_CAPACITY_INSUFFICIENT" in qpv["reason_codes"], qpv
        # Network + DB gates
        st, qnet = l1_ne.req("POST", "/t/js01ne0001/api/quota/preview", {"target_cpu_limit": 16, "target_window_limit": 20, "network_change_required": True, "dedicated_db_requested": True})
        assert st == 200 and {"NETWORK_CHANGE_REQUIRED", "DEDICATED_INFRA_REQUIRED"}.issubset(set(qnet["reason_codes"])), qnet
        # Submit heavy quota change via admin & complete ops callback -> expands pool safely
        st, qchg = adm.req("POST", "/admin/api/tenants/js01ne0001/quota", {"target_cpu_limit": 25, "target_window_limit": 20, "target_tier": "L1"})
        assert st == 200 and qchg["status"] == "PendingOps", qchg
        assert adm.req("POST", f"/admin/api/ops-tickets/{qchg['request_id']}/complete")[0] == 200
        ov_after = adm.req("GET", "/admin/api/overview")[1]
        p_js = next(p for p in ov_after["pools"] if p["pool_id"] == "pool-js-l1")
        assert p_js["allocated_cpu"] <= p_js["safe_cpu_limit"], p_js
        print("PASS [12] reserved_tenant_ids non-reuse & 4-gate quota + ops pool expansion OK")

        # [13] Tier-change reset restoration check (reset baseline restored cleanly)
        assert adm.req("POST", "/api/demo/reset")[0] == 200
        ov_rst = adm.req("GET", "/admin/api/overview")[1]
        p_js_rst = next(p for p in ov_rst["pools"] if p["pool_id"] == "pool-js-l1")
        assert p_js_rst["safe_cpu_limit"] == 34.0, p_js_rst
        print("PASS [13] Reset restores baseline pool & tenant metadata cleanly")

        # [14] Mandatory lock & reverse-dependency unsubscribe block
        assert l1_ne.req("POST", "/api/auth/login-as", {"user_id": "u-js-admin"})[0] == 200
        assert l1_ne.req("POST", "/api/auth/switch-tenant", {"target_tenant_id": "js01ne0001"})[0] == 200
        assert l1_ne.req("POST", "/t/js01ne0001/api/subscriptions/preview", {"action": "unsubscribe", "service_id": "svc-portal"})[0] == 400
        st_rev, err_rev = l1_ne.req("POST", "/t/js01ne0001/api/subscriptions/preview", {"action": "unsubscribe", "service_id": "svc-asset"})
        assert st_rev == 400 and "依赖" in err_rev["detail"], (st_rev, err_rev)
        print("PASS [14] Mandatory lock & reverse-dependency unsubscribe block OK")

        # [15] Mode B concurrent 409 lock, P1-R5 non-recalc member cannot see last_result, 503 fault isolation
        jj = Client(demo_key=demo_key)
        assert jj.req("POST", "/api/auth/login-as", {"user_id": "u-jj-admin"})[0] == 200
        st_ops_re = Client(demo_key=demo_key)
        assert st_ops_re.req("POST", "/api/auth/login-as", {"user_id": "u-rd-ops"})[0] == 200
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
            f1 = ex.submit(l1_ne.req, "POST", "/t/js01ne0001/api/mode-b/recalc", {"points": 4000})
            f2 = ex.submit(jj.req, "POST", "/t/js01ip0001/api/mode-b/recalc", {"points": 4000})
            res_pair = sorted([f1.result()[0], f2.result()[0]])
        assert res_pair == [200, 409], f"Expected [200, 409] concurrent Mode B slot race, got {res_pair}"
        # P1-R5: u-rd-ops lacks svc-recalc -> MUST NOT receive Mode B last_result or worker_pid
        ws_ops = st_ops_re.req("GET", "/t/js01ne0001/api/workspace")[1]
        assert ws_ops["mode_b"]["last_result"] is None and ws_ops["mode_b"]["worker_pid"] is None, ws_ops["mode_b"]
        xr_ops = st_ops_re.req("GET", "/api/xray")[1]
        assert xr_ops["mode_b"]["last_result"] is None and xr_ops["mode_b"]["worker_pid"] is None, xr_ops["mode_b"]
        # Release owner slot
        l1_ne.req("POST", "/t/js01ne0001/api/mode-b/stop")
        jj.req("POST", "/t/js01ip0001/api/mode-b/stop")
        assert l1_ne.req("POST", "/t/js01ne0001/api/mode-b/start", {"simulate_fail": True})[0] == 503
        assert l1_ne.req("GET", "/t/js01ne0001/api/mode-a/work-orders")[0] == 200
        print("PASS [15] Mode B concurrent [200, 409], P1-R5 last_result gating & 503 isolation OK")

        # [16] Mode C OA redirect & Finance proxy (sensitive + masked checked)
        assert l1_ne.req("POST", "/t/js01ne0001/api/mode-c/oa-redirect")[1]["passes_platform_gateway"] is False
        fin_ok = l1_ne.req("GET", "/t/js01ne0001/api/mode-c/finance-proxy")[1]
        assert fin_ok["passes_platform_gateway"] is True and fin_ok["masked"] is False
        print("PASS [16] Mode C OA redirect vs Finance controlled proxy OK")

        # [17] Dual-tenant 429 isolation asserting ZERO 500s (strictly subset of {200, 429})
        l1_th = Client(demo_key=demo_key)
        assert l1_th.req("POST", "/api/auth/login-as", {"user_id": "u-js-admin"})[0] == 200
        assert l1_th.req("POST", "/api/auth/switch-tenant", {"target_tenant_id": "js01th0001"})[0] == 200
        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
            codes = [f.result()[0] for f in [ex.submit(l1_ne.req, "GET", "/t/js01ne0001/api/mode-a/work-orders") for _ in range(28)]]
        assert set(codes).issubset({200, 429}) and 429 in codes, f"Unexpected codes in burst: {codes}"
        assert l1_th.req("GET", "/t/js01th0001/api/mode-a/work-orders")[0] == 200
        print(f"PASS [17] Dual-tenant 429 isolation (strictly 200/429, {codes.count(429)}×429, th=200)")

        # [18] Audit SHA-256 chain, tamper sim, 42501/TRUNCATE, explicit v1 hd01/jb02 chain check
        st, v_ok = adm.req("POST", "/admin/api/audit/verify?tamper_simulation=false")
        assert st == 200 and v_ok["valid"] is True and v_ok["checked_events"] > 100, v_ok
        st, v_bad = adm.req("POST", "/admin/api/audit/verify?tamper_simulation=true")
        assert st == 200 and v_bad["valid"] is False and len(v_bad["failures"]) > 0
        st, pp = adm.req("GET", "/admin/api/audit/permission-probe")
        assert pp["update"]["sqlstate"] == "42501" and pp["delete"]["sqlstate"] == "42501" and pp["truncate"]["blocked"]
        st_hd, hd_ev = adm.req("GET", "/admin/api/audit?tenant_id=hd01ne0001&scope=historical&limit=10")
        assert st_hd == 200 and len(hd_ev["items"]) > 0, "Expected preserved v1 hd01ne0001 audit chain!"
        print(f"PASS [18] Audit SHA-256 ({v_ok['checked_events']} events), 42501/TRUNCATE & v1 hd01ne0001 preserved ({len(hd_ev['items'])} rows)")

        # [19] Showback metering & all 12 SPA deep links
        st, met = adm.req("GET", "/admin/api/metering")
        assert st == 200 and len(met["items"]) == 7 and met["grand_total_demo"] > 0
        routes = [
            "/admin", "/admin/tenants", "/admin/catalog", "/admin/subscriptions",
            "/admin/quotas", "/admin/metering", "/admin/governance",
            "/t/js01ne0001", "/t/js01ne0001/work-orders", "/t/js01ne0001/subscriptions",
            "/t/js01ne0001/members", "/t/js01ne0001/quotas",
        ]
        for rt in routes:
            sr, html = anon.req("GET", rt)
            assert sr == 200 and '<div id="app"></div>' in str(html), (rt, sr)
        print("PASS [19] Metering Showback & all 12 SPA deep links OK")

        # [20] Expert multi-tenant my_tenants list & cross-province switch
        exp = Client(demo_key=demo_key)
        assert exp.req("POST", "/api/auth/login-as", {"user_id": "u-expert"})[0] == 200
        st, ws_e = exp.req("GET", "/t/js01ne0001/api/workspace")
        assert st == 200 and len(ws_e["my_tenants"]) >= 2, ws_e.get("my_tenants")
        target_other = next(t["tenant_id"] for t in ws_e["my_tenants"] if t["tenant_id"] != "js01ne0001")
        assert exp.req("POST", "/api/auth/switch-tenant", {"target_tenant_id": target_other})[0] == 200
        print(f"PASS [20] Expert multi-tenant switcher (js01ne0001 -> {target_other}) OK")

        # Reset back to clean baseline before dedicated three-platform groups [21]-[23]
        assert adm.req("POST", "/api/demo/reset")[0] == 200

        # [21] Three-platform catalog distribution & zero CPU/work-order baseline drift
        st, ov21 = adm.req("GET", "/admin/api/overview")
        assert st == 200 and len(ov21["catalog"]) == 13
        by_id = {c["service_id"]: c for c in ov21["catalog"]}
        assert by_id["svc-recalc"]["provider_platform"] == "数据平台"
        assert by_id["svc-scenario"]["provider_platform"] == "数据平台"
        assert by_id["svc-data-query"]["provider_platform"] == "数据平台" and by_id["svc-data-query"]["cpu_footprint"] == 0.0
        assert by_id["svc-ai-assist"]["provider_platform"] == "人工智能平台" and by_id["svc-ai-assist"]["cpu_footprint"] == 0.0
        total_subs = sum(len([s for s in t["subscriptions"] if s["status"] != "Unsubscribed"]) for t in ov21["tenants"])
        assert total_subs == 50, total_subs
        js_ne = next(t for t in ov21["tenants"] if t["tenant_id"] == "js01ne0001")
        assert len([s for s in js_ne["subscriptions"] if s["status"] != "Unsubscribed"]) == 10
        assert js_ne["reserved_cpu"] == 5.8 and js_ne["cpu_limit"] == 16, js_ne
        js_l1_pool = next(p for p in ov21["pools"] if p["pool_id"] == "pool-js-l1")
        js_l2_pool = next(p for p in ov21["pools"] if p["pool_id"] == "pool-js-l2")
        assert js_l1_pool["allocated_cpu"] == 26.0 and js_l2_pool["allocated_cpu"] == 12.0, (js_l1_pool, js_l2_pool)
        print("PASS [21] Three-platform catalog (7/3/1/2), 50 subs, js01ne0001=10 subs & 5.8 CPU zero drift OK")

        # [22] Cross-platform authz lifecycle (admin/expert 200, ops 403, revoke instant 403, unsubscribe clears grant)
        l1_cp = Client(demo_key=demo_key)
        assert l1_cp.req("POST", "/api/auth/login-as", {"user_id": "u-js-admin"})[0] == 200
        assert l1_cp.req("POST", "/api/auth/switch-tenant", {"target_tenant_id": "js01ne0001"})[0] == 200
        exp_cp = Client(demo_key=demo_key)
        assert exp_cp.req("POST", "/api/auth/login-as", {"user_id": "u-expert"})[0] == 200
        ops_cp = Client(demo_key=demo_key)
        assert ops_cp.req("POST", "/api/auth/login-as", {"user_id": "u-rd-ops"})[0] == 200

        st_d1, dq = l1_cp.req("GET", "/t/js01ne0001/api/mode-c/data-platform")
        st_a1, ai = l1_cp.req("GET", "/t/js01ne0001/api/mode-c/ai-platform")
        assert st_d1 == 200 and dq["boundary"]["downstream_called"] is False and dq["context_preview"]["org_scope_label"] == "本租户全部授权场站", dq
        assert dq["verified_checks"][0]["item"] == "网关令牌验签与受众校验" and "GET" in dq["verified_checks"][0]["detail"], dq["verified_checks"][0]
        assert st_a1 == 200 and ai["audit_and_metering"]["token_usage_simulated"] is False and ai["context_preview"]["preview_only"] is True, ai
        assert ai["audit_and_metering"]["api_usage_recorded"] is True, ai["audit_and_metering"]
        assert exp_cp.req("GET", "/t/js01ne0001/api/mode-c/data-platform")[0] == 200
        assert exp_cp.req("GET", "/t/js01ne0001/api/mode-c/ai-platform")[0] == 200
        # Wang Haifeng: 403 on both, can_launch=False in /catalog, 2 work-orders unchanged
        assert ops_cp.req("GET", "/t/js01ne0001/api/mode-c/data-platform")[0] == 403
        assert ops_cp.req("GET", "/t/js01ne0001/api/mode-c/ai-platform")[0] == 403
        st_oc, oc = ops_cp.req("GET", "/t/js01ne0001/api/catalog")
        oc_map = {i["service_id"]: i for i in oc["items"]}
        assert st_oc == 200 and oc_map["svc-data-query"]["can_launch"] is False and oc_map["svc-ai-assist"]["can_launch"] is False
        assert len(ops_cp.req("GET", "/t/js01ne0001/api/mode-a/work-orders")[1]["items"]) == 2
        # Cross-tenant path denied
        assert l1_cp.req("GET", "/t/sd02ne0001/api/mode-c/data-platform")[0] == 403
        # Members endpoint role_allowed_services excludes cross-platform from field_operator
        st_mem, mem = l1_cp.req("GET", "/t/js01ne0001/api/members")
        assert st_mem == 200 and "svc-data-query" not in mem["role_allowed_services"]["field_operator"]
        assert "svc-ai-assist" in mem["role_allowed_services"]["group_expert"]
        # Revoke expert's svc-ai-assist -> immediate 403
        exp_mem = next(m for m in mem["members"] if m["user_id"] == "u-expert")
        kept = [s for s in exp_mem["service_ids"] if s != "svc-ai-assist"]
        assert l1_cp.req("PATCH", "/t/js01ne0001/api/members/u-expert", {"role_code": "group_expert", "org_ids": [], "service_ids": kept})[0] == 200
        assert exp_cp.req("GET", "/t/js01ne0001/api/mode-c/ai-platform")[0] == 403
        # Frozen tenant blocks cross-platform endpoints
        assert adm.req("POST", "/admin/api/tenants/js01ne0001/status", {"status": "Frozen"})[0] == 200
        assert l1_cp.req("GET", "/t/js01ne0001/api/mode-c/data-platform")[0] == 403
        assert adm.req("POST", "/admin/api/tenants/js01ne0001/status", {"status": "Active"})[0] == 200
        # Unsubscribe svc-data-query clears member_service_grant -> re-subscribe does NOT silently revive expert grant!
        st_un_d, un_d = l1_cp.req("POST", "/t/js01ne0001/api/subscriptions/svc-data-query/unsubscribe")
        assert st_un_d == 200 and adm.req("POST", f"/admin/api/approvals/{un_d['request_id']}/decision", {"approved": True})[0] == 200
        assert exp_cp.req("GET", "/t/js01ne0001/api/mode-c/data-platform")[0] == 403
        st_re_d, re_d = l1_cp.req("POST", "/t/js01ne0001/api/subscriptions/svc-data-query/subscribe")
        assert st_re_d == 200 and adm.req("POST", f"/admin/api/approvals/{re_d['request_id']}/decision", {"approved": True})[0] == 200
        assert exp_cp.req("GET", "/t/js01ne0001/api/mode-c/data-platform")[0] == 403, "Re-subscribe must NOT silently revive expert grant!"
        print("PASS [22] Cross-platform authz lifecycle (200/403, revoke, freeze, unsubscribe clears grant) OK")

        # [23] Cross-platform X-Ray redaction (incl. Mode B & 429 & dual-cookie), audit events, exact API metering delta & 429 isolation
        # Trigger Mode B recalc as Zhou Mingyuan -> Wang Haifeng MUST NOT see Zhou's Mode B PID/points trace!
        assert l1_cp.req("POST", "/t/js01ne0001/api/mode-b/recalc", {"points": 12000})[0] == 200
        assert l1_cp.req("POST", "/t/js01ne0001/api/mode-b/stop")[0] == 200
        st_ai2, ai2 = l1_cp.req("GET", "/t/js01ne0001/api/mode-c/ai-platform")
        assert st_ai2 == 200
        st_xr, xr = ops_cp.req("GET", "/api/xray")
        assert st_xr == 200
        leaked = [it for it in xr["items"] if (it.get("service_id") in ("svc-ai-assist", "svc-data-query", "svc-recalc") or "mode-b" in (it.get("path") or "")) and it.get("actor_id") != "u-rd-ops"]
        assert not leaked, f"X-Ray leaked unauthorized service trace to ops: {leaked}"
        # Dual-cookie check: even with rs_admin_session present, ?audience=portal MUST redact for Wang Haifeng!
        adm_jwt2 = next(ck.value for ck in adm.cj if ck.name == "rs_admin_session")
        ops_cookies_hdr = "; ".join(f"{ck.name}={ck.value}" for ck in ops_cp.cj)
        st_xrd, xrd = ops_cp.req("GET", "/api/xray?audience=portal", headers={"Cookie": f"{ops_cookies_hdr}; rs_admin_session={adm_jwt2}"})
        assert st_xrd == 200, (st_xrd, xrd)
        leaked_dual = [it for it in xrd["items"] if (it.get("service_id") in ("svc-ai-assist", "svc-data-query", "svc-recalc") or "mode-b" in (it.get("path") or "")) and it.get("actor_id") != "u-rd-ops"]
        assert not leaked_dual, f"Dual-cookie portal X-Ray leaked trace: {leaked_dual}"
        # Audit chain contains MODE_C_AI_PLATFORM_PROXY and MODE_C_DATA_PLATFORM_PROXY
        st_aud, aud_ev = adm.req("GET", "/admin/api/audit?tenant_id=js01ne0001&limit=80")
        actions = {e["action"] for e in aud_ev["items"]}
        assert "MODE_C_DATA_PLATFORM_PROXY" in actions and "MODE_C_AI_PLATFORM_PROXY" in actions, actions
        # Check X-Ray trace itself contains no fake org list
        st_xra, xra = adm.req("GET", "/api/xray")
        ai_trace = next(it for it in xra["items"] if it.get("request_id") == ai2["audit_and_metering"]["request_id"])
        assert ai_trace["provider_platform"] == "人工智能平台" and "如东" not in str(ai_trace)
        # Dual-tenant 429 burst on cross-platform endpoint with EXACT before/after API metering delta!
        assert adm.req("POST", "/api/demo/reset")[0] == 200
        l1_cp2 = Client(demo_key=demo_key)
        assert l1_cp2.req("POST", "/api/auth/login-as", {"user_id": "u-js-admin"})[0] == 200
        assert l1_cp2.req("POST", "/api/auth/switch-tenant", {"target_tenant_id": "js01ne0001"})[0] == 200
        l1_th2 = Client(demo_key=demo_key)
        assert l1_th2.req("POST", "/api/auth/login-as", {"user_id": "u-js-admin"})[0] == 200
        assert l1_th2.req("POST", "/api/auth/switch-tenant", {"target_tenant_id": "js01th0001"})[0] == 200
        ops_post = Client(demo_key=demo_key)
        assert ops_post.req("POST", "/api/auth/login-as", {"user_id": "u-rd-ops"})[0] == 200
        st_met_b, met_b = adm.req("GET", "/admin/api/metering")
        assert st_met_b == 200
        before_calls = next(m for m in met_b["items"] if m["tenant_id"] == "js01ne0001")["total_api_calls"]
        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
            cp_codes = [f.result()[0] for f in [ex.submit(l1_cp2.req, "GET", "/t/js01ne0001/api/mode-c/ai-platform") for _ in range(26)]]
        assert set(cp_codes).issubset({200, 429}) and 429 in cp_codes, cp_codes
        assert l1_th2.req("GET", "/t/js01th0001/api/mode-a/work-orders")[0] == 200
        # Verify Wang Haifeng does NOT see Zhou's 429 ai-platform traces in X-Ray
        st_xro, xro = ops_post.req("GET", "/api/xray?audience=portal")
        assert st_xro == 200
        leaked_429 = [it for it in xro["items"] if it.get("status") == 429 and it.get("actor_id") != "u-rd-ops"]
        assert not leaked_429, f"X-Ray leaked 429 trace to ops: {leaked_429}"
        st_met2, met2 = adm.req("GET", "/admin/api/metering")
        after_calls = next(m for m in met2["items"] if m["tenant_id"] == "js01ne0001")["total_api_calls"]
        assert after_calls - before_calls == cp_codes.count(200), (before_calls, after_calls, cp_codes.count(200))
        st_vfin, vfin = adm.req("POST", "/admin/api/audit/verify?tamper_simulation=false")
        assert st_vfin == 200 and vfin["valid"] is True
        print(f"PASS [23] X-Ray redaction (ai/ModeB/429/dual-cookie), audit events, exact metering delta (+{after_calls - before_calls}) & 429 ({cp_codes.count(429)}×429, th=200) OK")

        # [24] Round 27 rigor checks: P1-01..P1-03, dual-table /rls-check metadata, cross-role 403 request_id audit lookup & 9/5/6 diagnostics + submit
        assert adm.req("POST", "/api/demo/reset")[0] == 200

        # 24a: P1-01 expert demoted to field_operator with empty org_ids MUST be rejected (400), never silently keep all_orgs!
        l1_r27 = Client(demo_key=demo_key)
        assert l1_r27.req("POST", "/api/auth/login-as", {"user_id": "u-js-admin"})[0] == 200
        assert l1_r27.req("POST", "/api/auth/switch-tenant", {"target_tenant_id": "js01ne0001"})[0] == 200
        st_m24, m24 = l1_r27.req("GET", "/t/js01ne0001/api/members")
        exp_m = next(m for m in m24["members"] if m["user_id"] == "u-expert")
        st_demote, _ = l1_r27.req("PATCH", "/t/js01ne0001/api/members/u-expert", {"role_code": "field_operator", "org_ids": [], "service_ids": ["svc-maint"]})
        assert st_demote == 400, f"Demoting group_expert to field_operator with empty org_ids must be 400, got {st_demote}"

        # 24b: P1-03 revoking expert's svc-recalc MUST hide expert's OWN historical Mode B trace in X-Ray!
        exp_r27 = Client(demo_key=demo_key)
        assert exp_r27.req("POST", "/api/auth/login-as", {"user_id": "u-expert"})[0] == 200
        assert exp_r27.req("POST", "/t/js01ne0001/api/mode-b/recalc", {"points": 5000})[0] == 200
        recalc_req_id = exp_r27.last_request_id
        assert exp_r27.req("POST", "/t/js01ne0001/api/mode-b/stop")[0] == 200
        st_xre0, xre0 = exp_r27.req("GET", "/api/xray?audience=portal")
        assert st_xre0 == 200 and any(it.get("request_id") == recalc_req_id for it in xre0["items"]), f"Expected recalc trace before revoke: {xre0['items']}"
        kept_no_recalc = [s for s in exp_m["service_ids"] if s != "svc-recalc"]
        assert l1_r27.req("PATCH", "/t/js01ne0001/api/members/u-expert", {"role_code": "group_expert", "org_ids": [], "service_ids": kept_no_recalc})[0] == 200
        st_xre, xre = exp_r27.req("GET", "/api/xray?audience=portal")
        assert st_xre == 200
        assert not [it for it in xre["items"] if it.get("service_id") == "svc-recalc" or "mode-b" in (it.get("path") or "")], f"Revoked own svc-recalc trace leaked: {xre['items']}"

        # 24c: Dual-table /rls-check structured fields, org_scope_match, no ungranted denominator, P1-02/P1-03 svc-asset & org-scope X-Ray guard
        # Verify js01ne0001 work orders & assets contain zero legacy personal names
        st_wo_chk, wo_chk = l1_r27.req("GET", "/t/js01ne0001/api/mode-a/work-orders")
        st_ast_chk, ast_chk = l1_r27.req("GET", "/t/js01ne0001/api/mode-a/assets")
        assert st_wo_chk == 200 and st_ast_chk == 200
        biz_blob = json.dumps({"wo": wo_chk["items"], "assets": ast_chk["items"]}, ensure_ascii=False)
        assert not any(nm in biz_blob for nm in legacy_person_names), biz_blob
        # Trigger an all_orgs RLS trace as 管理员B first; 用户A MUST NOT see 管理员B's all_orgs trace!
        assert l1_r27.req("GET", "/t/js01ne0001/api/mode-a/rls-check")[0] == 200
        zhou_rls_req_id = l1_r27.last_request_id
        ops_r27 = Client(demo_key=demo_key)
        assert ops_r27.req("POST", "/api/auth/login-as", {"user_id": "u-rd-ops"})[0] == 200
        st_rls, rls_res = ops_r27.req("GET", "/t/js01ne0001/api/mode-a/rls-check")
        rls_req_id = ops_r27.last_request_id
        assert st_rls == 200 and rls_res["passed"] is True and rls_res["sample_status"] == "sufficient", rls_res
        assert rls_res["empty_context_mode"] == "explicit_empty_string" and rls_res["total_rows_admin"] is None and rls_res["assets_total_admin"] is None, rls_res
        assert rls_res["role_info"]["is_superuser"] is False and rls_res["role_info"]["bypass_rls"] is False, rls_res
        assert rls_res["visible_with_valid_context"] == 2 and rls_res["visible_without_context"] == 0, rls_res
        assert rls_res["assets_expected_with_context"] == 3 and rls_res["assets_visible_with_context"] == 3 and rls_res["assets_visible_without_context"] == 0, rls_res
        assert len(rls_res["tables"]) == 2 and all(t["rls_enabled"] and t["force_rls"] and t["org_scope_match"] for t in rls_res["tables"]), rls_res["tables"]
        st_xrr, xrr = ops_r27.req("GET", "/api/xray?audience=portal")
        assert st_xrr == 200
        rls_trace = next(it for it in xrr["items"] if it.get("request_id") == rls_req_id)
        assert "授权=2/空上下文=0" in rls_trace["db_layer"] and "授权=3/空上下文=0" in rls_trace["db_layer"], rls_trace
        assert not any(it.get("request_id") == zhou_rls_req_id for it in xrr["items"]), "Wang Haifeng leaked Zhou Mingyuan all_orgs RLS trace!"

        # P1-02 / P1-03: Removing svc-asset blocks dual-table /rls-check (403) AND hides prior dual-table RLS X-Ray trace!
        ops_m = next(m for m in m24["members"] if m["user_id"] == "u-rd-ops")
        ops_no_asset = [s for s in ops_m["service_ids"] if s != "svc-asset"]
        assert l1_r27.req("PATCH", "/t/js01ne0001/api/members/u-rd-ops", {"role_code": "field_operator", "org_ids": ops_m["org_ids"], "service_ids": ops_no_asset})[0] == 200
        assert ops_r27.req("GET", "/t/js01ne0001/api/mode-a/rls-check")[0] == 403
        st_xrr2, xrr2 = ops_r27.req("GET", "/api/xray?audience=portal")
        assert st_xrr2 == 200 and not any(it.get("request_id") == rls_req_id for it in xrr2["items"]), "Prior dual-table RLS X-Ray trace leaked after revoking svc-asset!"
        # Restore ops services & reset expert grant
        assert adm.req("POST", "/api/demo/reset")[0] == 200

        # 24d: Cross-tenant 403 X-Request-Id exact reconciliation as read-only security auditor (Lin Ruolan)
        st_403, d403 = ops_r27.req("GET", "/t/sd02ne0001/api/mode-a/work-orders")
        denied_req_id = ops_r27.last_request_id
        assert st_403 == 403 and "跨租户" in d403.get("detail", "") and denied_req_id, (st_403, d403, denied_req_id)
        aud_r27 = Client(demo_key=demo_key)
        assert aud_r27.req("POST", "/api/auth/login-as", {"user_id": "u-auditor"})[0] == 200
        st_hit, hit = aud_r27.req("GET", f"/admin/api/audit?scope=all&request_id={denied_req_id}&limit=100")
        assert st_hit == 200 and len(hit["items"]) == 1, hit
        ev_hit = hit["items"][0]
        assert ev_hit["action"] == "CROSS_TENANT_PATH_DENIED" and ev_hit["tenant_id"] == "js01ne0001" and ev_hit["actor_id"] == "u-rd-ops" and ev_hit["request_id"] == denied_req_id and ev_hit["outcome"] == "DENIED" and ev_hit["target"] == "/t/sd02ne0001/api/mode-a/work-orders", ev_hit
        st_miss, miss = aud_r27.req("GET", "/admin/api/audit?scope=all&request_id=nonexistent99&limit=100")
        assert st_miss == 200 and len(miss["items"]) == 0, miss
        st_av, av = aud_r27.req("POST", "/admin/api/audit/verify?tamper_simulation=false")
        assert st_av == 200 and av["valid"] is True, av

        # 24e: Default service bundle (svc-maint + svc-recalc) 9 / 5 / 6 preview diagnostics + 6 CPU onboarding baseline
        base_payload = {
            "tenant_name": "江苏盐城海上风电有限公司",
            "parent_id": "js01000000",
            "industry_code": "NE",
            "api_qps_limit": 20,
            "service_ids": ["svc-maint", "svc-recalc"],
        }
        st_9, p9 = adm.req("POST", "/admin/api/tenants/preview", {**base_payload, "cpu_limit": 9})
        assert st_9 == 400 and "资源池容量" in p9["detail"], (st_9, p9)
        d9 = p9["diagnostics"]
        assert d9["parent_ok"] is True and d9["parent_cpu_after"] == 47.0 and d9["parent_cpu_limit"] == 48.0, d9
        assert d9["pool_ok"] is False and d9["pool_cpu_after"] == 35.0 and d9["pool_safe_cpu_limit"] == 34.0 and d9["pool_overflow_cpu"] == 1.0, d9
        st_5, p5 = adm.req("POST", "/admin/api/tenants/preview", {**base_payload, "cpu_limit": 5})
        assert st_5 == 400 and "服务开销" in p5["detail"], (st_5, p5)
        d5 = p5["diagnostics"]
        assert d5["parent_cpu_after"] == 43.0 and d5["pool_cpu_after"] == 31.0 and d5["service_ok"] is False and d5["reserved_cpu"] == 5.8 and d5["service_shortfall_cpu"] == 0.8, d5
        st_6, p6 = adm.req("POST", "/admin/api/tenants/preview", {**base_payload, "cpu_limit": 6})
        assert st_6 == 200 and p6["diagnostics"]["parent_ok"] is True and p6["diagnostics"]["pool_ok"] is True and p6["diagnostics"]["service_ok"] is True and p6["diagnostics"]["reserved_cpu"] == 5.8, (st_6, p6)
        # Formal submit with 9 CPU still rejected with zero new tenants created
        assert adm.req("POST", "/admin/api/tenants", {**base_payload, "cpu_limit": 9})[0] == 400
        assert len(adm.req("GET", "/admin/api/overview")[1]["tenants"]) == 10

        # P2-03: Shandong parent quota precision (22 + 8.001 > 30) blocked consistently in preview AND submit
        sd_prec = {
            "tenant_name": "山东精度测试站", "parent_id": "sd02000000", "industry_code": "ES",
            "cpu_limit": 8.001, "api_qps_limit": 20, "trust_class": "B", "service_ids": ["svc-recalc"],
        }
        assert adm.req("POST", "/admin/api/tenants/preview", sd_prec)[0] == 400
        assert adm.req("POST", "/admin/api/tenants", sd_prec)[0] == 400

        # P1-07: Idempotent onboarding submit (same idempotency_key returns same tenant_id, no duplicate)
        idem_k = f"e2e-idem-{int(time.time())}"
        st_cr, cr6 = adm.req("POST", "/admin/api/tenants", {**base_payload, "cpu_limit": 6, "idempotency_key": idem_k})
        assert st_cr == 200, cr6
        st_cr_dup, cr6_dup = adm.req("POST", "/admin/api/tenants", {**base_payload, "cpu_limit": 6, "idempotency_key": idem_k})
        assert st_cr_dup == 200 and cr6_dup["tenant_id"] == cr6["tenant_id"] and cr6_dup.get("idempotent_replay") is True, (st_cr_dup, cr6_dup)
        st_cr_conf, _ = adm.req("POST", "/admin/api/tenants", {**base_payload, "cpu_limit": 7, "idempotency_key": idem_k})
        assert st_cr_conf == 409, f"Mismatched payload reusing idem_key must return 409, got {st_cr_conf}"
        pr6 = wait_onboarding_settled(adm, cr6["tenant_id"])
        expected_sids = {"svc-portal", "svc-todo", "svc-asset", "svc-flow", "svc-maint", "svc-recalc"}
        assert {s["service_id"] for s in pr6["subscriptions"]} == expected_sids and all(s["status"] == "Ready" for s in pr6["subscriptions"]), pr6["subscriptions"]
        ov24 = adm.req("GET", "/admin/api/overview")[1]
        assert len(ov24["tenants"]) == 11, len(ov24["tenants"])
        total_subs24 = sum(len([s for s in t["subscriptions"] if s["status"] != "Unsubscribed"]) for t in ov24["tenants"])
        assert total_subs24 == 56, total_subs24
        p_js24 = next(p for p in ov24["pools"] if p["pool_id"] == "pool-js-l1")
        assert p_js24["allocated_cpu"] == 32.0 and p_js24["safe_cpu_limit"] == 34.0 and p_js24["remaining_cpu"] == 2.0, p_js24
        js_l2_used = sum(t["cpu_limit"] for t in ov24["tenants"] if t["parent_id"] == "js01000000" and t["status"] != "Archived")
        assert js_l2_used == 44.0, js_l2_used
        met24 = adm.req("GET", "/admin/api/metering")[1]
        assert len(met24["items"]) == 8, len(met24["items"])
        yc_met = next(m for m in met24["items"] if m["tenant_id"] == cr6["tenant_id"])
        assert yc_met["showback_amount"] == 696.0 and yc_met["billed_cpu_max"] == 5.8, yc_met
        print(f"PASS [24] Round 27 P1-01/02/03 guards, dual-table RLS, auditor request_id={denied_req_id} exact hit (1), 9/5/6 diagnostics & 6 CPU submit (11 tenants, 56 subs, 44/48, 32/34) OK")

        # [25] Round 34: WO description + preset backfill + expected_version 409 lock + Stage 2 Provisioning/freeze guard + reset mid-onboarding
        assert adm.req("POST", "/api/demo/reset")[0] == 200
        l1_r34 = Client(demo_key=demo_key)
        assert l1_r34.req("POST", "/api/auth/login-as", {"user_id": "u-js-admin"})[0] == 200
        assert l1_r34.req("POST", "/api/auth/switch-tenant", {"target_tenant_id": "js01ne0001"})[0] == 200
        st_wl, wl = l1_r34.req("GET", "/t/js01ne0001/api/mode-a/work-orders")
        assert st_wl == 200 and len(wl["items"]) >= 4, wl
        assert all(bool((i.get("description") or "").strip()) for i in wl["items"]), wl["items"]

        # >500 char description rejected (400)
        st_long, _ = l1_r34.req("POST", "/t/js01ne0001/api/mode-a/work-orders", {
            "org_id": "org-js01ne0001-01", "title": "超长说明测试", "description": "长" * 501,
        })
        assert st_long == 400, f"Expected 400 for >500 char description, got {st_long}"

        # Create with valid description & test expected_version optimistic lock
        custom_desc = "齿轮箱油样金属磨粒监测偏高，需安排专项排查。"
        st_nc, nc = l1_r34.req("POST", "/t/js01ne0001/api/mode-a/work-orders", {
            "org_id": "org-js01ne0001-01", "title": "R34说明与乐观锁测试", "description": custom_desc,
        })
        assert st_nc == 200 and nc["item"]["description"] == custom_desc and nc["item"]["version"] == 1, nc
        wo_id = nc["item"]["order_id"]
        st_stale, _ = l1_r34.req("PATCH", f"/t/js01ne0001/api/mode-a/work-orders/{wo_id}/status", {
            "status": "执行中", "expected_version": 99,
        })
        assert st_stale == 409, f"Expected 409 on stale expected_version, got {st_stale}"
        st_ok_ver, ok_ver = l1_r34.req("PATCH", f"/t/js01ne0001/api/mode-a/work-orders/{wo_id}/status", {
            "status": "执行中", "expected_version": 1,
        })
        assert st_ok_ver == 200 and ok_ver["item"]["version"] == 2 and ok_ver["item"]["description"] == custom_desc, ok_ver
        # Backward compat: omit expected_version
        st_compat, compat_res = l1_r34.req("PATCH", f"/t/js01ne0001/api/mode-a/work-orders/{wo_id}/status", {
            "status": "待验收",
        })
        assert st_compat == 200 and compat_res["item"]["version"] == 3, compat_res

        # Stage 2 real Provisioning state + freeze blocked while in-flight
        r34_payload = {
            "tenant_name": "江苏盐城阶段二竞态测试",
            "parent_id": "js01000000",
            "industry_code": "NE",
            "cpu_limit": 6,
            "api_qps_limit": 20,
            "service_ids": ["svc-maint", "svc-recalc"],
        }
        st_cr34, cr34 = adm.req("POST", "/admin/api/tenants", r34_payload)
        assert st_cr34 == 200, cr34
        tid34 = cr34["tenant_id"]
        # Immediately freezing while Provisioning/Pending MUST fail with 400
        st_fr_block, fr_block = adm.req("POST", f"/admin/api/tenants/{tid34}/status", {"status": "Frozen"})
        assert st_fr_block == 400, (st_fr_block, fr_block)
        # Rapidly sample to observe real staged Provisioning -> Ready transition
        saw_stage2_prov = False
        deadline34 = time.monotonic() + 30.0
        while time.monotonic() < deadline34:
            st_p, pr34 = adm.req("GET", f"/admin/api/tenants/{tid34}/progress")
            assert st_p == 200, pr34
            if any(s["status"] == "Provisioning" for s in pr34["subscriptions"]):
                saw_stage2_prov = True
            pending34 = [s for s in pr34["subscriptions"] if s["status"] in ("Pending", "Provisioning")]
            if pr34["tenant"]["status"] == "Active" and not pending34:
                break
            time.sleep(0.18)
        else:
            raise AssertionError("R34 Stage 2 tenant did not settle within 30s")
        # Also confirm lifecycle event captured Provisioning transition even if polling missed a slice
        saw_event_prov = any(e.get("stage") == "阶段二·开始开通" and e.get("to_state") == "Provisioning" for e in pr34["events"])
        assert saw_stage2_prov or saw_event_prov, f"Expected real Provisioning state/event, got {pr34['events']}"

        # Reset mid-onboarding cancels in-flight task cleanly
        assert adm.req("POST", "/api/demo/reset")[0] == 200
        st_cr35, cr35 = adm.req("POST", "/admin/api/tenants", r34_payload)
        assert st_cr35 == 200, cr35
        tid35 = cr35["tenant_id"]
        time.sleep(0.5)
        st_rst35, _ = adm.req("POST", "/api/demo/reset")
        assert st_rst35 == 200, st_rst35
        time.sleep(1.0)
        assert adm.req("GET", f"/admin/api/tenants/{tid35}/progress")[0] == 404
        assert len(adm.req("GET", "/admin/api/overview")[1]["tenants"]) == 10
        print(f"PASS [25] Round 34 WO description/409-lock, Stage 2 Provisioning (polled={saw_stage2_prov}, event={saw_event_prov}), freeze-blocked & reset-mid-onboarding OK")

        # [26] Round 34B: P0-01/P0-02 concurrent quota+ops-ticket (no deadlock/oversubscription), P1-03 Provisioning->Active block, P1-04 subscribe-approve-after-freeze block, P1-08 7-digit phone mask, P1-09 Decimal >2-digit block
        assert adm.req("POST", "/api/demo/reset")[0] == 200
        # P1-09: >2 decimal places rejected in preview & submit (including high-precision 16.000000000000001 that float would truncate!)
        l1_r34b = Client(demo_key=demo_key)
        assert l1_r34b.req("POST", "/api/auth/login-as", {"user_id": "u-js-admin"})[0] == 200
        assert l1_r34b.req("POST", "/api/auth/switch-tenant", {"target_tenant_id": "js01ne0001"})[0] == 200
        st_d1, _ = l1_r34b.req("POST", "/t/js01ne0001/api/quota/preview", {"target_cpu_limit": 16.005, "target_window_limit": 20})
        assert st_d1 == 400, f"Expected 400 for 16.005 CPU preview, got {st_d1}"
        st_d2, _ = adm.req("POST", "/admin/api/tenants/js01ne0001/quota", {"target_cpu_limit": 16.005, "target_window_limit": 20})
        assert st_d2 == 400, f"Expected 400 for 16.005 CPU admin submit, got {st_d2}"

        # Raw wire-precision test using exact unrounded JSON bytes
        def raw_post_json(client: Client, path: str, raw_body: str) -> int:
            hdrs = {"Content-Type": "application/json", "X-Demo-Key": client.demo_key, "X-CSRF-Token": client.csrf}
            r = urllib.request.Request(BASE + path, data=raw_body.encode("utf-8"), headers=hdrs, method="POST")
            try:
                with client.opener.open(r, timeout=15) as resp:
                    return resp.status
            except urllib.error.HTTPError as e:
                return e.code

        st_hp_pv = raw_post_json(l1_r34b, "/t/js01ne0001/api/quota/preview", '{"target_cpu_limit": 16.000000000000001, "target_window_limit": 20}')
        assert st_hp_pv == 400, f"Expected 400 for 16.000000000000001 preview, got {st_hp_pv}"
        st_hp_adm = raw_post_json(adm, "/admin/api/tenants/js01ne0001/quota", '{"target_cpu_limit": 16.000000000000001, "target_window_limit": 20}')
        assert st_hp_adm == 400, f"Expected 400 for 16.000000000000001 admin submit, got {st_hp_adm}"
        st_hp_29 = raw_post_json(adm, "/admin/api/tenants/js01ne0001/quota", '{"target_cpu_limit": 16.000000000000000000000000001, "target_window_limit": 20}')
        assert st_hp_29 == 400, f"Expected 400 for 29-digit decimal admin submit, got {st_hp_29}"
        st_hp_exp = raw_post_json(adm, "/admin/api/tenants/js01ne0001/quota", '{"target_cpu_limit": 1e-999999999999999999, "target_window_limit": 20}')
        assert st_hp_exp == 400, f"Expected 400 for extreme exponent admin submit, got {st_hp_exp}"

        # P1-08: 7-digit phone completely masked for non-sensitive role on create, list, AND status PATCH
        ops_r34b = Client(demo_key=demo_key)
        assert ops_r34b.req("POST", "/api/auth/login-as", {"user_id": "u-rd-ops"})[0] == 200
        st_ph, wo_ph = ops_r34b.req("POST", "/t/js01ne0001/api/mode-a/work-orders", {
            "org_id": "org-js01ne0001-01", "title": "七位电话脱敏测试", "contact_phone": "7654321",
        })
        assert st_ph == 200 and wo_ph["item"]["contact_phone"] == "****", wo_ph
        ph_id = wo_ph["item"]["order_id"]
        st_ph_list, ph_list = ops_r34b.req("GET", "/t/js01ne0001/api/mode-a/work-orders")
        assert st_ph_list == 200 and next(x for x in ph_list["items"] if x["order_id"] == ph_id)["contact_phone"] == "****"
        st_ph_pat, ph_pat = ops_r34b.req("PATCH", f"/t/js01ne0001/api/mode-a/work-orders/{ph_id}/status", {"status": "执行中", "expected_version": 1})
        assert st_ph_pat == 200 and ph_pat["item"]["contact_phone"] == "****", ph_pat

        # P1-04: Subscribe request submitted while Active -> tenant Frozen -> approval MUST return 400 and NOT add Ready subscription
        st_sub_req, sub_req = l1_r34b.req("POST", "/t/js01ne0001/api/subscriptions/svc-defects/subscribe")
        assert st_sub_req == 200 and sub_req["status"] == "PendingApproval", sub_req
        assert adm.req("POST", "/admin/api/tenants/js01ne0001/status", {"status": "Frozen"})[0] == 200
        st_ap_fr, _ = adm.req("POST", f"/admin/api/approvals/{sub_req['request_id']}/decision", {"approved": True})
        assert st_ap_fr == 400, f"Expected 400 approving subscribe while tenant Frozen, got {st_ap_fr}"
        pr_fr = adm.req("GET", "/admin/api/tenants/js01ne0001/progress")[1]
        assert not any(s["service_id"] == "svc-defects" and s["status"] == "Ready" for s in pr_fr["subscriptions"]), pr_fr["subscriptions"]
        assert adm.req("POST", "/admin/api/tenants/js01ne0001/status", {"status": "Active"})[0] == 200

        # P1-03: Submitting Active while tenant is in Stage 1 Provisioning MUST return 400 and NOT abort Stage 1
        st_p103, cr_p103 = adm.req("POST", "/admin/api/tenants", {
            "tenant_name": "阶段一状态保护测试", "parent_id": "js01000000", "industry_code": "NE",
            "cpu_limit": 6, "api_qps_limit": 20, "service_ids": ["svc-maint"],
        })
        assert st_p103 == 200, cr_p103
        st_act_block, _ = adm.req("POST", f"/admin/api/tenants/{cr_p103['tenant_id']}/status", {"status": "Active"})
        assert st_act_block == 400, f"Expected 400 setting Active during Provisioning, got {st_act_block}"
        pr_p103 = wait_onboarding_settled(adm, cr_p103["tenant_id"])
        assert pr_p103["tenant"]["status"] == "Active" and all(s["status"] == "Ready" for s in pr_p103["subscriptions"]), pr_p103

        # P0-01 & P0-02: Concurrent ops-ticket callback (L2->L1 tier change) vs direct admin quota change -> zero 500 deadlock, zero pool oversubscription
        assert adm.req("POST", "/api/demo/reset")[0] == 200
        # Prepare a PendingOps ticket moving js01ip0001 (L2) to L1 with 6 CPU
        jj_r34b = Client(demo_key=demo_key)
        assert jj_r34b.req("POST", "/api/auth/login-as", {"user_id": "u-jj-admin"})[0] == 200
        st_q_ip, q_ip = jj_r34b.req("POST", "/t/js01ip0001/api/quota/changes", {"target_cpu_limit": 6, "target_window_limit": 20, "target_tier": "L1"})
        assert st_q_ip == 200, q_ip
        st_ap_ip, ap_ip = adm.req("POST", f"/admin/api/approvals/{q_ip['request_id']}/decision", {"approved": True})
        assert st_ap_ip == 200 and ap_ip["status"] == "PendingOps", ap_ip
        adm_c2 = Client(demo_key=demo_key)
        assert adm_c2.req("POST", "/api/auth/login-as", {"user_id": "u-super"})[0] == 200
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
            f_ops = ex.submit(adm.req, "POST", f"/admin/api/ops-tickets/{q_ip['request_id']}/complete")
            f_dir = ex.submit(adm_c2.req, "POST", "/admin/api/tenants/js01ip0001/quota", {"target_cpu_limit": 16, "target_window_limit": 20, "target_tier": "L2"})
            r_ops, r_dir = f_ops.result(), f_dir.result()
        assert 500 not in (r_ops[0], r_dir[0]), f"Deadlock/500 detected: ops={r_ops}, dir={r_dir}"
        ov_c = adm.req("GET", "/admin/api/overview")[1]
        for p in ov_c["pools"]:
            assert p["allocated_cpu"] <= p["safe_cpu_limit"] + 1e-6, f"Pool oversubscribed! {p}"

        # Also test concurrent ops-ticket pool expansion (js01ne0001 -> 25 CPU) vs direct quota change (17 CPU) -> zero 500 deadlock
        assert adm.req("POST", "/api/demo/reset")[0] == 200
        st_ne25, ne25 = adm.req("POST", "/admin/api/tenants/js01ne0001/quota", {"target_cpu_limit": 25, "target_window_limit": 20, "target_tier": "L1"})
        assert st_ne25 == 200 and ne25["status"] == "PendingOps", ne25
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
            f1 = ex.submit(adm.req, "POST", f"/admin/api/ops-tickets/{ne25['request_id']}/complete")
            f2 = ex.submit(adm_c2.req, "POST", "/admin/api/tenants/js01ne0001/quota", {"target_cpu_limit": 17, "target_window_limit": 20, "target_tier": "L1"})
            res1, res2 = f1.result(), f2.result()
        assert 500 not in (res1[0], res2[0]), f"Deadlock/500 on ne25 vs ne17: {res1}, {res2}"
        ov_c2 = adm.req("GET", "/admin/api/overview")[1]
        for p in ov_c2["pools"]:
            assert p["allocated_cpu"] <= p["safe_cpu_limit"] + 1e-6, f"Pool oversubscribed after ne25 race! {p}"

        # P0-02 cross-level: L1 js01000000 subscribe(svc-flow) approval CONCURRENT with L2 js01ne0001 ops-ticket completion -> BOTH MUST return 200!
        assert adm.req("POST", "/api/demo/reset")[0] == 200
        l1_xl = Client(demo_key=demo_key)
        assert l1_xl.req("POST", "/api/auth/login-as", {"user_id": "u-js-admin"})[0] == 200
        st_l1_sub, l1_sub_req = l1_xl.req("POST", "/t/js01000000/api/subscriptions/svc-flow/subscribe")
        assert st_l1_sub == 200 and l1_sub_req["status"] == "PendingApproval", l1_sub_req
        st_ne_q, ne_q = adm.req("POST", "/admin/api/tenants/js01ne0001/quota", {"target_cpu_limit": 25, "target_window_limit": 20, "target_tier": "L1"})
        assert st_ne_q == 200 and ne_q["status"] == "PendingOps", ne_q
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
            fx1 = ex.submit(adm.req, "POST", f"/admin/api/approvals/{l1_sub_req['request_id']}/decision", {"approved": True})
            fx2 = ex.submit(adm_c2.req, "POST", f"/admin/api/ops-tickets/{ne_q['request_id']}/complete")
            rx1, rx2 = fx1.result(), fx2.result()
        assert rx1[0] == 200 and rx2[0] == 200, f"Cross-level lock race failed (expected 200/200): L1={rx1}, L2={rx2}"
        print(f"PASS [26] Round 34B/C P0-01/P0-02 concurrent locks (ip:{r_ops[0]}/{r_dir[0]}, ne:{res1[0]}/{res2[0]}, cross:{rx1[0]}/{rx2[0]}), P1-03/04/08/09 ALL OK")

    finally:
        st_fin, _ = adm.req("POST", "/api/demo/reset")
        assert st_fin == 200, f"Final reset failed with {st_fin}"

    print("\nALL 26 ENHANCED V2 E2E CHECK GROUPS PASSED.")


if __name__ == "__main__":
    main()
