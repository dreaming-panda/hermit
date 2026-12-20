#!/usr/bin/env bash
# The README's smoke sequence on the *_opus.yaml variants (Haiku 5.5 medium acts, Opus 5.5 high learns).
# The token of `claude setup-token` is read from $TOKEN_FILE (mode 600) and never printed.
# Usage: examples/claude_subscription/run_opus_smoke.sh [run|run_react|run_workspace_learner ...]
set -euo pipefail
cd "$(dirname "$0")/../.."
source .venv/bin/activate

TOKEN_FILE=${TOKEN_FILE:-$HOME/.config/hermit/claude_oauth_token}
[[ -r $TOKEN_FILE ]] || { echo "no token file at $TOKEN_FILE" >&2; exit 1; }
CLAUDE_CODE_OAUTH_TOKEN=$(tr -d '[:space:]' < "$TOKEN_FILE")
export CLAUDE_CODE_OAUTH_TOKEN

LOGS=examples/claude_subscription/.logs
mkdir -p "$LOGS"
configs=${*:-run run_react run_workspace_learner}
for name in $configs; do
  cfg=examples/claude_subscription/${name}_opus.yaml
  log=$LOGS/${name}_opus.$(date +%Y%m%d-%H%M%S).log
  echo "=== $cfg -> $log"
  {
    hermit check --config "$cfg"
    [[ $name == run ]] && hermit eval --config "$cfg" --adapter none
    hermit train --config "$cfg"
    hermit eval --config "$cfg" --adapter final
  } 2>&1 | tee "$log"
done
