#!/bin/bash
# Daytona migration smoke (user, 2026-12-18: move new experiments off Modal unless they must block internet): SecRTL's
# strictest setup on Daytona (agent allowlist = model only; separate verifier, no network), 1 task, baseline, new key.
cd /home/zhuominc/hermit-src/hermit-livemath
export DAYTONA_API_KEY=$(tr -d "[:space:]" < ~/.dtn)
export OPENCODE_API_KEY=$(tr -d "[:space:]" < ~/.opencode2)
X=/home/zhuominc/hermit-src/experiments/2026-12-18/daytona
echo "=== $(date '+%F %T') smoke"
.venv/bin/hermit eval --config examples/secrtl/baseline_opencode_go.yaml --adapter none environment.harbor.benchmark=benchmark_daytona.yaml \
  data.test=$X/smoke1.txt trainer.run_name=daytona-smoke > $X/smoke.log 2>&1
echo "=== $(date '+%F %T') smoke exit $?"
