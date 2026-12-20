#!/bin/bash
# GEPA on LiveMath clean (E19), on par with E15's SkillOpt run (69/34/242, SkillOpt's initial skill, 900 s, 4 epochs):
# GEPA training (defaults), then GEPA's final skill on the 242 test questions. Second Go key (~/.opencode2).
# Afterwards, re-evaluate E15's SkillOpt final and none next to it (model drift: the runs are ~2 days apart).
cd /home/zhuominc/hermit-src/hermit-livemath
export OPENCODE_API_KEY=$(tr -d "[:space:]" < ~/.opencode2)
X=/home/zhuominc/hermit-src/experiments/2026-12-17/gepa_livemath; C=examples/livemath/gepa/run_opencode_go_clean.yaml
echo "=== $(date '+%F %T') train gepa (commit $(git rev-parse --short HEAD), dirty $(git status --porcelain | wc -l))"
for attempt in 1 2 3; do
  .venv/bin/hermit train --config $C >> $X/train.log 2>&1; rc=$?; echo "train attempt $attempt exit $rc"
  [ $rc -eq 0 ] && break; sleep 120
done
echo "=== $(date '+%F %T') eval final"
.venv/bin/hermit eval --config $C --adapter final > $X/eval_final.log 2>&1; echo "eval final exit $?"
echo "=== $(date '+%F %T') done"
