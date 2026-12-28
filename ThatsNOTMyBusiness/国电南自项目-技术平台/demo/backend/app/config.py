# -*- coding: utf-8 -*-
"""运行配置：默认收口于用户态目录与回环地址，显式禁用 GPU。"""
import os
import secrets
from pathlib import Path

os.environ["CUDA_VISIBLE_DEVICES"] = ""

BASE_DIR = Path(os.environ.get("DEMO_BASE_DIR", "/data1/jgd/tenant-platform-demo"))
RUN_DIR = Path(os.environ.get("DEMO_RUN_DIR", str(BASE_DIR / "run")))
PG_SOCKET_DIR = os.environ.get("DEMO_PG_SOCKET_DIR", str(RUN_DIR / "pgsock"))
PG_PORT = int(os.environ.get("DEMO_PG_PORT", "5432"))

PG_ADMIN_USER = os.environ.get("DEMO_PG_ADMIN_USER", "demo_admin")
PG_ADMIN_PASSWORD = os.environ.get("DEMO_PG_ADMIN_PASSWORD", "demo_admin_local")
PG_BIZ_USER = os.environ.get("DEMO_PG_BIZ_USER", "biz_app_user")
PG_BIZ_PASSWORD = os.environ.get("DEMO_PG_BIZ_PASSWORD", "demo_biz_local")
PG_AUDIT_USER = os.environ.get("DEMO_PG_AUDIT_USER", "audit_writer")
PG_AUDIT_PASSWORD = os.environ.get("DEMO_PG_AUDIT_PASSWORD", "demo_audit_local")

EXPECTED_V2_DB = "tenant_platform_v2"
EXPECTED_AUDIT_DB = "tenant_audit"
PLATFORM_DB = os.environ.get("DEMO_PLATFORM_DB", EXPECTED_V2_DB)
AUDIT_DB = os.environ.get("DEMO_AUDIT_DB", EXPECTED_AUDIT_DB)

JWT_SECRET_PATH = RUN_DIR / "jwt.secret"


def load_or_create_jwt_secret() -> str:
    env_sec = os.environ.get("DEMO_JWT_SECRET")
    if env_sec:
        return env_sec
    try:
        RUN_DIR.mkdir(parents=True, exist_ok=True)
        if JWT_SECRET_PATH.exists():
            val = JWT_SECRET_PATH.read_text(encoding="utf-8").strip()
            if len(val) >= 32:
                return val
        val = secrets.token_hex(32)
        JWT_SECRET_PATH.write_text(val, encoding="utf-8")
        os.chmod(JWT_SECRET_PATH, 0o600)
        return val
    except OSError:
        return secrets.token_hex(32)


JWT_SECRET = load_or_create_jwt_secret()
JWT_ALG = "HS256"
JWT_TTL_SECONDS = int(os.environ.get("DEMO_JWT_TTL_SECONDS", "3600"))

DEMO_KEY_PATH = RUN_DIR / "demo_access.key"


def load_or_create_demo_key() -> str:
    env_key = os.environ.get("DEMO_PRESENTER_KEY")
    if env_key:
        return env_key.strip()
    try:
        RUN_DIR.mkdir(parents=True, exist_ok=True)
        if DEMO_KEY_PATH.exists():
            val = DEMO_KEY_PATH.read_text(encoding="utf-8").strip()
            if len(val) >= 16:
                return val
        val = secrets.token_urlsafe(18)
        DEMO_KEY_PATH.write_text(val, encoding="utf-8")
        os.chmod(DEMO_KEY_PATH, 0o600)
        return val
    except OSError:
        return secrets.token_urlsafe(18)


DEMO_REQUIRE_PRESENTER_KEY = os.environ.get("DEMO_REQUIRE_PRESENTER_KEY", "1") == "1"
DEMO_PRESENTER_KEY = load_or_create_demo_key()
COOKIE_PRESENTER = "rs_demo_presenter"

RATE_LIMIT_WINDOW_SEC = int(os.environ.get("DEMO_RATE_WINDOW_SEC", "10"))
RATE_LIMIT_DEFAULT_MAX = int(os.environ.get("DEMO_RATE_DEFAULT_MAX", "20"))

MODE_B_TIMEOUT_SEC = float(os.environ.get("DEMO_MODE_B_TIMEOUT_SEC", "15"))
FRONTEND_DIST_DIR = Path(
    os.environ.get(
        "DEMO_FRONTEND_DIST",
        str(Path(__file__).resolve().parents[2] / "frontend" / "dist"),
    )
)
MODE_B_WORKER_SCRIPT = Path(__file__).resolve().parent / "mode_b_worker.py"
COOKIE_ADMIN = "rs_admin_session"
COOKIE_PORTAL = "rs_portal_session"
COOKIE_CSRF = "rs_csrf_token"
DEMO_RUN_ID = os.environ.get("DEMO_RUN_ID", "demo-v2-seed-01")
