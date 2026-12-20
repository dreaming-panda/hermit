#!/bin/bash
# WorkBuddy Code, agent network closed (E17): the no-skill baseline on the 48 test tasks, then SkillOpt training (the
# paper's settings, as E13), then the final skill on the same 48. OpenCode 2.2.6 + DeepSeek V4.1 Flash on OpenCode Go,
# Modal sandboxes.
cd /home/zhuominc/hermit-src/hermit-livemath
. /home/zhuominc/hermit-src/experiments/2026-12-17/workbuddy_code_closed/modal_env.sh
export OPENCODE_API_KEY=$(tr -d '[:space:]' < ~/.opencode)
X=/home/zhuominc/hermit-src/experiments/2026-12-17/workbuddy_code_closed; E=examples/workbuddy/code_closed
echo "=== $(date '+%F %T') eval none (commit $(git rev-parse --short HEAD), dirty $(git status --porcelain | wc -l))"
.venv/bin/hermit eval --config $E/baseline_opencode_go.yaml --adapter none > $X/eval_none.log 2>&1; echo "eval none exit $?"
echo "=== $(date '+%F %T') train skillopt"
for attempt in 1 2 3; do
  .venv/bin/hermit train --config $E/skillopt_opencode_go.yaml >> $X/train.log 2>&1; rc=$?; echo "train attempt $attempt exit $rc"
  [ $rc -eq 0 ] && break; sleep 120
done
echo "=== $(date '+%F %T') eval final"
.venv/bin/hermit eval --config $E/skillopt_opencode_go.yaml --adapter final > $X/eval_final.log 2>&1; echo "eval final exit $?"
echo "=== $(date '+%F %T') done"
