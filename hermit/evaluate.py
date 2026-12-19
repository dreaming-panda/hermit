"""`hermit eval`: one adapter on the test split, with the same pipeline and judge as training."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import time

from hermit.adapter.manifest import CARD, MANIFEST
from hermit.config import Config
from hermit.isolate import agent_pipeline, judge_for, task_environments
from hermit.redact import redact_path, redact_value
from hermit.task import Benchmark
from hermit.task.verify import unscored_cause
from hermit.trainer.budget import Budget
from hermit.trainer.rollout import run_tasks
from hermit.tree import ROOT_TAG, Tree


def sign_in_problems(data: dict) -> list[str]:
    """What stops the acting agent's sessions before any request (its login and its model's: eval never runs the
    learner, whose login is not checked here)."""
    from hermit.agent.base import login as subscription
    return [f"{who}: {p}" for who, login, program, contained, root in subscription.logins_of(data)
            if who in ("agent", "agent's model") for p in subscription.problems_of(login, program, contained, root)]


def evaluate(config: Config, adapter: str, *, log=print) -> dict:
    d = config.data
    tests = Benchmark.from_config(config).split("test")
    if not tests:
        raise SystemExit("eval needs data.test")
    run_name = config.run_name()
    run_dir = config.run_dir()
    from hermit.adapter.manifest import read_manifest
    template = read_manifest(config.template_dir())["template"]
    tree_dir = config.tree_dir(template["id"])
    tmp = Path(tempfile.mkdtemp(prefix="ha-eval-"))
    if adapter == "none":
        target, label, commit = None, "none", None
    else:
        as_path = config.path(adapter)
        if as_path is not None and (as_path / MANIFEST).is_file():
            target, label, commit = as_path, as_path.name, None
        else:
            tree = Tree(tree_dir)
            ref = {"final": f"{run_name}/final", "root": ROOT_TAG}.get(adapter, adapter)
            commit = tree.resolve(ref)
            if not tree.is_valid(commit):
                raise SystemExit(f"{adapter} is an invalid (unrepaired) commit, not an adapter")
            target, label = tree.export(commit, tmp / "adapter"), adapter.replace("/", "_")
    repeats = int(d["eval"]["repeats"])
    out = run_dir / "eval" / label
    out.mkdir(parents=True, exist_ok=True)
    pipeline, close = agent_pipeline(config, "eval", records=out / "sandbox")
    try:
        judge = judge_for(config, pipeline)
        environments = task_environments(config, log=log)
        if environments is not None and hasattr(environments, "keep_memo"):
            # the run's tasks whose environment failed deterministically (its training's too): skipped, kept
            from hermit.environment.harbor import UNAVAILABLE_FILE
            environments.keep_memo(run_dir / UNAVAILABLE_FILE)
            try:                         # unavailable up front, or refused before any session when data is missing
                environments.preflight(tests)
            except ValueError as exc:
                raise SystemExit(f"eval refuses to start: {exc}") from None
        if environments is not None:     # the sign-in, before any result is replaced or a trial starts (the runner's)
            problems = sign_in_problems(d)
            if problems:
                raise SystemExit("eval refuses to start: " + "; ".join(problems))
    except BaseException:
        close()                      # the pipeline's sandbox and proxies, before the error leaves
        raise
    budget = Budget()
    t0 = time.time()
    per_task: dict[str, list[float]] = {t.id: [] for t in tests}
    errors = 0                       # runs the pipeline or judge failed on (scored 0, unless unscored)
    unscored = 0                     # ... of them not the agent's result (its environment's): no score, out of the mean
    unavailable: set[str] = set()    # tasks the run marked unavailable (their environment failed deterministically)
    every: list[float] = []          # every run's score, an unscored one as 0 (mean_all)
    try:
        with open(out / "results.jsonl", "w") as f:
            for r in range(1, repeats + 1):
                log(f"eval {label}: repeat {r}/{repeats} on {len(tests)} test tasks")
                for rec in run_tasks(tests, target, pipeline, judge, concurrency=int(d["agent"]["concurrency"]),
                                     budget=budget, part="rollout", environments=environments):
                    every.append(float(rec["judge"]["score"]))
                    if unscored_cause(rec) is None:                            # the agent's result: scored
                        per_task[str(rec["id"])].append(rec["judge"]["score"])  # Task.id: the row's id as text
                    else:
                        unscored += 1
                        if rec.get("unavailable"):
                            unavailable.add(str(rec["id"]))
                    errors += rec["status"] != "ok"
                    row = {"repeat": r, **{k: rec[k] for k in ("id", "status", "error", "output", "judge",
                                                               "cost_usd", "wall_s", "api_speed", "tokens", "log")},
                           **{k: rec[k] for k in ("unscored", "unavailable") if rec.get(k)}}
                    extra = rec.get("pipeline_extra") or {}
                    if "verified" in extra:  # a task in its own environment: the rollout's outcome, as the runner's was
                        row["outcome"] = {k: extra.get(k) for k in ("status", "failure_cause", "timed_out",
                                                                    "exit_code", "unscored", "verifier_reward_raw")}
                    f.write(json.dumps(redact_value(row), default=str) + "\n")     # no model key is kept
    finally:
        close()
        from hermit.isolate import config_paths
        for place in config_paths(config, "environment.write", d["environment"].get("write")):
            redact_path(Path(place).resolve())       # what the agents wrote there: no model key kept
    scores = [s for v in per_task.values() for s in v]
    spent = budget.snapshot()
    judged = [v for v in per_task.values() if v]        # the tasks with a run that is the agent's result
    # mean_score and solved_once are of the agent's results: a run whose environment failed (unscored, unavailable)
    # is counted, never scored; null when no run was scored at all
    summary = {"adapter": adapter, "commit": commit, "tasks": len(tests), "repeats": repeats,
               "mean_score": sum(scores) / len(scores) if scores else None,
               "solved_once": sum(1 for v in judged if any(s >= 1.0 for s in v)) / len(judged) if judged else None,
               "scored": len(scores), "unscored": unscored, "unavailable": len(unavailable),
               "unavailable_tasks": sorted(unavailable),
               "mean_all": sum(every) / len(every) if every else None,
               "cost_usd": spent["usd"]["rollout"] if not spent["unknown_cost_calls"] else None,
               "unknown_cost_tasks": spent["unknown_cost_calls"], "errors": errors, "wall_s": round(time.time() - t0, 1)}
    (out / "summary.json").write_text(json.dumps(summary, indent=1))
    shown = lambda v: "-" if v is None else f"{v:.3f}"         # noqa: E731
    log(f"eval {label}: mean score {shown(summary['mean_score'])} over {summary['scored']} scored run(s); "
        f"{shown(summary['mean_all'])} with the {unscored} unscored run(s) as 0 ({len(unavailable)} task(s) "
        f"unavailable); errors {errors}")
    if adapter == "final":
        _update_card(Tree(tree_dir), run_name, run_dir, summary)
    return summary


def _update_card(tree: Tree, run_name: str, run_dir: Path, summary: dict) -> None:
    """Rewrite the final adapter's card with the evaluation results: a new commit on the run's branch, re-tagged."""
    checkout = run_dir / "checkout"
    if not checkout.exists():
        return
    card = checkout / CARD
    if not card.exists():
        return
    text = card.read_text()
    head, _, rest = text.partition("## Evaluation")
    tail = rest.partition("\nWhere it has not been tested")[2]
    from hermit.trainer.card import EVAL_HEADER, eval_row
    table = "\n\n" + EVAL_HEADER + "\n|---|---|---|---|---|---|---|---|\n" + eval_row("final", summary) + "\n"
    card.write_text(head + "## Evaluation" + table + "\nWhere it has not been tested" + tail)
    if Tree.commit(checkout, f"card: eval results of {run_name}/final\n"):
        tree.tag(f"{run_name}/final", Tree.head(checkout), force=True)
