#!/bin/bash
# SecRTL-Bench oracle pass on Modal: Harbor's oracle agent replays each task's reference repair (no model call), so
# every task's grader is checked end to end; tasks that do not score 1.0 are to be dropped before training.
. /home/zhuominc/hermit-src/experiments/2026-12-17/secrtl/modal_env.sh
X=/home/zhuominc/hermit-src/experiments/2026-12-17/secrtl
echo "=== $(date '+%F %T') oracle start"
~/.cache/hermit/harbor-venv-modal/bin/harbor run -p ~/.cache/hermit/harbor-tasks/secrtl@e6d6ab1/secrtl -a oracle -e modal -n 16 \
  -o ~/.cache/hermit/harbor/jobs/secrtl-oracle --job-name oracle-1217c --ek app_name=hermit-secrtl --ek sandbox_timeout_secs=3600 -q > $X/oracle.log 2>&1
echo "=== $(date '+%F %T') oracle exit $?"
