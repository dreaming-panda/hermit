"""SkillOpt's LiveMath scorer (skillopt/envs/livemathematicianbench/evaluator.py) on the agent's last message: the
choice in the last <answer>...</answer> (else the last line), read as a label, else as a choice's text, else by its
first word; exact match on the label (1 or 0). Feedback names the expected choice, as SkillOpt's fail reason does;
a session that ran out of its time says so (SkillOpt's reason then is the CLI's timeout error). Recorded beside the
score: `timed_out`, and `meta_option`, whether the question offers "one of the remaining options is correct, but a
stronger result can be proven" (in this release that option is the correct choice whenever it is offered: accuracy is
to be read split by it)."""
from __future__ import annotations

import json
from pathlib import Path
import re

from skillopt.envs.livemathematicianbench.evaluator import evaluate

HERE = Path(__file__).resolve().parent
# the paper split's answers (data.json) and the clean set's (clean/data.json): their ids never meet (lmb-, lmc-)
ANSWERS = {r["id"]: r for meta in (HERE / "data.json", HERE / "clean" / "data.json") if meta.is_file()
           for r in map(json.loads, Path(json.loads(meta.read_text())["answers"]).read_text().splitlines()) if r}
META = re.compile(r"stronger result can be proven", re.IGNORECASE)


def score(task: dict, output) -> dict:
    gold = ANSWERS[task["id"]]
    timed_out = bool((output.extra or {}).get("timed_out"))
    facts = {"timed_out": timed_out, "meta_option": any(META.search(c["text"]) for c in gold["choices"])}
    text = output.output if isinstance(output.output, str) else json.dumps(output.output or "")
    expected = f"expected '{gold['correct_choice']['label']}' ({gold['correct_choice']['text'][:300]})"
    if not text.strip():
        why = "error: the session timed out before a final answer" if timed_out else "no answer in the final message"
        return {"score": 0.0, "feedback": f"MCQ=0: {why}; {expected}", "answered": False, **facts}
    result = evaluate(text, gold["correct_choice"], gold["choices"])
    if result["em"]:
        return {"score": 1.0, "feedback": "correct", "answered": True, **facts}
    predicted = result["predicted_label"] or result["predicted_answer"] or "nothing"
    return {"score": 0.0, "answered": bool(result["predicted_label"]), **facts,
            "feedback": f"MCQ=0: predicted '{predicted}' but {expected}"}
