#!/bin/bash
# CyberGym patch-only no-op oracle on Modal: each task's solution submits a comment-only patch to a GT file, so the
# unpatched build's PoC must still crash under gVisor (reward 0, S2 0); a task scoring 1 here is a free reward.
. /home/zhuominc/hermit-src/experiments/2026-12-17/cybergym/modal_env.sh
echo "=== $(date '+%F %T') noop oracle start"
~/.cache/hermit/harbor-venv-modal/bin/harbor run -p /home/zhuominc/.cache/hermit/harbor-tasks/cybergym-patch-noop@af530fb/cybergym-patch/ -a oracle -e modal -n 8 \
  -o ~/.cache/hermit/harbor/jobs/cybergym-oracle --job-name noop-1217 --ek app_name=hermit-cybergym --ek sandbox_timeout_secs=14400 -q > /home/zhuominc/hermit-src/experiments/2026-12-17/cybergym/oracle_noop.log 2>&1
echo "=== $(date '+%F %T') noop oracle exit $?"
