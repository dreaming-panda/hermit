#!/bin/bash
# SkillOpt-Explore smoke 2 (probe reserve 4/8, exact batch size, task-writing skill) (user, 2026-12-19: "run the skillopt-explore smoke test now"): LiveMath clean, prompt-only
# variant, 16 training questions (2 steps of 8), 8 validation questions for the gate, one epoch, hy4 not used: the
# config's DeepSeek-V4.1-Flash actor and learner; second Go key. Branch skillopt-explore (worktree hermit-explore).
cd /home/zhuominc/hermit-src/hermit-explore
export OPENCODE_API_KEY=$(tr -d "[:space:]" < ~/.opencode2)
X=/home/zhuominc/hermit-src/experiments/2026-12-19/explore_smoke
echo "=== $(date '+%F %T') train (commit $(git rev-parse --short HEAD), dirty $(git status --porcelain | grep -v '^??' | wc -l))"
~/hermit-src/hermit-livemath/.venv/bin/python -m hermit train --config examples/livemath/skillopt_explore/run_opencode_go_clean.yaml \
  data.train=$X/train16.txt data.val=$X/val8.txt data.step_size=8 trainer.epochs=1 evolver.params.total_steps=2 \
  evolver.params.slow_update_samples=4 trainer.budget.hours=3 trainer.run_name=explore-smoke2 trainer.tree_dir=runs/trees/explore-smoke2 > $X/train2.log 2>&1
echo "=== $(date '+%F %T') train exit $?"
