#!/bin/bash
# GEPA on WorkBuddy Security (E21), on par with E13's SkillOpt run (15/5/31, empty start, 4 epochs, the release's
# verifiers): starts once no LiveMath E15 eval runs, to spare the second Go key; then GEPA training
# (defaults), then its final skill on the 31 test tasks (E13: none 0.797, SkillOpt 0.905, mostly grader-specific).
until [ -f /home/zhuominc/hermit-src/hermit-livemath/examples/livemath/skillopt/runs/e15-seed/eval/seed_adapter/summary.json ] && [ -f /home/zhuominc/hermit-src/hermit-livemath/examples/livemath/skillopt/runs/e15-none/eval/none/summary.json ]; do sleep 60; done   # LiveMath E15 evals first: wait on their summaries (a process pattern matched its own launcher)
cd /home/zhuominc/hermit-src/hermit-livemath
. /home/zhuominc/hermit-src/experiments/2026-12-17/gepa_security/modal_env.sh
export OPENCODE_API_KEY=$(tr -d "[:space:]" < ~/.opencode2)
X=/home/zhuominc/hermit-src/experiments/2026-12-17/gepa_security; C=examples/workbuddy/security/gepa_opencode_go.yaml
echo "=== $(date '+%F %T') train gepa (commit $(git rev-parse --short HEAD), dirty $(git status --porcelain | wc -l))"
for attempt in 1 2 3; do
  .venv/bin/hermit train --config $C >> $X/train.log 2>&1; rc=$?; echo "train attempt $attempt exit $rc"
  [ $rc -eq 0 ] && break; sleep 120
done
echo "=== $(date '+%F %T') eval final"
.venv/bin/hermit eval --config $C --adapter final > $X/eval_final.log 2>&1; echo "eval final exit $?"
echo "=== $(date '+%F %T') done"
