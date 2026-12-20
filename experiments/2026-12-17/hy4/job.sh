#!/bin/bash
# One hy4-flash-actor job (E23): $1 = name, $2 = kind (none|train), $3 = config, $4 = run name. Actor hy4-flash (effort
# high: its only reasoning-on level), learner as in the config (OpenCode, deepseek-v4.1-flash = Go's 12-14 snapshot),
# 6 agent sessions at a time; second Go key. A train job trains (3 attempts) then evaluates its final skill on test.
cd /home/zhuominc/hermit-src/hermit-livemath
. /home/zhuominc/hermit-src/experiments/2026-12-17/hy4/modal_env.sh
export OPENCODE_API_KEY=$(tr -d "[:space:]" < ~/.opencode2)
X=/home/zhuominc/hermit-src/experiments/2026-12-17/hy4
O="agent.model.name=hy4-flash agent.model.effort=high agent.concurrency=6 trainer.run_name=$4"
echo "=== $(date '+%F %T') $1 start (commit $(git rev-parse --short HEAD), dirty $(git status --porcelain | wc -l))"
if [ "$2" = none ]; then
  .venv/bin/hermit eval --config $3 --adapter none $O > $X/$1.log 2>&1; echo "=== $(date '+%F %T') $1 eval none exit $?"
else
  for a in 1 2 3; do .venv/bin/hermit train --config $3 $O >> $X/$1.train.log 2>&1; rc=$?; echo "$1 train attempt $a exit $rc"; [ $rc -eq 0 ] && break; sleep 120; done
  .venv/bin/hermit eval --config $3 --adapter final $O > $X/$1.eval.log 2>&1; echo "=== $(date '+%F %T') $1 eval final exit $?"
fi
