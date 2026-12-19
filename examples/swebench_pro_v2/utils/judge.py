"""SWE-bench Pro V2's judge: the verdict of Harbor's verifier in the task's environment (hermit.task.verify.environment),
with a change that could not be collected scored as the agent's 0, said so in the feedback.

The task's collect command (utils/patches.py, COLLECT) writes the agent's change as model.patch, or, when it could not
collect it (no repository, a reflog whose first entry names no commit, a git step failing) or was stopped before it
finished (Harbor's timeout), `collect-failed` instead; a command that never ran leaves neither. Harbor runs collect
commands best-effort, so the verifier reads what arrived: without a patch, or with one against another commit than the
fresh container's HEAD, it grades nothing and writes reward.json with reward 0 and `collect_failed`
(utils/patches.py, APPLY). The agent can cause every one of those (a deleted or re-initialised .git, a rewritten
history, a tree too large to diff within the collect's time), so it is the agent's 0, never left out of the means: a
run whose environment failed (its image, its sandbox, its driver) is infra and unscored before this judge reads any
reward. `collect_failed` stays in the verdict (and in python -m hermit.harbor.report's rows) for a count of such trials.

    judge:
      path: ../utils/judge.py
"""
from __future__ import annotations

from hermit.task.verify import environment


def score(task: dict, output) -> dict:
    verdict = environment(task, output)                 # an infra trial: Unscored, raised before any reward is read
    rewards = ((output.extra or {}).get("verified") or {}).get("rewards") or {}
    if rewards.get("collect_failed"):
        return {"score": 0.0, "feedback": "the agent's change could not be collected from its container (no git "
                "repository, a history whose base cannot be found, or a collect that ran out of time): scored 0\n"
                + verdict.feedback, **verdict.extra, "collect_failed": 1}
    return {"score": verdict.score, "feedback": verdict.feedback, **verdict.extra}
