#!/bin/bash
# Waits for the training run's driver (run_all.sh: train, then eval final) to exit, then runs the baseline.
X=/home/zhuominc/hermit-src/experiments/2026-12-15/algotune_opencode_go_full
while kill -0 1242091 2>/dev/null; do sleep 60; done
cd $X && ./baseline.sh
