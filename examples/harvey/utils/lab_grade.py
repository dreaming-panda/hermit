"""A LAB task's grading in its sandbox (copied into each task's tests/ by convert.py; run by tests/test.sh with LAB's
grader environment, /opt/lab-grader): LAB's own scorer, lab_core.evaluation.scoring.score_rubric (lab_core 1.4.0), on
<workspace>/output, with the task's title as LAB's evaluate_run passes it, and a judge on OpenRouter in place of LAB's
(Anthropic's and OpenAI's own APIs): LAB's prompt (rubric_criterion), its verdict schema (strict JSON), temperature 0,
one call per criterion, LAB_JUDGE_MODEL. LAB's matching of a misnamed deliverable by an LLM (scoring.
_llm_match_deliverables, on Anthropic's API) runs its own prompt and schema on the same judge (MatchClient). Links in
<workspace>/output are removed first: a deliverable is a file the agent wrote, not one it points the grader at.

    python lab_grade.py <task.json> <workspace> <logs dir>

Writes <logs>/scores.json (LAB's scores.json, with the judge's calls, tokens and cost) and <logs>/reward.json:
`reward` the share of criteria that pass (LAB's criterion-pass diagnostic), `all_pass` LAB's task score, and their
counts. A criterion LAB marks `error` because a deliverable could not be read counts as failed (the agent's file), and
so does one the judge refused or answered without a verdict (a request the provider rejected for what it held, a
deliverable too long for the judge's context: what the agent wrote can cause it; `n_judge_refused`). A criterion the
judge's provider could not serve after its retries (rate limits, outages, timeouts: TRANSPORT, not the agent's
doing), or a grading that failed, writes reward.json without `reward` (`judge_failed`, `grader_failed`): Hermit reads
that as the trial's infrastructure failing, not as a score of 0.
"""
import json
import os
import re
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import openai
from lab_core.evaluation import scoring
from lab_core.evaluation.judge import _VERDICT_SCHEMA, PROMPTS_DIR

ATTEMPTS, BACKOFF_S, PARALLEL = 6, 15.0, 8
TRANSPORT = "judge failed"          # what OpenRouterJudge.request raises once the provider could not serve it
VERDICT_FORMAT = {"type": "json_schema", "json_schema": {"name": "verdict", "strict": True, "schema": _VERDICT_SCHEMA}}


class OpenRouterJudge:
    """What score_rubric needs of LAB's Judge (`model`, `evaluate_from_file`), on OpenRouter's chat completions."""

    def __init__(self, model: str):
        self.model = model
        self.client = openai.OpenAI(base_url="https://openrouter.ai/api/v1", api_key=os.environ["OPENROUTER_API_KEY"],
                                    max_retries=0, timeout=600)
        self.lock = threading.Lock()
        self.calls = self.tokens_in = self.tokens_out = 0
        self.cost = 0.0
        self.match_failures = 0

    def request(self, **kwargs):
        """One chat completion, retried as LAB retries its judge (rate limits, outages, timeouts), its usage counted."""
        for attempt in range(1, ATTEMPTS + 1):
            try:
                r = self.client.chat.completions.create(
                    model=self.model, temperature=0, **kwargs,
                    extra_body={"usage": {"include": True}, "reasoning": {"enabled": False},
                                "provider": {"require_parameters": True}})
                with self.lock:
                    self.calls += 1
                    if r.usage:
                        self.tokens_in += r.usage.prompt_tokens or 0
                        self.tokens_out += r.usage.completion_tokens or 0
                        self.cost += float(getattr(r.usage, "cost", 0) or 0)
                return r.choices[0].message.content or ""
            except (openai.RateLimitError, openai.APIConnectionError, openai.APITimeoutError,
                    openai.InternalServerError, IndexError) as e:
                if attempt == ATTEMPTS:
                    raise RuntimeError(f"{TRANSPORT} {ATTEMPTS} times: {type(e).__name__}: {e}") from e
                time.sleep(BACKOFF_S * attempt)

    def evaluate_from_file(self, prompt_name: str, variables: dict) -> dict:
        prompt = (PROMPTS_DIR / f"{prompt_name}.txt").read_text(encoding="utf-8").format(**variables)
        for attempt in range(1, 3):                       # a reply with no verdict: once more, as LAB's _retries
            text = self.request(max_tokens=16000, messages=[{"role": "user", "content": prompt}],
                                response_format=VERDICT_FORMAT)
            try:
                return _verdict(text)
            except ValueError:
                if attempt == 2:
                    raise


class MatchClient:
    """What scoring._llm_match_deliverables uses of `anthropic.Anthropic()` (`messages.create`, the reply's text
    blocks), on the judge's model at OpenRouter: LAB's prompt and its output_config schema, unchanged."""

    def __init__(self, judge: OpenRouterJudge):
        self.judge = judge
        self.messages = self

    def create(self, *, messages, output_config, max_tokens=1024, **_):
        try:
            text = self.judge.request(max_tokens=max(max_tokens, 4000), messages=messages, response_format={
                "type": "json_schema",
                "json_schema": {"name": "match", "strict": True, "schema": output_config["format"]["schema"]}})
        except Exception as exc:                          # LAB takes a failed match for no match: an error; the
            if str(exc).startswith(TRANSPORT):           # provider's (TRANSPORT) is counted, no reward
                with self.judge.lock:
                    self.judge.match_failures += 1
            raise
        m = re.search(r"\{.*\}", text, re.DOTALL)
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=m.group(0) if m else "{}")])


def _verdict(text: str) -> dict:
    """The judge's JSON verdict (fenced or bare); ValueError if there is none."""
    m = re.search(r"\{.*\}", text, re.DOTALL)
    d = json.loads(m.group(0)) if m else None
    if not isinstance(d, dict) or str(d.get("verdict", "")).lower() not in ("pass", "fail"):
        raise ValueError(f"no verdict in the judge's reply: {text[:200]!r}")
    return {"reasoning": str(d.get("reasoning", "")), "verdict": d["verdict"].lower()}


def main(task_json: str, workspace: str, logs: str) -> int:
    logs_dir = Path(logs)
    logs_dir.mkdir(parents=True, exist_ok=True)
    try:
        return grade(task_json, Path(workspace), logs_dir)
    except Exception as e:                                # LAB's scorer, pandoc, the key: not the agent's result
        print(f"grading failed: {type(e).__name__}: {e}")
        (logs_dir / "reward.json").write_text(json.dumps({"grader_failed": 1}))
        return 1


def grade(task_json: str, workspace: Path, logs_dir: Path) -> int:
    task = json.loads(Path(task_json).read_text(encoding="utf-8"))
    out = workspace / "output"
    for link in [p for p in out.rglob("*") if p.is_symlink()] if out.is_dir() else []:
        print(f"removed the link {link.relative_to(out)} -> {os.readlink(link)} from output/")
        link.unlink()
    judge = OpenRouterJudge(os.environ.get("LAB_JUDGE_MODEL") or "deepseek/deepseek-v4.1-flash-1214")
    scoring.anthropic = SimpleNamespace(Anthropic=lambda *a, **k: MatchClient(judge))
    _verdict(judge.request(max_tokens=200, response_format=VERDICT_FORMAT, messages=[{"role": "user", "content": (
        'Reply with the JSON {"reasoning": "ok", "verdict": "pass"}.')}]))    # the judge answers, before any score
    started = time.time()
    result = scoring.score_rubric(criteria=task["criteria"], run_dir=workspace, judge=judge, task_desc=task["title"],
                          parallel=PARALLEL)
    crs = result.criteria_results
    graded_error = [c for c in crs if c["verdict"] == "error" and str(c["reasoning"]).startswith("grading error")]
    # the provider could not serve the judge (infrastructure); any other judge error (a refusal, no verdict) is a
    # failed criterion: what the agent wrote can cause it
    judge_errors = [c for c in graded_error if TRANSPORT in str(c["reasoning"])]
    n, passed = len(crs), sum(1 for c in crs if c["verdict"] == "pass")
    scores = {"score": result.score, "max_score": result.max_score, "all_pass": n > 0 and passed == n,
              "n_criteria": n, "n_passed": passed, "n_grading_errors": result.n_grading_errors,
              "n_judge_errors": len(judge_errors), "n_judge_refused": len(graded_error) - len(judge_errors),
              "pandoc_version": result.pandoc_version,
              "judge_model": judge.model, "judge_calls": judge.calls, "judge_tokens_in": judge.tokens_in,
              "judge_tokens_out": judge.tokens_out, "judge_cost_usd": round(judge.cost, 6),
              "grading_seconds": round(time.time() - started, 1),
              "outputs": sorted(str(p.relative_to(out)) for p in out.rglob("*") if p.is_file()) if out.is_dir() else [],
              "criteria_results": crs}
    (logs_dir / "scores.json").write_text(json.dumps(scores, indent=2))
    print(f"{passed}/{n} criteria pass; all-pass {scores['all_pass']}; judge {judge.model}: {judge.calls} calls, "
          f"{judge.tokens_in} in / {judge.tokens_out} out tokens, ${judge.cost:.4f}; "
          f"{result.n_grading_errors} errors ({len(judge_errors)} the judge's)")
    if judge.match_failures:
        print(f"matching a misnamed deliverable failed {judge.match_failures} times on the judge's API: no reward")
        (logs_dir / "reward.json").write_text(json.dumps({"judge_failed": judge.match_failures}))
        return 1
    if judge_errors:
        print(f"the judge failed on {len(judge_errors)} criteria (e.g. {judge_errors[0]['reasoning'][:300]}): no reward")
        (logs_dir / "reward.json").write_text(json.dumps({"judge_failed": len(judge_errors)}))
        return 1
    (logs_dir / "reward.json").write_text(json.dumps({
        "reward": passed / n if n else 0.0, "all_pass": float(scores["all_pass"]), "n_criteria": n,
        "n_passed": passed, "judge_cost_usd": scores["judge_cost_usd"]}))
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:4]))
