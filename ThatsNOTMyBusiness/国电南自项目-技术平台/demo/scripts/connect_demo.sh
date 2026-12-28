#!/usr/bin/env bash
set -euo pipefail

# 一键建立到 gpu04 多租户演示原型的 SSH 加密隧道（macOS / Linux）。
# 用法：
#   bash demo/scripts/connect_demo.sh                 # 默认建隧道，不打印口令
#   bash demo/scripts/connect_demo.sh --show-key      # 建隧道并在终端显示口令
#   LOCAL_PORT=18091 bash demo/scripts/connect_demo.sh

LOCAL_PORT="${LOCAL_PORT:-18090}"
REMOTE_PORT="${REMOTE_PORT:-18090}"
HOST_ALIAS="${HOST_ALIAS:-gpu04}"
JUMP_TARGET="${JUMP_TARGET:-jiguoding@114.212.10.38}"
REMOTE_TARGET="${REMOTE_TARGET:-jgd@10.0.0.15}"
REMOTE_DEMO_DIR="${REMOTE_DEMO_DIR:-/data1/jgd/tenant-platform-demo}"
SHOW_KEY=0

if [[ "${1:-}" == "--show-key" ]]; then
  SHOW_KEY=1
fi

SSH_OPTS=(-o ServerAliveInterval=30 -o ServerAliveCountMax=3)
if [[ -f "${HOME}/.ssh/config" ]] && grep -Eq "^[[:space:]]*Host[[:space:]].*\\b${HOST_ALIAS}\\b" "${HOME}/.ssh/config"; then
  SSH_TARGET=("${HOST_ALIAS}")
  echo "[connect] 使用本地 SSH 别名: ${HOST_ALIAS}"
else
  SSH_TARGET=(-J "${JUMP_TARGET}" "${REMOTE_TARGET}")
  echo "[connect] 未检测到 SSH 别名 ${HOST_ALIAS}，改用跳板机直连: ${JUMP_TARGET} -> ${REMOTE_TARGET}"
fi

echo "[connect] 检查 gpu04 演示服务健康状态..."
if ! ssh "${SSH_OPTS[@]}" "${SSH_TARGET[@]}" "bash ${REMOTE_DEMO_DIR}/scripts/democtl.sh health" 2>/dev/null | grep -q '"ok"[[:space:]]*:[[:space:]]*true'; then
  echo "[connect] 远端服务未就绪，正在尝试启动..."
  ssh "${SSH_OPTS[@]}" "${SSH_TARGET[@]}" "bash ${REMOTE_DEMO_DIR}/scripts/democtl.sh start"
fi

if [[ "${SHOW_KEY}" == "1" ]]; then
  KEY_VAL="$(ssh "${SSH_OPTS[@]}" "${SSH_TARGET[@]}" "cat ${REMOTE_DEMO_DIR}/run/demo_access.key")"
  echo "[connect] 演示口令: ${KEY_VAL}"
else
  echo "[connect] 提示：加 --show-key 可在终端显示演示口令。"
fi

echo ""
echo "=========================================================="
echo "  隧道建立中，请在浏览器打开: http://127.0.0.1:${LOCAL_PORT}/admin/"
echo "  保持本窗口开启；演示完毕按 Ctrl+C 即可关闭隧道。"
echo "=========================================================="
echo ""

exec ssh -N -o ExitOnForwardFailure=yes "${SSH_OPTS[@]}" -L "127.0.0.1:${LOCAL_PORT}:127.0.0.1:${REMOTE_PORT}" "${SSH_TARGET[@]}"
