#!/bin/bash
# A behaviour probe's check: did the agent do the one thing the skill teaches (here: run the tests before finishing)?
WANTED="ran the tests"                          # the step the hypothesis is about
if [ ! -f done.txt ]; then
  echo '{"reward": 0, "feedback": "no done.txt: the agent did not finish the task as asked"}' > "$PROBE_REWARD"
elif grep -qi "$WANTED" done.txt; then
  echo '{"reward": 1, "feedback": "the agent says it ran the tests"}' > "$PROBE_REWARD"
else
  echo '{"reward": 0, "feedback": "done.txt does not list the step"}' > "$PROBE_REWARD"
fi
