#!/bin/bash
# WorkBuddy after the review's fixes: Code with an adapter deployed (LAB-Bench's prompt-only root: its files in /workspace),
# Security on the compose (Docker-in-Docker) task and a node:20-slim image.
cd /home/zhuominc/hermit-src/hermit-workbuddy
. /home/zhuominc/hermit-src/experiments/2026-12-16/workbuddy_opencode_go_modal/modal_env.sh
export OPENCODE_API_KEY=$(tr -d '[:space:]' < ~/.opencode)
echo "=== $(date '+%F %T') review smoke (uncommitted fixes on $(git rev-parse --short HEAD))"
.venv/bin/hermit eval --config examples/workbuddy/code/baseline_opencode_go.yaml --adapter /home/zhuominc/hermit-src/hermit-modal/examples/labbench/modal/runs/trees/modal-opencode-go-skillopt \
  data.test=/home/zhuominc/hermit-src/experiments/2026-12-16/workbuddy_opencode_go_modal/review_smoke_code.txt trainer.run_name=review-smoke-adapter > /home/zhuominc/hermit-src/experiments/2026-12-16/workbuddy_opencode_go_modal/review_smoke_code.log 2>&1 &
.venv/bin/hermit eval --config examples/workbuddy/security/baseline_opencode_go.yaml --adapter none \
  data.test=/home/zhuominc/hermit-src/experiments/2026-12-16/workbuddy_opencode_go_modal/review_smoke_security.txt trainer.run_name=review-smoke > /home/zhuominc/hermit-src/experiments/2026-12-16/workbuddy_opencode_go_modal/review_smoke_security.log 2>&1 &
wait; echo "=== $(date '+%F %T') done"
