#!/bin/bash
# AlgoTune full SkillOpt run with OpenCode on the Go login (31 / 15 / 108 tasks, 4 epochs), then the final skill's test.
cd /home/zhuominc/hermit-src/hermit-opencode
export OPENCODE_API_KEY=$(tr -d '[:space:]' < ~/.opencode) HERMIT_OPENCODE_BIN=$HOME/.cache/hermit/opencode-bin
C=examples/algotune/skillopt/run_opencode_go.yaml; X=/home/zhuominc/hermit-src/experiments/2026-12-15/algotune_opencode_go_full
echo "=== $(date '+%F %T') train (commit $(git rev-parse --short HEAD))"; .venv/bin/hermit train --config $C > $X/train.log 2>&1; echo "train exit $?"
echo "=== $(date '+%F %T') eval final"; .venv/bin/hermit eval --config $C --adapter final > $X/eval_final.log 2>&1; echo "eval final exit $?"
echo "=== $(date '+%F %T') done"
