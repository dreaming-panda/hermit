#!/bin/bash
# PatchBench pilot (user: pilots only, lightweight): the baseline (no adapter, DeepSeek-V4.1-Flash 12-14 actor) on 4 val
# tasks whose reference patch passed the Modal oracle (four projects), 4 at a time; second Go key.
cd /home/zhuominc/hermit-src/hermit-livemath
. /home/zhuominc/hermit-src/experiments/2026-12-17/patchbench/modal_env.sh
export OPENCODE_API_KEY=$(tr -d "[:space:]" < ~/.opencode2)
X=/home/zhuominc/hermit-src/experiments/2026-12-17/patchbench
echo "=== $(date '+%F %T') pilot (commit $(git rev-parse --short HEAD), dirty $(git status --porcelain | wc -l))"
.venv/bin/hermit eval --config examples/patchbench/baseline_opencode_go.yaml --adapter none \
  data.test=$X/pilot_val4.txt agent.concurrency=4 trainer.run_name=opencode-go-pilot > $X/pilot.log 2>&1
echo "=== $(date '+%F %T') pilot exit $?"
