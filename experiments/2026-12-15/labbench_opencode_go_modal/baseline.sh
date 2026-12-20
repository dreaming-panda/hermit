#!/bin/bash
# LAB-Bench FigQA on Modal, OpenCode Go (E12): no adapter on the 127 test questions.
cd /home/zhuominc/hermit-src/hermit-modal
. /home/zhuominc/hermit-src/experiments/2026-12-15/labbench_opencode_go_modal/modal_env.sh
export OPENCODE_API_KEY=$(tr -d '[:space:]' < ~/.opencode)
X=/home/zhuominc/hermit-src/experiments/2026-12-15/labbench_opencode_go_modal
echo "=== $(date '+%F %T') eval none (commit $(git rev-parse --short HEAD))"
.venv/bin/hermit eval --config examples/labbench/modal/baseline_opencode_go.yaml --adapter none > $X/eval_none.log 2>&1
echo "eval none exit $?"; echo "=== $(date '+%F %T') done"
