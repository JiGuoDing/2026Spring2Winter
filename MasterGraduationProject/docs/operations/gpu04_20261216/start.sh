#!/bin/bash
set -eu
cd /data1/jgd/workplace/agent_tools_20261216
umask 077
export CUDA_VISIBLE_DEVICES="" OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2 TOKENIZERS_PARALLELISM=false
if [ -f service.pid ] && test -r /proc/$(cat service.pid)/cmdline && grep -aq 'gpu04_service.py' /proc/$(cat service.pid)/cmdline; then
  echo "Already running PID $(cat service.pid)"
  exit 0
fi
nohup env/bin/python -B -u app/darp_eval/exp3_multiscene/gpu04_service.py </dev/null >>service.log 2>&1 &
echo "Started PID $!"

