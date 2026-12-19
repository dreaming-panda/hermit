#!/usr/bin/env python3
"""A code probe's check in Python: import the changed function and test the one case the hypothesis is about."""
import json
import os
import sys

sys.path.insert(0, os.getcwd())
reward, feedback = 0, ""
try:
    from src.dates import parse_date            # the function the instruction asks to change
    got = parse_date("2024-W05-3")
    reward = int(str(got) == "2024-01-31")
    feedback = f"parse_date('2024-W05-3') returned {got!r}"
except Exception as exc:                        # the agent's code failing is a 0, not a broken check
    feedback = f"{type(exc).__name__}: {exc}"
json.dump({"reward": reward, "feedback": feedback[:500]}, open(os.environ["PROBE_REWARD"], "w"))
