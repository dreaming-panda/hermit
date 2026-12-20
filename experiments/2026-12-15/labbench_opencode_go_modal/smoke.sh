#!/bin/bash
# LAB-Bench FigQA on Modal, OpenCode Go: the baseline on the 2 smoke questions.
cd /home/zhuominc/hermit-src/hermit-modal
. /home/zhuominc/hermit-src/experiments/2026-12-15/labbench_opencode_go_modal/modal_env.sh
export OPENCODE_API_KEY=$(tr -d '[:space:]' < ~/.opencode)
echo "=== $(date '+%F %T') smoke (commit $(git rev-parse --short HEAD), uncommitted modal/)"
timeout 3600 .venv/bin/hermit eval --config examples/labbench/modal/baseline_opencode_go.yaml --adapter none \
  data.test=splits/smoke.txt trainer.run_name=modal-opencode-go-smoke2
echo "exit $?"; echo "=== $(date '+%F %T') done"
