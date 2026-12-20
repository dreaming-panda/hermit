#!/bin/bash
# One line a minute while either driver runs (their pids in drivers.pid): time, MemAvailable GB, load average (1 min),
# CPU busy %, tasks blocked on I/O (D state), free GB on /home, /tmp, /var/lib/docker, AlgoTune trial containers
# (algotune-*), all running containers.
X=/home/zhuominc/hermit-src/experiments/2026-12-15/algotune_opencode_go_full
echo "time,mem_avail_gb,load1,cpu_busy_pct,d_state,home_free_gb,tmp_free_gb,docker_free_gb,algotune_containers,all_containers" > $X/resources.csv
read -r _ a b c d e f g h _ < /proc/stat; prev_idle=$((d+e)); prev_total=$((a+b+c+d+e+f+g+h))
alive() { for p in $(cat $X/drivers.pid); do kill -0 $p 2>/dev/null && return 0; done; return 1; }
while alive; do
  sleep 60
  read -r _ a b c d e f g h _ < /proc/stat; idle=$((d+e)); total=$((a+b+c+d+e+f+g+h))
  busy=$(( 100 * ( (total-prev_total) - (idle-prev_idle) ) / (total-prev_total) )); prev_idle=$idle; prev_total=$total
  mem=$(awk '/MemAvailable/ {printf "%.0f", $2/1048576}' /proc/meminfo); load=$(cut -d' ' -f1 /proc/loadavg)
  dst=$(ps -eo stat= | grep -c '^D')
  fr() { df -BG --output=avail "$1" 2>/dev/null | tail -1 | tr -dc 0-9; }
  ours=$(timeout 60 docker ps -q --filter name=algotune- 2>/dev/null | wc -l); all=$(timeout 60 docker ps -q 2>/dev/null | wc -l)
  echo "$(date '+%m-%d %H:%M'),$mem,$load,$busy,$dst,$(fr /home),$(fr /tmp),$(fr /var/lib/docker),$ours,$all" >> $X/resources.csv
done
