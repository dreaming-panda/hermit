#!/bin/bash
# SecRTL-Bench pilot (user, 2026-12-17: "only do pilot now, later the full run"): the baseline (no adapter) on the
# 10 validation tasks, hardened tasks (separate verifier), second Go key; time, score level and failure modes.
cd /home/zhuominc/hermit-src/hermit-livemath
. /home/zhuominc/hermit-src/experiments/2026-12-17/secrtl/modal_env.sh
export OPENCODE_API_KEY=$(tr -d "[:space:]" < ~/.opencode2)
X=/home/zhuominc/hermit-src/experiments/2026-12-17/secrtl
echo "=== $(date '+%F %T') pilot (commit $(git rev-parse --short HEAD), dirty $(git status --porcelain | wc -l))"
.venv/bin/hermit eval --config examples/secrtl/baseline_opencode_go.yaml --adapter none \
  data.test=splits/val.txt trainer.run_name=opencode-go-pilot > $X/pilot.log 2>&1
echo "=== $(date '+%F %T') pilot exit $?"
