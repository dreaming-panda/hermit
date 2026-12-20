#!/bin/bash
# AlgoTune baseline: no adapter on the 108 test tasks, 6 at a time, after the training run and its final test (its own jobs dir).
cd /home/zhuominc/hermit-src/hermit-opencode
export OPENCODE_API_KEY=$(tr -d '[:space:]' < ~/.opencode) HERMIT_OPENCODE_BIN=$HOME/.cache/hermit/opencode-bin
X=/home/zhuominc/hermit-src/experiments/2026-12-15/algotune_opencode_go_full
echo "=== $(date '+%F %T') eval none (commit $(git rev-parse --short HEAD))"
.venv/bin/hermit eval --config examples/algotune/baseline/opencode_go.yaml --adapter none \
  environment.harbor.jobs_dir=~/.cache/hermit/harbor/jobs/algotune-opencode-go-baseline > $X/eval_none.log 2>&1
echo "eval none exit $?"; echo "=== $(date '+%F %T') done"
