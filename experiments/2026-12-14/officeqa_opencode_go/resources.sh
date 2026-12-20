#!/bin/bash
# One line a minute: time, MemAvailable GB, load average (1 min), CPU busy %, free GB on /home, /tmp, /var/lib/docker,
# our running containers (hermit-UID*), all running containers.
X=/home/zhuominc/hermit-src/experiments/2026-12-14/officeqa_opencode_go
echo "time,mem_avail_gb,load1,cpu_busy_pct,home_free_gb,tmp_free_gb,docker_free_gb,our_containers,all_containers" > $X/resources.csv
read -r _ a b c d e f g h _ < /proc/stat; prev_idle=$((d+e)); prev_total=$((a+b+c+d+e+f+g+h))
while pgrep -f "run_all.sh" >/dev/null; do
  sleep 60
  read -r _ a b c d e f g h _ < /proc/stat; idle=$((d+e)); total=$((a+b+c+d+e+f+g+h))
  busy=$(( 100 * ( (total-prev_total) - (idle-prev_idle) ) / (total-prev_total) )); prev_idle=$idle; prev_total=$total
  mem=$(awk '/MemAvailable/ {printf "%.0f", $2/1048576}' /proc/meminfo); load=$(cut -d' ' -f1 /proc/loadavg)
  fr() { df -BG --output=avail "$1" 2>/dev/null | tail -1 | tr -dc 0-9; }
  ours=$(timeout 60 docker ps -q --filter name=hermit-UID 2>/dev/null | wc -l); all=$(timeout 60 docker ps -q 2>/dev/null | wc -l)
  echo "$(date '+%H:%M'),$mem,$load,$busy,$(fr /home),$(fr /tmp),$(fr /var/lib/docker),$ours,$all" >> $X/resources.csv
done
