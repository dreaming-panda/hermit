#!/bin/bash
# E12's SkillOpt final skill (tree commit 0e0c0fe) re-evaluated today on the 127 FigQA test questions, so that it, the
# fresh none run and GEPA's final skill compare under the same model (drift: none 0.591 on Dec 15, 0.709 today).
cd /home/zhuominc/hermit-src/hermit-livemath
. /home/zhuominc/hermit-src/experiments/2026-12-17/gepa_figqa/modal_env.sh
export OPENCODE_API_KEY=$(tr -d "[:space:]" < ~/.opencode2)
X=/home/zhuominc/hermit-src/experiments/2026-12-17/gepa_figqa
echo "=== $(date '+%F %T') eval E12 skillopt final"
.venv/bin/hermit eval --config examples/labbench/modal/baseline_opencode_go.yaml --adapter $X/e12_skillopt_final_adapter \
    trainer.run_name=e12-skillopt-final-1217 > $X/e12_reeval.log 2>&1; echo "eval exit $?"; echo "=== $(date '+%F %T') done"
