#!/bin/bash
# Harvey LAB on Daytona, OpenCode Go: the baseline on the 2 smoke tasks (a .docx memo, a .xlsx schedule).
cd /home/zhuominc/hermit-src/hermit-harvey
. /home/zhuominc/hermit-src/experiments/2026-12-16/harvey_lab/cloud_env.sh
export OPENCODE_API_KEY=$(tr -d '[:space:]' < ~/.opencode)
for v in OPENCODE_API_KEY DAYTONA_API_KEY OPENROUTER_API_KEY; do [ -n "${!v}" ] || { echo "$v is not set"; exit 2; }; done
X=/home/zhuominc/hermit-src/experiments/2026-12-16/harvey_lab; N=${1:-opencode-go-smoke}
echo "=== $(date '+%F %T') smoke $N (commit $(git rev-parse --short HEAD), dirty $(git status --porcelain | wc -l))"
.venv/bin/hermit eval --config examples/harvey/baseline_opencode_go.yaml --adapter none \
    data.test=splits/smoke.txt trainer.run_name=$N > $X/$N.log 2>&1
echo "smoke exit $?"; echo "=== $(date '+%F %T') done"
