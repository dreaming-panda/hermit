#!/bin/bash
# WorkBuddy Code on Modal, OpenCode Go (E13): no adapter on the 48 test tasks.
cd /home/zhuominc/hermit-src/hermit-workbuddy
. /home/zhuominc/hermit-src/experiments/2026-12-16/workbuddy_opencode_go_modal/modal_env.sh
export OPENCODE_API_KEY=$(tr -d '[:space:]' < ~/.opencode)
X=/home/zhuominc/hermit-src/experiments/2026-12-16/workbuddy_opencode_go_modal
echo "=== $(date '+%F %T') eval none (commit $(git rev-parse --short HEAD))"
.venv/bin/hermit eval --config examples/workbuddy/code/baseline_opencode_go.yaml --adapter none > $X/code_eval_none.log 2>&1
echo "eval none exit $?"; echo "=== $(date '+%F %T') done"
