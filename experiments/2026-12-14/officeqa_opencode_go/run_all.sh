#!/bin/bash
# OfficeQA with OpenCode on the Go login: train, the trained skill's test, then the two baselines (initial skill, none).
# Logs in this folder; the run's records under examples/officeqa/opencode_go/runs/opencode-go-run/ of the worktree.
set -u
cd /home/zhuominc/hermit-src/hermit-opencode
export OPENCODE_API_KEY=$(tr -d '[:space:]' < ~/.opencode)
H=.venv/bin/hermit; C=examples/officeqa/opencode_go/run.yaml; X=/home/zhuominc/hermit-src/experiments/2026-12-14/officeqa_opencode_go
stage() { echo "=== $(date '+%F %T') $1"; }
stage "train"
$H train --config $C > $X/train.log 2>&1; echo "train exit $?" ; stage "eval final"
$H eval --config $C --adapter final > $X/eval_final.log 2>&1; echo "eval final exit $?"; stage "eval initial skill"
$H eval --config $C --adapter ../utils/benchmark/seed_adapter > $X/eval_seed.log 2>&1; echo "eval seed exit $?"; stage "eval none"
$H eval --config $C --adapter none > $X/eval_none.log 2>&1; echo "eval none exit $?"; stage "done"
