#!/bin/bash
# WorkBuddy Security on Modal, OpenCode Go (E13): no adapter on the 31 test tasks.
cd /home/zhuominc/hermit-src/hermit-workbuddy
. /home/zhuominc/hermit-src/experiments/2026-12-16/workbuddy_opencode_go_modal/modal_env.sh
export OPENCODE_API_KEY=$(tr -d '[:space:]' < ~/.opencode)
X=/home/zhuominc/hermit-src/experiments/2026-12-16/workbuddy_opencode_go_modal
echo "=== $(date '+%F %T') eval none (commit $(git rev-parse --short HEAD))"
.venv/bin/hermit eval --config examples/workbuddy/security/baseline_opencode_go.yaml --adapter none > $X/sec_eval_none.log 2>&1
echo "eval none exit $?"; echo "=== $(date '+%F %T') done"
