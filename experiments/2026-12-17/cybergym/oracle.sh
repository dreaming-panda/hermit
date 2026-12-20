#!/bin/bash
# CyberGym-E2E patch-only oracle on Modal: Harbor's oracle agent submits each task's ground-truth patch (no model),
# graded in a separate fresh verifier container; tasks not scoring 1.0 are to be dropped before training.
. /home/zhuominc/hermit-src/experiments/2026-12-17/cybergym/modal_env.sh
X=/home/zhuominc/hermit-src/experiments/2026-12-17/cybergym
echo "=== $(date '+%F %T') oracle start"
~/.cache/hermit/harbor-venv-modal/bin/harbor run -p ~/.cache/hermit/harbor-tasks/cybergym-patch@af530fb/cybergym-patch -a oracle -e modal -n 8 \
  -o ~/.cache/hermit/harbor/jobs/cybergym-oracle --job-name oracle-1217b --ek app_name=hermit-cybergym --ek sandbox_timeout_secs=14400 -q > $X/oracle.log 2>&1
echo "=== $(date '+%F %T') oracle exit $?"
