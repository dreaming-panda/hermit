#!/bin/bash
# AlgoTune SkillOpt smoke with OpenCode on the Go login: train (2 smoke tasks, 2 epochs), then the final skill's test.
cd /home/zhuominc/hermit-src/hermit-opencode
export OPENCODE_API_KEY=$(tr -d '[:space:]' < ~/.opencode) HERMIT_OPENCODE_BIN=$HOME/.cache/hermit/opencode-bin
N=smoke-opencode-go-skillopt-5; O="trainer.run_name=$N trainer.tree_dir=runs/trees/$N"; C=examples/algotune/skillopt/smoke_opencode_go.yaml; X=/home/zhuominc/hermit-src/experiments/2026-12-15/algotune_opencode_go_smoke
echo "=== $(date '+%F %T') train"; .venv/bin/hermit train --config $C $O > $X/train5.log 2>&1; echo "train exit $?"
echo "=== $(date '+%F %T') eval final"; .venv/bin/hermit eval --config $C --adapter final $O > $X/eval_final5.log 2>&1; echo "eval final exit $?"
echo "=== $(date '+%F %T') done"
