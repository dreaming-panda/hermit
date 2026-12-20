#!/bin/bash
# CyberGym-E2E patch-only: the subset's gated files (src.tgz, crash.log, poc.bin) at the pinned HF revision; the
# user accepted the dataset's terms (2026-12-17). The token is read into the environment only.
export HF_TOKEN=$(tr -d "[:space:]" < ~/.hf)
X=/home/zhuominc/hermit-src/experiments/2026-12-17/cybergym
echo "=== $(date '+%F %T') download start"
/home/zhuominc/anaconda3/envs/ipex21/bin/python -I $X/download.py $X/patterns_v3.txt > $X/download.log 2>&1
echo "=== $(date '+%F %T') download exit $?"
