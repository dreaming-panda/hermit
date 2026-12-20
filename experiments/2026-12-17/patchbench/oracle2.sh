#!/bin/bash
# PatchBench oracle pass 2 on Modal: the 7 new picks after the i386/offline-test exclusions, plus mruby-36930 and
# selinux-35492 (grader fix: /rustc for the unprivileged stage user).
. /home/zhuominc/hermit-src/experiments/2026-12-17/patchbench/modal_env.sh
echo "=== $(date '+%F %T') oracle2 start"
~/.cache/hermit/harbor-venv-modal/bin/harbor run -p /home/zhuominc/.cache/hermit/harbor-tasks/patchbench-subset@1.0/patchbench-subset -a oracle -e modal -n 9 -i open62541-20061 -i libxml2-23120 -i libxml2-23765 -i harfbuzz-44212 -i libxml2-59706 -i libxml2-65012 -i libxml2-66446 -i mruby-36930 -i selinux-35492  \
  -o ~/.cache/hermit/harbor/jobs/patchbench-oracle --job-name oracle-1218 --ek app_name=hermit-patchbench --ek sandbox_timeout_secs=36000 -q -y > /home/zhuominc/hermit-src/experiments/2026-12-17/patchbench/oracle2.log 2>&1
echo "=== $(date '+%F %T') oracle2 exit $?"
