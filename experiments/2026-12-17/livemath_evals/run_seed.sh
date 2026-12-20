#!/bin/bash
cd /home/zhuominc/hermit-src/hermit-livemath
export OPENCODE_API_KEY=$(tr -d "[:space:]" < ~/.opencode2)
X=/home/zhuominc/hermit-src/experiments/2026-12-17/livemath_evals
echo "=== $(date '+%F %T') seed start (absolute path)"
.venv/bin/hermit eval --config examples/livemath/skillopt/run_opencode_go_clean.yaml \
    --adapter /home/zhuominc/hermit-src/hermit-livemath/examples/livemath/utils/benchmark/seed_adapter trainer.run_name=e15-seed > $X/seed.log 2>&1
rc=$?; echo "=== $(date '+%F %T') seed exit $rc"
