#!/bin/bash
# LiveMath clean set (option B: 345 shortcut-free questions, 69/34/242), OpenCode Go, 900 s, no retry:
# SkillOpt training, then the final skill, S_0 (root) and no skill on the 242 test questions.
cd /home/zhuominc/hermit-src/hermit-livemath
export OPENCODE_API_KEY=$(tr -d '[:space:]' < ~/.opencode)
X=/home/zhuominc/hermit-src/experiments/2026-12-16/livemath_opencode_go; C=examples/livemath/skillopt/run_opencode_go_clean.yaml
echo "=== $(date '+%F %T') train (commit $(git rev-parse --short HEAD), dirty $(git status --porcelain | wc -l))"
for attempt in 1 2 3; do
  .venv/bin/hermit train --config $C >> $X/clean_train.log 2>&1; rc=$?; echo "train attempt $attempt exit $rc"
  [ $rc -eq 0 ] && break; sleep 120
done
for a in final root none; do
  echo "=== $(date '+%F %T') eval $a"
  .venv/bin/hermit eval --config $C --adapter $a > $X/clean_eval_$a.log 2>&1; echo "eval $a exit $?"
done
echo "=== $(date '+%F %T') done"
