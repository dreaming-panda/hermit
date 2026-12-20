#!/bin/bash
# hy4-flash actor smoke (2 LiveMath clean val questions, no adapter), second Go key: does the actor work under OpenCode?
cd /home/zhuominc/hermit-src/hermit-livemath
export OPENCODE_API_KEY=$(tr -d "[:space:]" < ~/.opencode2)
X=/home/zhuominc/hermit-src/experiments/2026-12-17/hy4
echo "=== $(date '+%F %T') smoke"
.venv/bin/hermit eval --config examples/livemath/skillopt/run_opencode_go_clean.yaml --adapter none \
  agent.model.name=hy4-flash agent.model.effort=high agent.concurrency=2 trainer.run_name=hy4-smoke data.test=$X/smoke2.txt > $X/smoke.log 2>&1
echo "=== $(date '+%F %T') smoke exit $?"
