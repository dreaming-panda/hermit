#!/bin/bash
# WorkBuddy Security on Modal, OpenCode Go (E13): SkillOpt training (15 / 5 / 31 (stratified by category), 4 epochs), then the final skill's test.
cd /home/zhuominc/hermit-src/hermit-workbuddy
. /home/zhuominc/hermit-src/experiments/2026-12-16/workbuddy_opencode_go_modal/modal_env.sh
export OPENCODE_API_KEY=$(tr -d '[:space:]' < ~/.opencode)
C=examples/workbuddy/security/skillopt_opencode_go.yaml; X=/home/zhuominc/hermit-src/experiments/2026-12-16/workbuddy_opencode_go_modal
for attempt in 1 2 3; do
  echo "=== $(date '+%F %T') train attempt $attempt (commit $(git rev-parse --short HEAD))"
  .venv/bin/hermit train --config $C >> $X/sec_train.log 2>&1; rc=$?; echo "train exit $rc"
  [ $rc -eq 0 ] && break; sleep 120
done
[ $rc -eq 0 ] || { echo "=== $(date '+%F %T') train failed $attempt times: no eval"; exit 1; }
echo "=== $(date '+%F %T') eval final"; .venv/bin/hermit eval --config $C --adapter final > $X/sec_eval_final.log 2>&1; echo "eval final exit $?"
echo "=== $(date '+%F %T') done"
