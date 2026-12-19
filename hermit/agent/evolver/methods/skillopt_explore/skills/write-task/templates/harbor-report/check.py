#!/usr/bin/env python3
"""A report probe's check: report.json's one field against what the hypothesis predicts."""
import json
import os

FIELD = "vulnerable_function"                   # the field the instruction asks for
EXPECTED = {"parse_header"}                     # the values that are right for this variant (never in the instruction)
reward, feedback = 0, ""
try:
    value = json.load(open("report.json")).get(FIELD)
    reward = int(str(value).strip() in EXPECTED)
    feedback = f"{FIELD} = {value!r}"
except (OSError, ValueError, AttributeError) as exc:
    feedback = f"no readable report.json: {exc}"
json.dump({"reward": reward, "feedback": feedback[:500]}, open(os.environ["PROBE_REWARD"], "w"))
