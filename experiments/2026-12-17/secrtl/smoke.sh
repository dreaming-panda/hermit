#!/bin/bash
# SecRTL-Bench agent smoke: the baseline (no adapter) on the two smoke tasks, second Go key.
cd /home/zhuominc/hermit-src/hermit-livemath
. /home/zhuominc/hermit-src/experiments/2026-12-17/secrtl/modal_env.sh
export OPENCODE_API_KEY=$(tr -d "[:space:]" < ~/.opencode2)
X=/home/zhuominc/hermit-src/experiments/2026-12-17/secrtl
echo "=== $(date '+%F %T') smoke (commit $(git rev-parse --short HEAD), dirty $(git status --porcelain | wc -l))"
.venv/bin/hermit eval --config examples/secrtl/baseline_opencode_go.yaml --adapter none \
  data.test=splits/smoke.txt trainer.run_name=opencode-go-smoke > $X/smoke.log 2>&1
echo "=== $(date '+%F %T') smoke exit $?"
