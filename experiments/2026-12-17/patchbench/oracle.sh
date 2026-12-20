#!/bin/bash
# PatchBench subset (85 tasks) oracle on Modal: Harbor's oracle agent applies each task's reference patch (no model),
# graded in a separate fresh verifier container with unprivileged stages; tasks not scoring 1.0 are dropped before
# the pilot (user, 2026-12-17: pilots only for now).
. /home/zhuominc/hermit-src/experiments/2026-12-17/patchbench/modal_env.sh
X=/home/zhuominc/hermit-src/experiments/2026-12-17/patchbench
echo "=== $(date '+%F %T') oracle start"
~/.cache/hermit/harbor-venv-modal/bin/harbor run -p ~/.cache/hermit/harbor-tasks/patchbench-subset@1.0/patchbench-subset -a oracle -e modal -n 8 \
  -o ~/.cache/hermit/harbor/jobs/patchbench-oracle --job-name oracle-1217 --ek app_name=hermit-patchbench --ek sandbox_timeout_secs=60000 -q -y > $X/oracle.log 2>&1
echo "=== $(date '+%F %T') oracle exit $?"
