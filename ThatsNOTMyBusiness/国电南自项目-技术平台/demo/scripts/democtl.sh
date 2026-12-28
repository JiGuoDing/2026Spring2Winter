#!/usr/bin/env bash
set -euo pipefail

# 严格收口在本人专属目录，显式禁用 GPU，绝不触碰他人进程或系统配置
export CUDA_VISIBLE_DEVICES=""
DEMO_HOME_RAW="${DEMO_BASE_DIR:-/data1/jgd/tenant-platform-demo}"
DEMO_HOME="$(readlink -m "${DEMO_HOME_RAW}")"
ME="$(whoami)"
case "${DEMO_HOME}" in
  "/data1/${ME}/"*) ;;
  *)
    echo "[democtl] ERROR: DEMO_BASE_DIR 必须位于本人专属目录 /data1/${ME}/ 下，收到 ${DEMO_HOME}" >&2
    exit 1
    ;;
esac
if [[ -e "${DEMO_HOME}" && "$(stat -c '%U' "${DEMO_HOME}" 2>/dev/null || true)" != "${ME}" ]]; then
  echo "[democtl] ERROR: 目录属主与当前用户 ${ME} 不一致: ${DEMO_HOME}" >&2
  exit 1
fi
PG_BIN="${DEMO_HOME}/pg/bin"
PG_DATA="${DEMO_HOME}/postgres/data"
RUN_DIR="${DEMO_HOME}/run"
PG_SOCK="${RUN_DIR}/pgsock"
LOG_DIR="${DEMO_HOME}/logs"
VENV_PY="${DEMO_HOME}/env/bin/python"
APP_DIR="${DEMO_HOME}/backend"
PID_FILE="${RUN_DIR}/uvicorn.pid"
START_FILE="${RUN_DIR}/uvicorn.starttime"
KEY_FILE="${RUN_DIR}/demo_access.key"
HOST="${DEMO_HOST:-127.0.0.1}"
PORT="${DEMO_PORT:-18090}"
export DEMO_BASE_DIR="${DEMO_HOME}"
export DEMO_RUN_DIR="${RUN_DIR}"
export DEMO_PG_SOCKET_DIR="${PG_SOCK}"
export DEMO_FRONTEND_DIST="${DEMO_HOME}/frontend/dist"
export DEMO_PLATFORM_DB="${DEMO_PLATFORM_DB:-tenant_platform_v2}"
export DEMO_AUDIT_DB="${DEMO_AUDIT_DB:-tenant_audit}"
export DEMO_REQUIRE_PRESENTER_KEY="${DEMO_REQUIRE_PRESENTER_KEY:-1}"
export LD_LIBRARY_PATH="${DEMO_HOME}/pg/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"

if [[ "${HOST}" != "127.0.0.1" && "${HOST}" != "localhost" ]]; then
  echo "[democtl] ERROR: 默认仅允许绑定回环地址 127.0.0.1/localhost，收到 HOST=${HOST}" >&2
  exit 1
fi
if ! [[ "${PORT}" =~ ^[0-9]+$ ]] || (( PORT < 1024 || PORT > 65535 )); then
  echo "[democtl] ERROR: 非法端口 PORT=${PORT}" >&2
  exit 1
fi

mkdir -p "${RUN_DIR}" "${PG_SOCK}" "${LOG_DIR}" "${DEMO_HOME}/postgres"
chmod 700 "${RUN_DIR}" "${PG_SOCK}"

proc_starttime() {
  local pid="$1"
  [[ -r "/proc/${pid}/stat" ]] || return 0
  sed 's/.*) //' "/proc/${pid}/stat" 2>/dev/null | awk '{print $20}' || true
}

check_health_pid() {
  local pid="$1"
  DEMO_CHECK_HOST="${HOST}" DEMO_CHECK_PORT="${PORT}" DEMO_CHECK_PID="${pid}" \
    "${VENV_PY}" -c "import json, os, sys, urllib.request; d=json.loads(urllib.request.urlopen(f'http://{os.environ[\"DEMO_CHECK_HOST\"]}:{os.environ[\"DEMO_CHECK_PORT\"]}/api/health', timeout=2).read().decode()); sys.exit(0 if d.get('ok') and str(d.get('main_pid'))==os.environ['DEMO_CHECK_PID'] else 1)" >/dev/null 2>&1
}

is_my_uvicorn() {
  local pid="$1"
  local expected_st="${2:-}"
  local require_st="${3:-0}"
  [[ "${pid}" =~ ^[0-9]+$ ]] && kill -0 "${pid}" 2>/dev/null || return 1
  local owner cwd st
  owner="$(ps -o user= -p "${pid}" 2>/dev/null | tr -d ' ')"
  cwd="$(readlink "/proc/${pid}/cwd" 2>/dev/null || true)"
  st="$(proc_starttime "${pid}")"
  [[ "${owner}" == "$(whoami)" ]] || return 1
  [[ "${cwd}" == "${APP_DIR}" ]] || return 1
  if [[ "${require_st}" == "1" ]]; then
    [[ -n "${expected_st}" && -n "${st}" && "${st}" == "${expected_st}" ]] || return 1
  elif [[ -n "${expected_st}" && "${st}" != "${expected_st}" ]]; then
    return 1
  fi
  DEMO_CHECK_PID="${pid}" DEMO_CHECK_PORT="${PORT}" "${VENV_PY}" - <<'PY' >/dev/null 2>&1
import os, sys
pid = os.environ["DEMO_CHECK_PID"]
port = os.environ["DEMO_CHECK_PORT"]
with open(f"/proc/{pid}/cmdline", "rb") as f:
    argv = [x.decode("utf-8", "ignore") for x in f.read().split(b"\x00") if x]
has_mod = any(argv[i:i+2] == ["uvicorn", "app.main:app"] for i in range(len(argv) - 1))
has_port = any(argv[i:i+2] == ["--port", port] for i in range(len(argv) - 1))
sys.exit(0 if has_mod and has_port else 1)
PY
}

init_pg_if_needed() {
  if [[ ! -f "${PG_DATA}/PG_VERSION" ]]; then
    echo "[democtl] 初始化用户态 PostgreSQL 16 数据目录..."
    local pwfile="${RUN_DIR}/.pgpass_init"
    printf '%s\n' "${DEMO_PG_ADMIN_PASSWORD:-demo_admin_local}" > "${pwfile}"
    chmod 600 "${pwfile}"
    "${PG_BIN}/initdb" -D "${PG_DATA}" -U demo_admin --pwfile="${pwfile}" -E UTF8 --locale=C.UTF-8 -A scram-sha-256
    rm -f "${pwfile}"
    {
      echo "listen_addresses = ''"
      echo "unix_socket_directories = '${PG_SOCK}'"
      echo "unix_socket_permissions = 0700"
      echo "port = 5432"
      echo "max_connections = 40"
      echo "shared_buffers = 64MB"
      echo "logging_collector = off"
    } >> "${PG_DATA}/postgresql.conf"
  fi
}

ensure_pg_dbs_and_roles() {
  # 幂等创建受限角色与 v2 旁路业务库（绝不删除或改动旧版 tenant_platform 与历史 tenant_audit）
  PG_SOCK_ENV="${PG_SOCK}" \
    DEMO_PG_ADMIN_PASSWORD="${DEMO_PG_ADMIN_PASSWORD:-demo_admin_local}" \
    DEMO_PG_BIZ_PASSWORD="${DEMO_PG_BIZ_PASSWORD:-demo_biz_local}" \
    DEMO_PG_AUDIT_PASSWORD="${DEMO_PG_AUDIT_PASSWORD:-demo_audit_local}" \
    DEMO_PLATFORM_DB_ENV="${DEMO_PLATFORM_DB}" \
    DEMO_AUDIT_DB_ENV="${DEMO_AUDIT_DB}" \
    "${VENV_PY}" - <<'PY'
import os, psycopg
from psycopg import sql
sock = os.environ["PG_SOCK_ENV"]
adm_pw = os.environ["DEMO_PG_ADMIN_PASSWORD"]
biz_pw = os.environ["DEMO_PG_BIZ_PASSWORD"]
aud_pw = os.environ["DEMO_PG_AUDIT_PASSWORD"]
plat_db = os.environ["DEMO_PLATFORM_DB_ENV"]
aud_db = os.environ["DEMO_AUDIT_DB_ENV"]
if plat_db != "tenant_platform_v2":
    raise SystemExit(f"[democtl] Refusing unexpected v2 platform db: {plat_db}")
if aud_db != "tenant_audit":
    raise SystemExit(f"[democtl] Refusing unexpected audit db: {aud_db}")
with psycopg.connect(f"host={sock} port=5432 dbname=postgres user=demo_admin password={adm_pw}", autocommit=True) as conn:
    with conn.cursor() as cur:
        for role, pw in (("biz_app_user", biz_pw), ("audit_writer", aud_pw)):
            cur.execute("SELECT rolsuper, rolbypassrls, rolcreatedb, rolcreaterole FROM pg_roles WHERE rolname=%s", (role,))
            rm = cur.fetchone()
            if not rm:
                cur.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS").format(sql.Identifier(role), sql.Literal(pw)))
            elif any(rm):
                raise SystemExit(f"[democtl] Refusing unsafe role privileges for {role}: {rm}")
        for db in (plat_db, aud_db):
            cur.execute("SELECT 1 FROM pg_database WHERE datname=%s", (db,))
            if not cur.fetchone():
                cur.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(db)))
with psycopg.connect(f"host={sock} port=5432 dbname={plat_db} user=demo_admin password={adm_pw}", autocommit=True) as conn:
    with conn.cursor() as cur:
        cur.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(sql.Identifier(plat_db)))
        cur.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO biz_app_user").format(sql.Identifier(plat_db)))
with psycopg.connect(f"host={sock} port=5432 dbname={aud_db} user=demo_admin password={adm_pw}", autocommit=True) as conn:
    with conn.cursor() as cur:
        cur.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(sql.Identifier(aud_db)))
        cur.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO audit_writer").format(sql.Identifier(aud_db)))
print(f"[democtl] PostgreSQL 逻辑库（{plat_db} / {aud_db}）与受限角色就绪")
PY
}

start_pg() {
  init_pg_if_needed
  if "${PG_BIN}/pg_ctl" -D "${PG_DATA}" status >/dev/null 2>&1; then
    echo "[democtl] PostgreSQL 已在运行"
  else
    echo "[democtl] 启动用户态 PostgreSQL（仅私有 Unix Socket）..."
    touch "${LOG_DIR}/postgres.log"
    chmod 600 "${LOG_DIR}/postgres.log"
    "${PG_BIN}/pg_ctl" -D "${PG_DATA}" -l "${LOG_DIR}/postgres.log" -w start
  fi
  ensure_pg_dbs_and_roles
}

start_app() {
  if [[ -f "${PID_FILE}" ]]; then
    local old_pid old_st
    old_pid="$(cat "${PID_FILE}" 2>/dev/null || true)"
    old_st="$(cat "${START_FILE}" 2>/dev/null || true)"
    if is_my_uvicorn "${old_pid}" "${old_st}" 1; then
      if check_health_pid "${old_pid}"; then
        echo "[democtl] FastAPI 已在运行且健康核验通过 (PID=${old_pid})"
        return 0
      fi
      echo "[democtl] ERROR: PID=${old_pid} 仍存活但健康检查暂未通过，保留 PID 文件并中止重复启动" >&2
      return 1
    fi
    if [[ "${old_pid}" =~ ^[0-9]+$ ]] && kill -0 "${old_pid}" 2>/dev/null; then
      echo "[democtl] ERROR: PID=${old_pid} 仍存活但身份或启动时间校验未通过，保留 PID 文件并拒绝重复启动" >&2
      return 1
    fi
    rm -f "${PID_FILE}" "${START_FILE}"
  fi
  echo "[democtl] 启动 FastAPI 主进程 (${HOST}:${PORT})..."
  cd "${APP_DIR}"
  touch "${LOG_DIR}/uvicorn.log"
  chmod 600 "${LOG_DIR}/uvicorn.log"
  nohup "${VENV_PY}" -m uvicorn app.main:app --host "${HOST}" --port "${PORT}" --workers 1 --no-access-log --log-level info \
    > "${LOG_DIR}/uvicorn.log" 2>&1 < /dev/null &
  local new_pid=$!
  sleep 0.2
  local new_st
  new_st="$(proc_starttime "${new_pid}")"
  echo "${new_pid}" > "${PID_FILE}"
  echo "${new_st}" > "${START_FILE}"
  for i in $(seq 1 30); do
    if check_health_pid "${new_pid}"; then
      echo "[democtl] 健康检查与 PID 核验通过 (PID=${new_pid}, http://${HOST}:${PORT}/)"
      if [[ -f "${KEY_FILE}" ]]; then
        echo "[democtl] 演示口令文件: ${KEY_FILE}（请在口令框输入后解锁，口令不进入 URL 与访问日志）"
      fi
      return 0
    fi
    sleep 0.4
  done
  echo "[democtl] ERROR: 启动超时，请查看 ${LOG_DIR}/uvicorn.log" >&2
  tail -n 30 "${LOG_DIR}/uvicorn.log" >&2 || true
  return 1
}

stop_app() {
  if [[ -f "${PID_FILE}" ]]; then
    local pid st
    pid="$(cat "${PID_FILE}" 2>/dev/null || true)"
    st="$(cat "${START_FILE}" 2>/dev/null || true)"
    if is_my_uvicorn "${pid}" "${st}" 1; then
      echo "[democtl] 精确停止 FastAPI (PID=${pid})..."
      kill -TERM "${pid}" 2>/dev/null || true
      for i in $(seq 1 15); do
        if ! kill -0 "${pid}" 2>/dev/null; then break; fi
        sleep 0.3
      done
      if is_my_uvicorn "${pid}" "${st}" 1; then
        kill -KILL "${pid}" 2>/dev/null || true
      fi
    elif [[ -n "${pid}" ]]; then
      echo "[democtl] ERROR: PID=${pid} 身份或启动时间校验未通过，保留 PID 文件且拒绝停库" >&2
      return 1
    fi
    rm -f "${PID_FILE}" "${START_FILE}"
  fi
}

stop_pg() {
  if [[ -f "${PG_DATA}/PG_VERSION" ]] && "${PG_BIN}/pg_ctl" -D "${PG_DATA}" status >/dev/null 2>&1; then
    echo "[democtl] 停止用户态 PostgreSQL..."
    "${PG_BIN}/pg_ctl" -D "${PG_DATA}" -m fast -w stop
  fi
}

cmd="${1:-status}"
case "${cmd}" in
  start)
    start_pg
    start_app
    ;;
  stop)
    stop_app
    stop_pg
    ;;
  restart)
    stop_app
    start_pg
    start_app
    ;;
  status)
    echo "--- PostgreSQL ---"
    if [[ -f "${PG_DATA}/PG_VERSION" ]]; then
      "${PG_BIN}/pg_ctl" -D "${PG_DATA}" status || true
    else
      echo "未初始化"
    fi
    echo "--- FastAPI ---"
    if [[ -f "${PID_FILE}" ]] && is_my_uvicorn "$(cat "${PID_FILE}" 2>/dev/null || true)" "$(cat "${START_FILE}" 2>/dev/null || true)" 1; then
      ps -o pid,user,etime,rss,args -p "$(cat "${PID_FILE}")"
      if [[ -f "${KEY_FILE}" ]]; then
        echo "演示口令文件: ${KEY_FILE}（为防录屏泄露，请单独读取）"
        echo "访问入口: http://${HOST}:${PORT}/admin/"
      fi
    else
      echo "未运行"
    fi
    echo "--- GPU 核验（本人进程应无占用）---"
    nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv,noheader 2>/dev/null || true
    ;;
  health)
    DEMO_CHECK_HOST="${HOST}" DEMO_CHECK_PORT="${PORT}" \
      "${VENV_PY}" -c "import os, urllib.request; print(urllib.request.urlopen(f'http://{os.environ[\"DEMO_CHECK_HOST\"]}:{os.environ[\"DEMO_CHECK_PORT\"]}/api/health', timeout=3).read().decode())"
    ;;
  *)
    echo "用法: $0 {start|stop|restart|status|health}" >&2
    exit 1
    ;;
esac
