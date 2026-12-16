#!/bin/bash
set -eu
umask 077
cd /data1/jgd/workplace/agent_scale_20261216
lite=/data1/jgd/workplace/agent_tools_20261216
export CUDA_VISIBLE_DEVICES="" OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2 TOKENIZERS_PARALLELISM=false
test -s app/darp_eval/exp3_multiscene/sql_build.json
if [ -s service.pid ] && test -r /proc/$(cat service.pid)/cmdline && grep -aq -- '--scale' /proc/$(cat service.pid)/cmdline; then
  echo "Already running PID $(cat service.pid)"
  exit 0
fi
nohup nice -n 5 "$lite/env/bin/python" -B -u app/darp_eval/exp3_multiscene/gpu04_service.py --scale </dev/null >>service.log 2>&1 &
echo "Starting PID $!"
