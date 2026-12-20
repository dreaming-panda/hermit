#!/bin/bash
# LAB-Bench FigQA on Modal, OpenCode Go (E12): SkillOpt training (36 / 18 / 127, 4 epochs), then the final skill's test.
cd /home/zhuominc/hermit-src/hermit-modal
. /home/zhuominc/hermit-src/experiments/2026-12-15/labbench_opencode_go_modal/modal_env.sh
export OPENCODE_API_KEY=$(tr -d '[:space:]' < ~/.opencode)
C=examples/labbench/modal/skillopt_opencode_go.yaml; X=/home/zhuominc/hermit-src/experiments/2026-12-15/labbench_opencode_go_modal
# hermit train resumes; a start the host held back (the strict sandbox probe timed out: namespace setup stalled for
# minutes under the host's container churn, 2026-12-15 22:20) is tried again, 3 times at most
for attempt in 1 2 3; do
  echo "=== $(date '+%F %T') train attempt $attempt (commit $(git rev-parse --short HEAD))"
  .venv/bin/hermit train --config $C >> $X/train.log 2>&1; rc=$?; echo "train exit $rc"
  [ $rc -eq 0 ] && break; sleep 120
done
[ $rc -eq 0 ] || { echo "=== $(date '+%F %T') train failed $attempt times: no eval"; exit 1; }
echo "=== $(date '+%F %T') eval final"; .venv/bin/hermit eval --config $C --adapter final > $X/eval_final.log 2>&1; echo "eval final exit $?"
echo "=== $(date '+%F %T') done"
