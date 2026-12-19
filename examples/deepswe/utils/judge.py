"""DeepSWE's judge: the verdict of Harbor's verifier in the task's environment (hermit.task.verify.environment), with
the verifier's crash sentinel (-1) scored as the agent's 0, said so in the feedback.

DeepSWE's verifier (each task's `tests/test.sh` and `tests/grader.py`) writes `reward.json` with the reward, 1 when
every test the change must make pass passes and none it must keep passing breaks, else 0, and the counts beside it
(`f2p_passed`, `f2p_total`, `p2p_passed`, `p2p_total`). When the grader itself fails before it writes that file, the
script's exit trap writes `reward.txt` = -1, its crash sentinel: no test was graded. Read as a reward, that would be a
score of -1 in every mean. The grader runs the hidden tests on the agent's change, which can make it fail (a patch that
breaks the test runner, a test session that crashes or hangs), so such a trial is the agent's 0 (`grader_crashed` in
its verdict, for a count of them), never left out of the means: a run whose environment failed (its image, its
sandbox, its driver) is infra and unscored before this judge reads any reward.

    judge:
      path: ../utils/judge.py
"""
from __future__ import annotations

from hermit.task.verify import environment

CRASHED = -1.0          # what DeepSWE's test.sh writes when its grader crashed (tests/test.sh's EXIT trap)


def score(task: dict, output) -> dict:
    verdict = environment(task, output)                 # an infra trial: Unscored, raised before any reward is read
    raw = ((output.extra or {}).get("verified") or {}).get("reward")
    if raw is not None and float(raw) == CRASHED:
        return {"score": 0.0, "feedback": "DeepSWE's grader crashed before it graded any test (its reward -1): "
                "scored 0\n" + verdict.feedback, **verdict.extra, "grader_crashed": 1}
    return {"score": verdict.score, "feedback": verdict.feedback, **verdict.extra}
