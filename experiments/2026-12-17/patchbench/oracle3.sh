#!/bin/bash
# PatchBench: the replacement pick open62541-20062 (same base/transplant commit as the offline-hanging 20061/21464).
. /home/zhuominc/hermit-src/experiments/2026-12-17/patchbench/modal_env.sh
echo "=== $(date '+%F %T') oracle3 start"
~/.cache/hermit/harbor-venv-modal/bin/harbor run -p /home/zhuominc/.cache/hermit/harbor-tasks/patchbench-subset@1.0/patchbench-subset -a oracle -e modal -n 1 -i open62541-20062 \
  -o ~/.cache/hermit/harbor/jobs/patchbench-oracle --job-name oracle-1219 --ek app_name=hermit-patchbench --ek sandbox_timeout_secs=36000 -q -y > /home/zhuominc/hermit-src/experiments/2026-12-17/patchbench/oracle3.log 2>&1
echo "=== $(date '+%F %T') oracle3 exit $?"
