#!/bin/bash
# LiveMath, OpenCode Go: the 900 s pilot, no adapter, on the first 25 test questions, 4 sessions at once, no retry.
cd /home/zhuominc/hermit-src/hermit-livemath
export OPENCODE_API_KEY=$(tr -d '[:space:]' < ~/.opencode)
X=/home/zhuominc/hermit-src/experiments/2026-12-16/livemath_opencode_go; N=opencode-go-pilot900
echo "=== $(date '+%F %T') pilot $N (commit $(git rev-parse --short HEAD), dirty $(git status --porcelain | wc -l))"
.venv/bin/hermit eval --config examples/livemath/baseline/opencode_go.yaml --adapter none \
    data.test=../utils/benchmark/splits/pilot_test.txt trainer.run_name=$N \
    agent.opencode.timeout_s=900 agent.concurrency=4 > $X/$N.log 2>&1
echo "pilot exit $?"; echo "=== $(date '+%F %T') done"
