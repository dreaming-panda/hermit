#!/bin/bash
# Finish E15's evaluation on the second Go key (the first hit its weekly limit at 09:02): the final skill on the 69
# questions that failed, SkillOpt's S0 (the seed adapter, initial.md) and no skill on all 242. In parallel, close in time.
cd /home/zhuominc/hermit-src/hermit-livemath
export OPENCODE_API_KEY=$(tr -d "[:space:]" < ~/.opencode2)
X=/home/zhuominc/hermit-src/experiments/2026-12-17/livemath_evals; C=examples/livemath/skillopt/run_opencode_go_clean.yaml
ev() { echo "=== $(date '+%F %T') $1 start"; .venv/bin/hermit eval --config $C --adapter $2 trainer.run_name=$3 $4 > $X/$1.log 2>&1; echo "=== $(date '+%F %T') $1 exit $?"; }
ev final69 $X/final_adapter e15-final-rerun "data.test=$X/final_failed.txt" &
ev seed examples/livemath/utils/benchmark/seed_adapter e15-seed "" &
ev none none e15-none "" &
wait; echo "=== $(date '+%F %T') all done"
