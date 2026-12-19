"""The GEPA and SkillOpt Evolvers end to end through the Trainer on a toy task, with a scripted model (no network).

A task of kind K is solved when the adapter's ADAPTER.md names RULE_K; the judge's feedback names the missing rule.
The scripted model answers each optimizer prompt the way the optimizer asks (GEPA's fenced instruction block,
SkillOpt's JSON stages) by adding the rules the feedback named.
"""
import json
from pathlib import Path
import re

import pytest
import yaml

from fakes import agent_of
from hermit.config import Config
from hermit.evaluate import evaluate
from hermit.agent.evolver.base import Usage
from hermit.trainer.trainer import Trainer

TEMPLATE = Path(__file__).resolve().parents[3] / "hermit" / "adapter" / "templates" / "prompt_only"
KINDS = ("ALPHA", "BETA", "GAMMA", "DELTA")

PIPELINE = '''
from pathlib import Path
from hermit.task import RunOutput

def run(task, adapter):
    text = (Path(adapter) / "ADAPTER.md").read_text() if adapter else ""
    answer = "done" if f"RULE_{task['kind']}" in text else "unsure"
    messages = [{"role": "user", "content": task["question"]},
                {"role": "assistant", "content": None, "tool_calls": [
                    {"id": "c1", "type": "function", "function": {"name": "read", "arguments": "{}"}}]},
                {"role": "tool", "tool_call_id": "c1", "content": f"{len(text)} characters"},
                {"role": "assistant", "content": answer}]
    return RunOutput(output=answer, messages=messages, cost_usd=0.0, tokens=0)
'''
JUDGE = '''
def score(task, output):
    ok = output.output == "done"
    return {"score": float(ok), "feedback": "CORRECT." if ok else f"INCORRECT. The adapter requires RULE_{task['kind']}."}
'''


def scripted(text: str) -> str:
    """One deterministic answer per optimizer stage."""
    rules = sorted(set(re.findall(r"requires (RULE_[A-Z]+)", text)) | set(re.findall(r'"content":\s*"- (RULE_[A-Z]+)', text)))
    if "I provided an assistant with the following instructions" in text:          # GEPA reflection
        current = text.split("```", 2)[1]
        return "```\n" + current.strip() + "".join(f"\n- {r}" for r in rules if r not in current) + "\n```"
    if "selected_indices" in text:                                                 # SkillOpt ranking
        return json.dumps({"reasoning": "all", "selected_indices": list(range(8))})
    if "slow_update_content" in text:
        return json.dumps({"reasoning": "keep", "slow_update_content": "Keep the rules that helped."})
    if "meta_skill_content" in text:
        return json.dumps({"reasoning": "keep", "meta_skill_content": "Prefer rules named by feedback."})
    edits = [{"op": "append", "content": f"- {r}", "support_count": 1, "source_type": "failure"} for r in rules]
    if "failure_summary" in text:                                                  # SkillOpt error analyst
        return json.dumps({"batch_size": 1, "failure_summary": [], "patch": {"reasoning": "rules", "edits": edits}})
    if "success_patterns" in text:
        return json.dumps({"batch_size": 1, "success_patterns": [], "patch": {"reasoning": "none", "edits": []}})
    return json.dumps({"reasoning": "merged", "edits": edits})                    # SkillOpt merges


class ScriptedModel:
    model = "scripted"

    def __init__(self):
        self.calls = 0

    def chat(self, messages, **kwargs):
        self.calls += 1
        text = "\n".join(str(m.get("content") or "") for m in messages)
        return {"content": scripted(text), "finish_reason": "stop"}, Usage("scripted", 10, 0, 10, 1, 0.0)


def make_run(tmp: Path, evolver: str, params: dict) -> Config:
    (tmp / "task-info").mkdir()
    (tmp / "task-info" / "README.md").write_text("Solve toy tasks; each kind has a rule.\n")
    rows = [{"id": f"t{i:02d}", "kind": KINDS[i % 4], "question": f"Toy task {i} of kind {KINDS[i % 4]}."}
            for i in range(16)]
    (tmp / "tasks.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    for name, ids in (("train", range(8)), ("val", range(8, 12)), ("test", range(12, 16))):
        (tmp / f"{name}.txt").write_text("".join(f"t{i:02d}\n" for i in ids))
    (tmp / "pipeline.py").write_text(PIPELINE)
    (tmp / "judge.py").write_text(JUDGE)
    config = {"data": {"tasks": "tasks.jsonl", "train": "train.txt", "val": "val.txt", "test": "test.txt",
                       "step_size": 4},
              "task_info": "task-info", "agent": {"name": "pipeline.py:run", "concurrency": 4},
              "judge": {"path": "judge.py"}, "template": str(TEMPLATE),
              "evolver": {"name": evolver, "params": params},
              "sandbox": {"enabled": False},
              "trainer": {"run_name": f"{evolver}-toy", "output_dir": "runs", "epochs": 2,
                          "budget": {"hours": 1}}}
    (tmp / "run.yaml").write_text(yaml.safe_dump(config))
    return Config.load(tmp / "run.yaml")


def train(config: Config) -> tuple[dict, ScriptedModel]:
    trainer = Trainer(config, log=lambda *_: None)
    trainer.llm = model = ScriptedModel()
    return trainer.train(), model


def test_gepa_learns_the_rules(tmp_path):
    pytest.importorskip("gepa")
    config = make_run(tmp_path, "gepa", {"candidate_selection_strategy": "current_best"})
    summary, model = train(config)
    run = tmp_path / "runs" / "gepa-toy"
    assert summary["steps"] == 4 and model.calls > 0
    state = json.loads((run / "workspace" / "state" / "gepa.json").read_text())
    assert len(state["pool"]) >= 2 and state["pool"][0]["parent"] is None
    assert all(c["parent"] is not None for c in state["pool"][1:])
    final = (run / "checkout" / "ADAPTER.md").read_text()
    assert all(f"RULE_{k}" in final for k in KINDS)
    assert evaluate(config, "final", log=lambda *_: None)["mean_score"] == 1.0
    assert evaluate(config, "root", log=lambda *_: None)["mean_score"] == 0.0


def test_gepa_pareto_selection_runs(tmp_path):
    pytest.importorskip("gepa")
    summary, _ = train(make_run(tmp_path, "gepa", {}))
    assert summary["steps"] == 4
    steps = [json.loads(l) for l in (tmp_path / "runs" / "gepa-toy" / "steps.jsonl").read_text().splitlines()]
    assert all(s["status"] == "done" for s in steps)


def test_skillopt_learns_the_rules(tmp_path):
    pytest.importorskip("skillopt")
    config = make_run(tmp_path, "skillopt", {"analyst_workers": 2, "minibatch_size": 2, "merge_batch_size": 2,
                                             "slow_update_samples": 4, "total_steps": 4})
    summary, model = train(config)
    run = tmp_path / "runs" / "skillopt-toy"
    assert summary["steps"] == 4 and model.calls > 0
    state = json.loads((run / "workspace" / "state" / "skillopt.json").read_text())
    assert [h["action"] for h in state["history"]][0] in ("accept_new_best", "accept")
    assert state["history"][1]["slow_update"] == "inject_placeholder"      # end of epoch 1
    assert state["history"][3]["slow_update"] == "force_accept"            # end of epoch 2
    assert state["meta"].get("2")
    final = (run / "checkout" / "ADAPTER.md").read_text()
    assert all(f"RULE_{k}" in final for k in KINDS)
    assert evaluate(config, "final", log=lambda *_: None)["mean_score"] == 1.0


def test_optimizer_evolvers_need_validation_data(tmp_path):
    config = make_run(tmp_path, "gepa", {})
    config.data["data"]["val"] = None
    with pytest.raises(SystemExit, match="validation_data"):
        Trainer(config, log=lambda *_: None).train()


class CutOffOnce(ScriptedModel):
    """The first reply is cut off at max_tokens, as a reasoning model's can be."""

    def chat(self, messages, **kwargs):
        if self.calls == 0:
            self.calls += 1
            return {"content": "```\n# Learned instructions\n- partial", "finish_reason": "length"}, \
                Usage("scripted", 10, 0, 10, 1, 0.0)
        return super().chat(messages, **kwargs)


def test_gepa_never_takes_a_cut_off_reply(tmp_path):
    pytest.importorskip("gepa")
    config = make_run(tmp_path, "gepa", {"candidate_selection_strategy": "current_best"})
    trainer = Trainer(config, log=lambda *_: None)
    trainer.llm = CutOffOnce()
    trainer.train()
    state = json.loads((tmp_path / "runs" / "gepa-toy" / "workspace" / "state" / "gepa.json").read_text())
    assert not any("partial" in c["files"]["ADAPTER.md"] for c in state["pool"])
    assert all(f"RULE_{k}" in (tmp_path / "runs" / "gepa-toy" / "checkout" / "ADAPTER.md").read_text() for k in KINDS)


def test_skillopt_retries_a_cut_off_reply_with_more_room():
    pytest.importorskip("skillopt")
    from hermit.agent.evolver.loader import find, load_class
    import sys
    module = sys.modules[load_class(find("skillopt")).__module__]
    asked = []

    def llm(messages, max_tokens=None, temperature=None):
        asked.append(max_tokens)
        cut = len(asked) == 1
        return {"content": '{"a": 1' if cut else '{"a": 1}', "finish_reason": "length" if cut else "stop", "usage": {}}
    with module.skillopt_model(agent_of(llm), {}):
        from skillopt.model import chat_optimizer
        text, _ = chat_optimizer("system", "user", max_completion_tokens=100)
    assert text == '{"a": 1}' and asked == [100, 200]


@pytest.mark.parametrize("extra, shown", [
    ({"backend": "opencode", "model": "deepseek-v4.1-flash"}, True),
    ({}, True),
    ({"backend": "claude", "model": "haiku"}, False),
    ({"backend": "opencode", "model": "anthropic/claude-haiku-5.5"}, False),
    ({"backend": "litellm", "model": "Anthropic/Sonnet"}, False),
])
def test_gepa_trajectories_keep_reasoning_unless_told_or_the_agent_is_claude(tmp_path, extra, shown):
    """trace_reasoning: the host stream's reasoning steps in GEPA's reflection trajectories by default, none with
    reasoning=False, and never a Claude agent's (its pipeline's backend or model naming claude or anthropic)."""
    from hermit.agent.base import trajectory
    from hermit.agent.evolver.loader import find, load_class
    import shutil
    import sys
    module = sys.modules[load_class(find("gepa")).__module__]
    log = tmp_path / "log"
    log.mkdir()
    shutil.copy(Path(__file__).resolve().parents[2] / "fixtures" / "opencode" / "success.jsonl",
                log / trajectory.OPENCODE_STREAM)
    record = {"trajectory": "log", "pipeline_extra": extra}
    assert module.claude_actor(record) is not shown
    default, without = module.trajectory_text(record, tmp_path), module.trajectory_text(record, tmp_path, False)
    assert ("[reasoning] The work is done." in default) is shown
    assert "[reasoning]" not in without
    for text in (default, without):                                     # the rest of the run either way
        assert "[assistant] the answer" in text and "[file change]" in text


@pytest.mark.parametrize("extra, reasoning, shown", [
    ({"backend": "opencode", "model": "deepseek-v4.1-flash"}, True, True),
    ({"backend": "opencode", "model": "deepseek-v4.1-flash"}, False, False),
    ({"backend": "claude", "model": "haiku"}, True, False),
    ({"backend": "opencode", "model": "anthropic/claude-haiku-5.5"}, True, False),
])
def test_gepa_raw_logs_follow_the_reasoning_guard(tmp_path, extra, reasoning, shown):
    """Log files Hermit cannot read into steps (no host stream) are shown as they are only where reasoning may be:
    never a Claude agent's, nor any with trace_reasoning off (a note stands in for them)."""
    from hermit.agent.evolver.loader import find, load_class
    import sys
    module = sys.modules[load_class(find("gepa")).__module__]
    log = tmp_path / "log"
    log.mkdir()
    (log / "agent.log").write_text('{"type": "thinking", "text": "SECRET_THOUGHT"}\nran the tests\n')
    record = {"trajectory": "log", "pipeline_extra": extra}
    text = module.trajectory_text(record, tmp_path, reasoning)
    assert ("SECRET_THOUGHT" in text) is shown and ("ran the tests" in text) is shown
    assert ("left out" in text) is not shown


def test_run_agent_names_logs_of_training_tasks_only(tmp_path):
    config = make_run(tmp_path, "gepa", {})
    (tmp_path / "pipeline.py").write_text(PIPELINE.replace(
        "return RunOutput(output=answer, messages=messages, cost_usd=0.0, tokens=0)",
        "log = Path(__file__).parent / 'logs' / f\"{task['id']}.txt\"\n"
        "    log.parent.mkdir(exist_ok=True)\n"
        "    log.write_text(answer)\n"
        "    return RunOutput(output=answer, messages=messages, log=log, cost_usd=0.0, tokens=0)"))
    trainer = Trainer(config, log=lambda *_: None)
    trainer._prepare()
    rows = trainer._run_agent_tool()(task_ids=["t00", "t08"], adapter=str(trainer.run_dir / "root"))["results"]
    assert rows[0]["log"].endswith("t00.txt") and "log" not in rows[1]          # t00 trains, t08 validates


def test_skillopt_reads_skillopt_prediction_files_and_the_paper_view(tmp_path):
    pytest.importorskip("skillopt")
    from hermit.agent.evolver.loader import find, load_class
    import sys
    module = sys.modules[load_class(find("skillopt")).__module__]
    log = tmp_path / "log"
    log.mkdir()
    entries = [{"role": "user", "content": "Q" * 5000}, {"type": "tool_call", "cmd": "read(x)", "obs": "o" * 3000},
               {"type": "message", "content": "<answer>1</answer>"}]
    (log / "conversation.json").write_text(json.dumps(entries))
    (log / "target_system_prompt.txt").write_text("S" * 5000)
    (log / "target_user_prompt.txt").write_text("U" * 5000)
    record = {"trajectory": "log", "judge": {"score": 0.0}, "output": {"answer": "1"}, "status": "ok"}
    got, system, user = module.conversation(record, tmp_path, obs_chars=1000)
    assert got[0]["content"] == "Q" * 5000 and len(got[1]["obs"]) < 1100 and len(got) == 3   # passed through
    view, system, user = module.paper_view(got, system, user)
    assert len(view) == 1 and len(system) == len(user) == 3000
    assert "[obs]    " + "o" * 800 + "\n" in view[0]["content"] and "Q" * 501 not in view[0]["content"]


def test_skillopt_shows_the_analyst_a_codex_trace_summary(tmp_path):
    pytest.importorskip("skillopt")
    from hermit.agent.evolver.loader import find, load_class
    from skillopt.gradient.reflect import fmt_minibatch_trajectories
    import sys
    module = sys.modules[load_class(find("skillopt")).__module__]
    log = tmp_path / "log"
    log.mkdir()
    (log / "conversation.json").write_text(json.dumps([{"role": "user", "content": "Q"},
                                                       {"type": "message", "turn": 1, "content": "<answer>1</answer>"}]))
    (log / "codex_trace_summary.txt").write_text("Codex Trace Summary\n- read SKILL.md: success")
    record = {"id": "t1", "trajectory": "log", "judge": {"score": 0.0}, "output": {"answer": "1"}, "status": "ok"}
    view = module.conversation(record, tmp_path)
    module.write_prediction(tmp_path / "predictions" / "t1", *module.paper_view(*view),
                            codex_summary=module.codex_trace(record, tmp_path))
    item = {"id": "t1", "task_description": "Q"}
    with module.skillopt_model(agent_of(lambda **kw: None), {}):
        shown = fmt_minibatch_trajectories([item], str(tmp_path / "predictions"))
    with module.skillopt_model(agent_of(lambda **kw: None), {"codex_trace_to_optimizer": False}):
        hidden = fmt_minibatch_trajectories([item], str(tmp_path / "predictions"))
    assert "#### Codex Trace Summary\nCodex Trace Summary\n- read SKILL.md: success" in shown
    assert "Codex Trace Summary" not in hidden


def test_missing_dependency_requirements_match_pyproject_groups():
    import tomllib

    from hermit.agent.evolver.dependencies import METHOD_REQUIREMENTS, missing_dependency

    groups = tomllib.loads((Path(__file__).resolve().parents[3] / "pyproject.toml").read_text())["dependency-groups"]
    assert {name: tuple(reqs) for name, reqs in groups.items() if name != "all"} == METHOD_REQUIREMENTS
    assert groups["all"] == [{"include-group": name} for name in METHOD_REQUIREMENTS]
    message = str(missing_dependency("skillopt", "SkillOpt", "skillopt"))
    assert "--group skillopt" in message
    assert all(f"'{r}'" in message for r in METHOD_REQUIREMENTS["skillopt"])


# --- runs that are not the agent's result (its environment failed: unscored) ------------------------------------------

UNSCORED_PIPELINE = PIPELINE + '''
import os

BROKEN = set(os.environ.get("TOY_BROKEN", "").split(","))

_run = run

def run(task, adapter):
    if task["id"] in BROKEN:            # the task's environment failed: no answer of the agent's
        return RunOutput(output=None, cost_usd=0.0, tokens=0, extra={"unscored": "sandbox_failed"})
    return _run(task, adapter)
'''
UNSCORED_JUDGE = JUDGE + '''
from hermit.task.verify import Unscored

_score = score

def score(task, output):
    if (output.extra or {}).get("unscored"):
        raise Unscored("the rollout is not the agent's result")
    return _score(task, output)
'''


def unscored_run(tmp: Path, evolver: str, params: dict, broken: list[str], monkeypatch) -> Config:
    config = make_run(tmp, evolver, params)
    (tmp / "pipeline.py").write_text(UNSCORED_PIPELINE)
    (tmp / "judge.py").write_text(UNSCORED_JUDGE)
    monkeypatch.setenv("TOY_BROKEN", ",".join(broken))
    return config


@pytest.mark.parametrize("broken", [["t01", "t09"],                                     # some train and val tasks
                                    ["t08", "t09", "t10", "t11"],                       # the whole validation set
                                    [f"t{i:02d}" for i in range(12)]])                  # every train and val task
def test_gepa_leaves_unscored_runs_out_of_its_minibatch_validation_and_front(tmp_path, monkeypatch, broken):
    """An unscored run is no score: the minibatch and the child's comparison are over the scored tasks, validation
    scores are the scored tasks', the front over the tasks some candidate has a score for; a minibatch or a validation
    set with none scored neither crashes the step nor scores 0."""
    pytest.importorskip("gepa")
    config = unscored_run(tmp_path, "gepa", {}, broken, monkeypatch)
    summary, _ = train(config)
    run = tmp_path / "runs" / "gepa-toy"
    steps = [json.loads(l) for l in (run / "steps.jsonl").read_text().splitlines()]
    assert summary["steps"] == 4 and all(s["status"] == "done" for s in steps)
    state = json.loads((run / "workspace" / "state" / "gepa.json").read_text())
    for c in state["pool"]:                                   # no unscored task has a validation score
        assert not set(c["val"]) & set(broken)
    for s in state["steps"]:
        assert not set(s["minibatch"]) & set(broken) and not set(s.get("child_minibatch") or {}) & set(broken)
    for s in steps:                                           # the step's mean is of its scored rollouts
        assert set(s["rollout"]["unscored"]) == set(s["tasks"]) & set(broken)
        assert not set(s["rollout"]["scores"]) & set(broken)
        assert (s["rollout"]["mean_score"] is None) == (set(s["tasks"]) <= set(broken))
    if len(broken) == 12:
        assert all(s["outcome"].startswith("skipped: no task") for s in state["steps"])
        assert len(state["pool"]) == 1 and "none scored" in summary["finalize"]
    elif "t01" in broken:
        assert len(state["pool"]) >= 2                        # it still learns from the scored tasks


@pytest.mark.parametrize("broken", [["t01", "t09"], ["t08", "t09", "t10", "t11"],
                                    [f"t{i:02d}" for i in range(12)]])
def test_skillopt_leaves_unscored_runs_out_of_its_reflection_and_gate(tmp_path, monkeypatch, broken):
    """An unscored run is no failure to reflect on and no score of a skill's: a validation set with none scored leaves
    the step's update undone (no baseline to gate against) without crashing, and finalize keeps the adapter."""
    pytest.importorskip("skillopt")
    config = unscored_run(tmp_path, "skillopt", {"analyst_workers": 2, "minibatch_size": 2, "merge_batch_size": 2,
                                                 "slow_update_samples": 4, "total_steps": 4}, broken, monkeypatch)
    summary, _ = train(config)
    run = tmp_path / "runs" / "skillopt-toy"
    steps = [json.loads(l) for l in (run / "steps.jsonl").read_text().splitlines()]
    assert summary["steps"] == 4 and all(s["status"] == "done" for s in steps)
    state = json.loads((run / "workspace" / "state" / "skillopt.json").read_text())
    actions = [h["action"] for h in state["history"]]
    if set(broken) >= {"t08", "t09", "t10", "t11"}:           # no validation task scored: nothing gated
        assert actions == ["skip_unscored_baseline"] * 4 and state["current_score"] is None
        assert not state["cache"] and "current adapter" in summary["finalize"]
    else:
        assert actions[0] in ("accept_new_best", "accept") and state["best_score"] == 1.0
        assert all(f"RULE_{k}" in (run / "checkout" / "ADAPTER.md").read_text() for k in KINDS)


def test_eval_leaves_unscored_runs_out_of_its_mean_and_counts_them(tmp_path, monkeypatch):
    """hermit eval: an unscored run counts in errors and unscored, never as 0 in mean_score (mean_all keeps that
    figure); every run unscored: no mean, no crash, the card's table says so."""
    config = unscored_run(tmp_path, "gepa", {}, ["t12", "t13"], monkeypatch)
    summary = evaluate(config, "none", log=lambda *_: None)
    assert (summary["errors"], summary["unscored"], summary["scored"]) == (2, 2, 2)
    assert summary["mean_score"] == 0.0 and summary["mean_all"] == 0.0 and summary["solved_once"] == 0.0
    rows = [json.loads(l) for l in (tmp_path / "runs" / "gepa-toy" / "eval" / "none" / "results.jsonl")
            .read_text().splitlines()]
    assert sorted(r["id"] for r in rows if r.get("unscored")) == ["t12", "t13"]
    from hermit.harbor.report import report
    figures = report(tmp_path / "runs" / "gepa-toy" / "eval" / "none")
    assert figures["finished"] and figures["infra"] == 2 and figures["mean_score"] == 0.0
    monkeypatch.setenv("TOY_BROKEN", "t12,t13,t14,t15")
    summary = evaluate(config, "none", log=lambda *_: None)
    assert summary["mean_score"] is None and summary["solved_once"] is None and summary["unscored"] == 4
    assert report(tmp_path / "runs" / "gepa-toy" / "eval" / "none")["finished"]


def test_skillopt_gates_and_promotes_on_the_tasks_scored_for_every_skill_compared():
    """Paired: a candidate scored 1 on the one task it was scored on, against a current skill scored 1 there and 0 on
    a task the candidate's environment failed on, is no better (1 vs 1), though its own mean (1.0) beats the current's
    (0.5); with no task scored for all, it is rejected."""
    pytest.importorskip("skillopt")
    from skillopt.utils import skill_hash
    from hermit.agent.evolver.methods.skillopt.evolver import SkillOptEvolver
    cand, cur = "candidate skill", "current skill"
    st = {"cache": {skill_hash(cand): {"hard": 1.0, "soft": 1.0, "tasks": {"a": [1.0, 1.0]}},
                    skill_hash(cur): {"hard": 0.5, "soft": 0.5, "tasks": {"a": [1.0, 1.0], "b": [0.0, 0.0]}}},
          "current_score": 0.5, "best_skill": cur, "best_score": 0.5, "best_step": 0}
    evolver = SkillOptEvolver.__new__(SkillOptEvolver)
    gate, paired = evolver._gate(st, {}, cand, cur, 3)
    assert paired == 1 and gate.action == "reject"
    st["cache"][skill_hash(cand)]["tasks"] = {"c": [1.0, 1.0]}
    assert evolver._gate(st, {}, cand, cur, 3) == (None, 0)
    st["cache"][skill_hash(cand)]["tasks"] = {"a": [1.0, 1.0], "b": [1.0, 1.0]}
    gate, paired = evolver._gate(st, {}, cand, cur, 3)
    assert paired == 2 and gate.action == "accept_new_best"
    assert evolver._versus(st, {}, cand, cur) == (1.0, 0.5, 2)


def test_gepa_ranks_candidates_on_the_tasks_scored_for_every_one():
    """A candidate whose environment failed on a task its rival lost is not ranked above it for that alone."""
    pytest.importorskip("gepa")
    from hermit.agent.evolver.methods.gepa.evolver import _common, _mean, _on
    pool = [{"val": {"a": 1.0, "b": 0.0}}, {"val": {"a": 1.0}}, {"val": {}}]
    common = _common(pool)
    assert common == {"a"} and _mean(_on(pool[0]["val"], common)) == _mean(_on(pool[1]["val"], common)) == 1.0
    assert _mean(pool[1]["val"]) > _mean(pool[0]["val"])        # unpaired, the failed task would have ranked it first
    assert _common([{"val": {}}]) == set() and _on({"a": 1.0}, set()) == {"a": 1.0}
