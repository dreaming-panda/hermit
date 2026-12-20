#!/bin/bash
# GEPA on LAB-Bench FigQA (E18), on par with E12's SkillOpt run: a fresh no-skill run on the 127 test questions (model
# drift check vs E12's 0.591), GEPA training (defaults, 4 epochs, 36/18), then GEPA's final skill on the 127.
cd /home/zhuominc/hermit-src/hermit-livemath
. /home/zhuominc/hermit-src/experiments/2026-12-17/gepa_figqa/modal_env.sh
export OPENCODE_API_KEY=$(tr -d "[:space:]" < ~/.opencode2)   # the second Go key (user: use it first)
X=/home/zhuominc/hermit-src/experiments/2026-12-17/gepa_figqa; E=examples/labbench/modal
echo "=== $(date '+%F %T') eval none (commit $(git rev-parse --short HEAD), dirty $(git status --porcelain | wc -l))"
.venv/bin/hermit eval --config $E/baseline_opencode_go.yaml --adapter none trainer.run_name=opencode-go-baseline-1217b > $X/eval_none.log 2>&1; echo "eval none exit $?"
echo "=== $(date '+%F %T') train gepa"
for attempt in 1 2 3; do
  .venv/bin/hermit train --config $E/gepa_opencode_go.yaml >> $X/train.log 2>&1; rc=$?; echo "train attempt $attempt exit $rc"
  [ $rc -eq 0 ] && break; sleep 120
done
echo "=== $(date '+%F %T') eval final"
.venv/bin/hermit eval --config $E/gepa_opencode_go.yaml --adapter final > $X/eval_final.log 2>&1; echo "eval final exit $?"
echo "=== $(date '+%F %T') done"
