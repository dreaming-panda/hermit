#!/bin/bash
# A multiple-choice probe's check: the agent's last <answer>X</answer> label against the intended one.
EXPECTED="C"                        # the label that is correct for this variant
MISTAKE="B"                         # the label the hypothesised mistake gives (for the feedback)
label=$(grep -o '<answer>[[:space:]]*[A-E][[:space:]]*</answer>' "$PROBE_OUTPUT" | tail -n 1 | tr -dc 'A-E')
if [ "$label" = "$EXPECTED" ]; then
  echo '{"reward": 1, "feedback": "picked the intended option"}' > "$PROBE_REWARD"
elif [ "$label" = "$MISTAKE" ]; then
  echo '{"reward": 0, "feedback": "picked the option the hypothesised mistake gives"}' > "$PROBE_REWARD"
else
  echo "{\"reward\": 0, \"feedback\": \"picked '${label:-nothing}'\"}" > "$PROBE_REWARD"
fi
