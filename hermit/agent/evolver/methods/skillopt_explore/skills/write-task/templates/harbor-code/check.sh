#!/bin/bash
# A code probe's check: one targeted test, run in the agent's working directory.
TARGET="probe_tests/test_dates.py::test_iso_week"   # the one test that decides it (yours, in `files`)
log=$(mktemp)
if python3 -m pytest -q -x "$TARGET" > "$log" 2>&1; then
  echo '{"reward": 1, "feedback": "the targeted test passes"}' > "$PROBE_REWARD"
else
  tail_text=$(tail -n 5 "$log" | tr '"\n\\' "'  " | cut -c1-400)
  echo "{\"reward\": 0, \"feedback\": \"the targeted test fails: $tail_text\"}" > "$PROBE_REWARD"
fi
