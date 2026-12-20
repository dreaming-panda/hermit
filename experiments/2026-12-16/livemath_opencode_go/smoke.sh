#!/bin/bash
# LiveMath, OpenCode Go: the baseline on the 2 smoke test questions.
cd /home/zhuominc/hermit-src/hermit-livemath
export OPENCODE_API_KEY=$(tr -d '[:space:]' < ~/.opencode)
X=/home/zhuominc/hermit-src/experiments/2026-12-16/livemath_opencode_go; N=${1:-opencode-go-smoke}
echo "=== $(date '+%F %T') smoke $N (commit $(git rev-parse --short HEAD), dirty $(git status --porcelain | wc -l))"
.venv/bin/hermit eval --config examples/livemath/baseline/opencode_go.yaml --adapter none \
    data.test=../utils/benchmark/splits/${2:-smoke_test}.txt trainer.run_name=$N > $X/$N.log 2>&1
echo "smoke exit $?"; echo "=== $(date '+%F %T') done"
