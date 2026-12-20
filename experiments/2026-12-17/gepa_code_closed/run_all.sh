#!/bin/bash
# GEPA on WorkBuddy Code with the agent network closed (E20), on par with E17's SkillOpt run (24/8/48, empty start,
# 4 epochs): GEPA training (defaults), then its final skill on the 48 test tasks (E17: none 0.767, SkillOpt 0.712).
# Second Go key.
cd /home/zhuominc/hermit-src/hermit-livemath
. /home/zhuominc/hermit-src/experiments/2026-12-17/gepa_code_closed/modal_env.sh
export OPENCODE_API_KEY=$(tr -d "[:space:]" < ~/.opencode2)
X=/home/zhuominc/hermit-src/experiments/2026-12-17/gepa_code_closed; C=examples/workbuddy/code_closed/gepa_opencode_go.yaml
echo "=== $(date '+%F %T') train gepa (commit $(git rev-parse --short HEAD), dirty $(git status --porcelain | wc -l))"
for attempt in 1 2 3; do
  .venv/bin/hermit train --config $C >> $X/train.log 2>&1; rc=$?; echo "train attempt $attempt exit $rc"
  [ $rc -eq 0 ] && break; sleep 120
done
echo "=== $(date '+%F %T') eval final"
.venv/bin/hermit eval --config $C --adapter final > $X/eval_final.log 2>&1; echo "eval final exit $?"
echo "=== $(date '+%F %T') done"
