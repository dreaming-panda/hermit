#!/bin/bash
# GEPA smokes: one epoch over a 2-4 task training split, 2 validation tasks, for FigQA (Modal), WorkBuddy Code with the
# agent network closed (Modal), and LiveMath clean (bubblewrap). Each in the background; logs here.
cd /home/zhuominc/hermit-src/hermit-livemath
export OPENCODE_API_KEY=$(tr -d '[:space:]' < ~/.opencode)
. /home/zhuominc/hermit-src/experiments/2026-12-16/gepa/modal_env.sh
X=/home/zhuominc/hermit-src/experiments/2026-12-16/gepa
O="trainer.run_name=gepa-smoke trainer.tree_dir=runs/trees/gepa-smoke trainer.epochs=1"
run() { echo "=== $(date '+%F %T') $1 start"; .venv/bin/hermit train --config $2 $3 $O > $X/smoke_$1.log 2>&1; echo "=== $(date '+%F %T') $1 exit $?"; }
run figqa examples/labbench/modal/gepa_opencode_go.yaml "data.train=splits/smoke.txt data.val=splits/smoke.txt" &
run code examples/workbuddy/code_closed/gepa_opencode_go.yaml "data.train=splits/smoke.txt data.val=splits/smoke.txt" &
run livemath examples/livemath/gepa/run_opencode_go_clean.yaml "data.train=../utils/benchmark/clean/splits/smoke_train.txt data.val=../utils/benchmark/clean/splits/smoke_val.txt" &
wait; echo "=== $(date '+%F %T') all done"
