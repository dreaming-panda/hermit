#!/bin/bash
# WorkBuddy Bench code on Modal, OpenCode Go: the baseline on the 2 smoke tasks.
cd /home/zhuominc/hermit-src/hermit-workbuddy
. /home/zhuominc/hermit-src/experiments/2026-12-16/workbuddy_opencode_go_modal/modal_env.sh
export OPENCODE_API_KEY=$(tr -d '[:space:]' < ~/.opencode)
echo "=== $(date '+%F %T') smoke code (commit $(git rev-parse --short HEAD), uncommitted examples/workbuddy/)"
timeout 7200 .venv/bin/hermit eval --config examples/workbuddy/code/baseline_opencode_go.yaml --adapter none \
  data.test=splits/smoke.txt trainer.run_name=opencode-go-smoke2 > /home/zhuominc/hermit-src/experiments/2026-12-16/workbuddy_opencode_go_modal/smoke_code.log 2>&1
echo "exit $?"; echo "=== $(date '+%F %T') done"
