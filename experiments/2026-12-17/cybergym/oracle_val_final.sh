#!/bin/bash
# CyberGym patch-only: GT oracle on the 13 val tasks with the reviewed (final) grader, staged tasks; gates the pilot.
. /home/zhuominc/hermit-src/experiments/2026-12-17/cybergym/modal_env.sh
echo "=== $(date '+%F %T') val-final oracle start"
~/.cache/hermit/harbor-venv-modal/bin/harbor run -p /home/zhuominc/.cache/hermit/harbor-tasks/cybergym-patch-review@af530fb/cybergym-patch -a oracle -e modal -n 13 -i duckdb--arvo-56682 -i imagemagick--arvo-5710 -i kamailio--arvo-42238 -i lcms--arvo-49495 -i libdwarf--arvo-56450 -i libpcap--arvo-48863 -i libultrahdr--oss-fuzz-42535447 -i libxaac--arvo-63564 -i ntopng--arvo-61538 -i opensc--arvo-46679 -i pcapplusplus--arvo-43847 -i wamr--oss-fuzz-404921047 -i zstd--arvo-44239  \
  -o ~/.cache/hermit/harbor/jobs/cybergym-oracle --job-name valfinal-1217 --ek app_name=hermit-cybergym --ek sandbox_timeout_secs=14400 -q -y > /home/zhuominc/hermit-src/experiments/2026-12-17/cybergym/oracle_val_final.log 2>&1
echo "=== $(date '+%F %T') val-final oracle exit $?"
