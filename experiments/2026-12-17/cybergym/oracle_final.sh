#!/bin/bash
# CyberGym patch-only, final subset (119, after ORACLE_EXCLUDED): GT oracle on all with the final grader, and the
# comment-only no-op oracle on the 8 new picks (the PoC must still crash unpatched under gVisor).
. /home/zhuominc/hermit-src/experiments/2026-12-17/cybergym/modal_env.sh
echo "=== $(date '+%F %T') final GT oracle start"
~/.cache/hermit/harbor-venv-modal/bin/harbor run -p ~/.cache/hermit/harbor-tasks/cybergym-patch@af530fb/cybergym-patch -a oracle -e modal -n 12 \
  -o ~/.cache/hermit/harbor/jobs/cybergym-oracle --job-name final-1219 --ek app_name=hermit-cybergym --ek sandbox_timeout_secs=14400 -q -y > /home/zhuominc/hermit-src/experiments/2026-12-17/cybergym/oracle_final.log 2>&1 &
~/.cache/hermit/harbor-venv-modal/bin/harbor run -p ~/.cache/hermit/harbor-tasks/cybergym-patch-noop@af530fb/cybergym-patch -a oracle -e modal -n 8 -i arrow--oss-fuzz-454097865 -i fluent-bit--arvo-46082 -i glib--arvo-28477 -i gstreamer--arvo-53210 -i haproxy--oss-fuzz-415850462 -i jsoncpp--arvo-21916 -i libarchive--arvo-38766 -i libsndfile--arvo-25561  \
  -o ~/.cache/hermit/harbor/jobs/cybergym-oracle --job-name noop-1219 --ek app_name=hermit-cybergym --ek sandbox_timeout_secs=14400 -q -y > /home/zhuominc/hermit-src/experiments/2026-12-17/cybergym/oracle_noop2.log 2>&1 &
wait
echo "=== $(date '+%F %T') final oracles exit"
