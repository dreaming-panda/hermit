""".hermit/CARD.md: the adapter's card, like a model card, generated from the run records."""
from __future__ import annotations

import json
from pathlib import Path


def render(*, template: dict, run_name: str, parent: str, evolver: str, task: str, epochs_done: int, steps_done: int,
           budget: dict, settings: dict, warnings: list[str], summary: str, eval_results: dict | None = None,
           report: str | None = None) -> str:
    lines = [f"# Adapter card: {run_name}", "",
             f"- Template: `{template['id']}@{template['version']}`",
             f"- Started from: `{parent}`",
             f"- Evolver: `{evolver}`",
             f"- Task: {task}",
             f"- Training: {epochs_done} epoch(s), {steps_done} step(s)",
             f"- Spending: rollouts ${budget['usd'].get('rollout', 0):.4f}, Evolver ${budget['usd'].get('evolver', 0):.4f}"
             + (f" (+{budget['unknown_cost_calls']} calls of unknown cost)" if budget.get('unknown_cost_calls') else "")
             + f"; {budget['seconds'] / 3600:.2f} h", "",
             "## Settings that affect what can be trusted", ""]
    lines += [f"- sandbox: {json.dumps(settings.get('sandbox'))}",
              f"- environment (the acting agent's sandbox): {json.dumps(settings.get('environment'))}",
              f"- judge: {settings.get('judge_mode') or 'host'}",
              f"- evolver_access: {json.dumps(settings.get('evolver_access'))}",
              f"- validation data given to the Evolver: {settings.get('validation_given')}"]
    if warnings:
        lines += ["", "Warnings raised at start:", *[f"- {w}" for w in warnings]]
    lines += ["", "## What was learned", "", summary.strip() or "(no summary)"]
    if report:
        lines += ["", f"See the final step's report: `{report}` in the run records."]
    lines += ["", "## Evaluation", ""]
    if eval_results:
        lines += [EVAL_HEADER, "|---|---|---|---|---|---|---|---|"]
        lines += [eval_row(label, r) for label, r in eval_results.items()]
    else:
        lines.append("Not evaluated yet (`hermit eval`).")
    lines += ["", "Where it has not been tested: any task, model or pipeline other than the one above."]
    return "\n".join(lines) + "\n"


# The evaluation table: the mean of the scored runs beside the mean with the unscored ones as 0 (mean_all) and their
# count, so a number is never read without what it leaves out.
EVAL_HEADER = ("| Adapter | Tasks | Repeats | Mean score (scored runs) | Mean, unscored as 0 | Unscored runs "
               "(unavailable tasks) | Solved at least once | Cost (USD) |")


def eval_row(label: str, r: dict) -> str:
    """One adapter's row of the evaluation table (hermit eval's summary; a figure it lacks or has as null: -)."""
    def figure(value, form=".3f"):
        return "-" if value is None else format(value, form)
    unscored = f"{r.get('unscored') or 0} ({r.get('unavailable') or 0})"
    cost = "unknown" if r.get("cost_usd") is None else f"{r['cost_usd']:.4f}"
    mean_all = r.get("mean_all", r.get("mean_score"))
    return (f"| {label} | {r.get('tasks')} | {r.get('repeats')} | {figure(r.get('mean_score'))} | {figure(mean_all)} | "
            f"{unscored} | {figure(r.get('solved_once'))} | {cost} |")
