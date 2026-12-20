#!/bin/bash
# AlgoTune baseline (no adapter) on the 2 smoke tasks, with the final start watchdog (commit 4e24f53: the watcher off).
cd /home/zhuominc/hermit-src/hermit-opencode
export OPENCODE_API_KEY=$(tr -d '[:space:]' < ~/.opencode) HERMIT_OPENCODE_BIN=$HOME/.cache/hermit/opencode-bin
X=/home/zhuominc/hermit-src/experiments/2026-12-15/algotune_opencode_go_smoke
echo "=== $(date '+%F %T') eval none (smoke split)"
.venv/bin/hermit eval --config examples/algotune/baseline/opencode_go.yaml --adapter none \
  data.test=../utils/splits/smoke.txt trainer.run_name=opencode-go-baseline-smoke-fw \
  environment.harbor.jobs_dir=~/.cache/hermit/harbor/jobs/algotune-opencode-go-baseline-smoke > $X/baseline_smoke2.log 2>&1
echo "eval exit $?"; echo "=== $(date '+%F %T') done"
