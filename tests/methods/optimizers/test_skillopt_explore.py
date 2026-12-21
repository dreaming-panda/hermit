"""skillopt_explore: SkillOpt with an experimenting learner (a registry of written tasks, launches within a cap),
through the Trainer on the toy task (test_optimizer_evolvers), with a scripted model for SkillOpt's own calls and a
scripted learner session in place of the CLI (no network, no model)."""
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import traceback
from types import SimpleNamespace

import pytest
import yaml

from hermit.agent.evolver.methods.skillopt_explore.evolver import SkillOptExploreEvolver
from hermit.trainer import probes
from hermit.trainer.trainer import Trainer
from test_optimizer_evolvers import KINDS, TEMPLATE, ScriptedModel, make_run

TRAIN = [f"t{i:02d}" for i in range(8)]
HIDDEN = [f"t{i:02d}" for i in range(8, 16)]          # validation and test
VERIFIED = ("Worked out from the task's own statement: the rule for this kind is RULE_<kind>, so a correct run answers "
            "'done'; substituting the other answers into the statement fails the stated condition, and the blank and "
            "boundary cases give nothing to score.")
CHECK = """#!/bin/bash
if [ "$(cat "$PROBE_OUTPUT")" = "done" ]; then echo '{"reward": 1, "feedback": "solved"}' > "$PROBE_REWARD"
else echo '{"reward": 0, "feedback": "unsure"}' > "$PROBE_REWARD"; fi
"""
PARAMS = {"analyst_workers": 2, "minibatch_size": 2, "merge_batch_size": 2, "slow_update_samples": 4,
          "total_steps": 4, "backend": "opencode", "web_search": False}


def session(script, again=None):
    """A stand-in for the learner's CLI: `script(tools, root, prompt, step)` drives the harness's tools; when the
    Evolver tells the session, in the same session, what it left, `again(tools, root, prompt)` (default: nothing)."""
    calls = []

    def cli(backend, settings, prompt, environment, tools, session=None):
        root = Path(environment.workspace)
        calls.append({"prompt": prompt, "root": root, "resumed": session})
        try:
            if session is None:
                step = int(re.search(r"This is step (\d+)", prompt).group(1))
                _never_hidden(root, prompt)
                script({t.name: t for t in tools}, root, prompt, step)
            elif again is not None:
                again({t.name: t for t in tools}, root, prompt)
        except Exception:                     # the Evolver records a session's failure and goes on: kept for the test
            calls.append({"error": traceback.format_exc()})
            raise
        return SimpleNamespace(usage=[], exit_code=0, extra={}, timed_out=False, session="learner-session",
                               trajectory=[])
    return cli, calls


def _never_hidden(root: Path, prompt: str) -> None:
    """The learner's whole view (its directory, the training view copied in) names no validation or test task."""
    texts = [prompt] + [f.read_text(errors="replace") for f in root.rglob("*") if f.is_file()]
    for text in texts:
        for tid in HIDDEN:
            assert tid not in text, f"{tid} reached the learner"
        assert "Toy task 8 " not in text and "Toy task 12 " not in text


def rules_edit(root: Path) -> None:
    """The edit the evidence supports: the rules the grader's feedback names (in the runs launched this step and the
    earlier steps' batches)."""
    texts = [f.read_text() for f in [*root.glob("launches/*.md"), *root.glob("evidence/step_*/*.md")]]
    skill = (root / "skill" / "ADAPTER.md").read_text()
    rules = sorted({w.rstrip(".") for t in texts for w in t.split() if w.startswith("RULE_")} - set(skill.split()))
    (root / "edits.json").write_text(json.dumps({"rationale": "the grader names the rules",
                                                 "edits": [{"op": "append", "content": f"- {r}"} for r in rules]}))


def batch_before(root: Path, step: int) -> list:
    """The step's batch in its learning material when the session starts (root: <run>/workspace/scratch/explore)."""
    tasks = root.parents[2] / "learning_material" / f"step_{step:04d}" / "tasks"
    return sorted(f.stem for f in tasks.glob("*.json"))


def launch_kinds(tools, root, prompt, step):
    """A learner that launches one task of each kind with the current skill (the batch), then edits."""
    assert batch_before(root, step) == []                     # no batch was run before the session
    out = tools["launch"](task_ids=["t00", "t01", "t02", "t03"])
    assert [r["status"] for r in out["results"]] == ["ok"] * 4 and out["launches_left"] == 0
    rules_edit(root)


def run(tmp_path, monkeypatch, script, **params):
    cli, calls = session(script)
    monkeypatch.setattr(SkillOptExploreEvolver, "_cli", staticmethod(cli))
    config = make_run(tmp_path, "skillopt_explore", {**PARAMS, **params})
    trainer = Trainer(config, log=lambda *_: None)
    trainer.llm = ScriptedModel()
    summary = trainer.train()
    errors = [c["error"] for c in calls if "error" in c]
    assert not errors, errors[0]
    return summary, calls, tmp_path / "runs" / "skillopt_explore-toy", config


def spec(name, base="t00", check=CHECK, **more):
    kind = KINDS[int(base[1:]) % 4] if base[1:].isdigit() else "ALPHA"
    return {"base_task": base, "name": name, "instruction": f"Toy task again of kind {kind}.",
            "check": check, "reference": "done", "verification": VERIFIED,
            "rationale": "does the agent follow the rule on a fresh wording?", **more}


def test_learner_registers_launches_and_edits(tmp_path, monkeypatch):
    pytest.importorskip("skillopt")
    seen = {}

    def script(tools, root, prompt, step):
        listed = tools["list_tasks"]()
        assert {t["id"] for t in listed["original"]["tasks"]} == set(TRAIN)
        assert (root / "train" / "t00" / "instruction.md").is_file()
        if step == 1:
            for bad, why in (("t09", "not a training task"), ("t13", "not a training task"),
                             ("nope", "not a training task")):
                with pytest.raises(ValueError, match=why):
                    tools["register_task"](spec=spec("bad", base=bad))
            with pytest.raises(ValueError, match="does not parse"):
                tools["register_task"](spec=spec("bad", check="if then fi ((("))
            with pytest.raises(ValueError, match="tests/ or solution/"):
                tools["register_task"](spec=spec("bad", check="cat /solution/answer.txt\n"))
            with pytest.raises(ValueError, match="rationale"):
                tools["register_task"](spec={**spec("bad"), "rationale": ""})
            for short in ("", "it is C"):                  # no worked verification: refused before anything runs
                with pytest.raises(ValueError, match="needs its verification"):
                    tools["register_task"](spec={**spec("bad"), "verification": short})
            assert tools["register_task"](spec=spec("rule-probe"))["id"] == "probe:rule-probe@v1"
            with pytest.raises(ValueError, match="update_task"):
                tools["register_task"](spec=spec("rule-probe"))
            assert batch_before(root, 1) == []                # the Trainer ran no batch before the session
            assert "Training tasks not yet run this epoch: " in prompt and "t00" in prompt
            out = tools["launch"](task_ids=["t00", "probe:rule-probe@v1", "t09", "t13", "zzz"])
            by = {r["id"]: r for r in out["results"]}
            assert by["t00"]["kind"] == "original" and by["t00"]["status"] == "ok" and by["t00"]["reward"] == 0.0
            # the step's batch, in its material: the original and the written task, scored by its check
            assert by["t00"]["batch"] and batch_before(root, 1) == ["probe-rule-probe-v1", "t00"]
            assert by["probe:rule-probe@v1"]["written"] and by["probe:rule-probe@v1"]["status"] == "ok"
            assert by["probe:rule-probe@v1"]["batch"]
            assert by["probe:rule-probe@v1"]["reward"] == 0.0 and "unsure" in by["probe:rule-probe@v1"]["feedback"]
            again = tools["launch"](task_ids=["probe:rule-probe@v1"])["results"][0]
            assert again["status"] == "rejected" and "batch already" in again["reason"]
            assert all(by[t]["status"] == "rejected" for t in ("t09", "t13", "zzz"))
            assert out["launches_left"] == 4 - 2
            again = tools["launch"](task_ids=["t00"])["results"][0]
            assert again["status"] == "rejected" and "batch already" in again["reason"]
            text = tools["read_trajectory"](handle=by["t00"]["handle"])["text"]
            assert "training task t00" in text and "INCORRECT" in text
            (root / "edits.json").write_text(json.dumps({"edits": [{"op": "append", "content": "- RULE_ALPHA"}]}))
            candidate = tools["launch"](task_ids=["probe:rule-probe"], skill="candidate")["results"][0]
            assert candidate["reward"] == 1.0 and not candidate["batch"]           # evidence only
            seen["step1"] = tools["budget"]()
            rules_edit(root)
            return
        elif step == 2:
            assert "t00" not in prompt.split("not yet run this epoch:")[1].splitlines()[0]
            listed = tools["list_tasks"]()
            [entry] = listed["registered"]
            assert entry["versions"][0]["launches"] == 2 and entry["versions"][0]["rewards"] == [0.0, 1.0]
            assert entry["versions"][0]["batch_scores"] == [0.0]
            assert "`probe:rule-probe@v1` (base t00; batch scores so far: 0)" in prompt
            with pytest.raises(ValueError, match="needs its verification anew"):
                tools["update_task"](id="probe:rule-probe", spec={"instruction": "Again, kind ALPHA.",
                                                                  "rationale": "sharper"})
            assert tools["update_task"](id="probe:rule-probe", spec={"instruction": "Again, kind ALPHA.",
                                                                     "verification": VERIFIED,
                                                                     "rationale": "sharper"})["id"] == \
                "probe:rule-probe@v2"
            out = tools["launch"](task_ids=["probe:rule-probe@v1", "probe:rule-probe@v2"])
            assert out["results"][0]["status"] == "rejected" and "superseded" in out["results"][0]["reason"]
            assert out["results"][1]["status"] == "ok"
        elif step == 3:
            tools["retire_task"](id="probe:rule-probe@v2", reason="answered")
            out = tools["launch"](task_ids=["probe:rule-probe"])
            assert out["results"][0]["status"] == "rejected" and "retired" in out["results"][0]["reason"]
            assert tools["list_tasks"]()["retired"][0]["name"] == "rule-probe"
        tools["launch"](task_ids=["t00", "t01", "t02", "t03"])
        rules_edit(root)

    summary, calls, rundir, config = run(tmp_path, monkeypatch, script)
    assert summary["steps"] == 4 and len([c for c in calls if c.get("resumed") is None and "prompt" in c]) == 4
    assert seen["step1"]["used"] == 3 and seen["step1"]["launches_this_step"] == 4
    assert seen["step1"]["launches_left"] == 1 and seen["step1"]["used_by_kind"] == {"original": 1, "registered": 2}
    state = json.loads((rundir / "workspace" / "state" / "skillopt.json").read_text())
    first = state["history"][0]
    assert first["proposal"] == "learner" and first["action"] in ("accept_new_best", "accept")
    # the session left one launch: told so in the same session, then filled with an original task
    assert first["explore"]["reprompts"] == 3 and len(first["explore"]["filled"]) == 1
    assert first["explore"]["original"]["launched"] == 2 and first["explore"]["registered"]["launched"] == 2
    assert first["explore"]["rollouts"] == {"batch": 2, "batch_written": 1, "candidate": 0, "registered": 2,
                                            "total": 4, "seeded": 0, "filled": 1}
    assert first["explore"]["batch_scores"]["written"] == [0.0] and first["explore"]["written_most"] == 2
    assert first["explore"]["registry"]["registered"] == ["probe:rule-probe@v1"]
    assert "selection_hard" in first                          # SkillOpt's validation gate ran on the learner's edit
    registry = state["explore"]["registry"]["rule-probe"]
    assert [v["id"] for v in registry["versions"]] == ["probe:rule-probe@v1", "probe:rule-probe@v2"]
    assert registry["retired"] and registry["versions"][0]["step"] == 1 and registry["versions"][1]["step"] == 2
    # the written tasks: under the run's registry, calibrated, the check only there; the current skill's run scored
    v1 = rundir / "registry" / "probe-rule-probe-v1"
    assert json.loads((v1 / "provenance.json").read_text())["rationale"].startswith("does the agent")
    calibration = json.loads((v1 / "calibration.json").read_text())
    assert calibration["calibrated"] and calibration["runs"]["reference"]["reward"] == 1.0
    assert calibration["runs"]["blank"]["reward"] == 0.0
    record = json.loads((v1 / "runs" / "step_0001" / "record.json").read_text())
    assert record["scored"] is True and record["input"]["question"].startswith("Toy task again")
    assert "done" not in json.dumps(record["input"])                       # the reference never reaches the agent
    assert json.loads((v1 / "runs" / "step_0001-2" / "record.json").read_text())["scored"] is False   # candidate
    # the step's batch is what the learner launched with the current skill: its rollouts, its material, its coverage
    steps = [json.loads(l) for l in (rundir / "steps.jsonl").read_text().splitlines()]
    batch = sorted(["t00", *first["explore"]["filled"]])
    assert sorted(steps[0]["tasks"]) == batch and steps[0]["written_tasks"] == ["probe-rule-probe-v1"]
    assert sorted(steps[0]["rollout"]["scores"]) == sorted([*batch, "probe-rule-probe-v1"])
    assert steps[0]["batch"] == "launched" and steps[0]["coverage"] == {"epoch_tasks_run": 2, "training_tasks": 8,
                                                                         "step_batch": 2, "written_tasks": 1}
    written = {"probe-rule-probe-v1", "probe-rule-probe-v2"}
    assert all(len(s["tasks"]) <= 4 and set(s["rollout"]["scores"]) <= set(TRAIN) | written for s in steps)
    index = [json.loads(l) for l in (rundir / "learning_material" / "index.jsonl").read_text().splitlines()]
    assert [i["step"] for i in index] == [1, 2, 3, 4] and index[0]["tasks"] == 3
    material = {f.stem for f in (rundir / "learning_material").rglob("tasks/*.json")}
    assert material <= set(TRAIN) | written and "probe-rule-probe-v1" in material
    for entry in state["cache"].values():
        assert set(entry["tasks"]) <= {f"t{i:02d}" for i in range(8, 12)}
    assert json.loads((rundir / "step_0001" / "step_result.json").read_text())["extra"]["launches"]["cap"] == 4
    launches = (rundir / "step_0001" / "output" / "launches.jsonl").read_text().splitlines()
    assert len(launches) == 4 and all(json.loads(l)["step"] == 1 for l in launches)
    tools_log = (rundir / "tools.jsonl").read_text()
    assert '"tool": "launch"' in tools_log and '"tool": "register_task"' in tools_log
    assert '"tool": "calibrate_task"' in tools_log
    assert '"tool": "run_written_tasks"' in tools_log and '"tool": "run_batch"' in tools_log
    final = (rundir / "checkout" / "ADAPTER.md").read_text()
    assert all(f"RULE_{k}" in final for k in KINDS)


def test_the_learners_launches_are_the_batch_and_the_epochs_coverage_is_recorded(tmp_path, monkeypatch):
    pytest.importorskip("skillopt")
    summary, _, rundir, config = run(tmp_path, monkeypatch, launch_kinds)
    steps = [json.loads(l) for l in (rundir / "steps.jsonl").read_text().splitlines()]
    assert [s["tasks"] for s in steps] == [["t00", "t01", "t02", "t03"]] * 4     # the same four, each step
    assert [s["coverage"]["epoch_tasks_run"] for s in steps] == [4, 4, 4, 4]   # half the split, never carried over
    assert [s["epoch"] for s in steps] == [1, 1, 2, 2] and [s["epoch_end"] for s in steps] == [False, True] * 2
    state = json.loads((rundir / "workspace" / "state" / "skillopt.json").read_text())
    assert all(h["explore"]["rollouts"]["total"] <= 4 for h in state["history"])
    assert state["history"][1]["slow_update"] == "inject_placeholder"         # SkillOpt's epoch end, as before
    assert all(f"RULE_{k}" in (rundir / "checkout" / "ADAPTER.md").read_text() for k in KINDS)


def test_seed_batch_runs_skillopts_batch_before_the_first_step_only(tmp_path, monkeypatch):
    pytest.importorskip("skillopt")
    seen = {}

    def script(tools, root, prompt, step):
        seen[step] = (batch_before(root, step), tools["budget"]()["launches_left"])
        if step == 1:
            assert "already holds 4 tasks" in prompt
            out = tools["launch"](task_ids=["t04"])
            assert out["results"][0]["status"] == "rejected" and "no launch left" in out["results"][0]["reason"]
        rules_edit(root)
    run(tmp_path, monkeypatch, script, seed_batch=True)
    assert len(seen[1][0]) == 4 and seen[1][1] == 0
    assert seen[2] == ([], 4) and seen[3] == ([], 4)


def test_the_registry_survives_a_resume(tmp_path, monkeypatch):
    pytest.importorskip("skillopt")

    def first(tools, root, prompt, step):
        if not tools["list_tasks"]()["registered"]:
            tools["register_task"](spec=spec("kept"))
        rules_edit(root)
    _, _, rundir, config = run(tmp_path, monkeypatch, first)
    (rundir / "summary.json").unlink()                     # as if the run stopped before it finished
    later = {}

    def second(tools, root, prompt, step):
        later["registered"] = [r["id"] for r in tools["list_tasks"]()["registered"]]
        later["launch"] = tools["launch"](task_ids=["probe:kept@v1"])["results"][0]["status"]
    cli, _ = session(second)
    monkeypatch.setattr(SkillOptExploreEvolver, "_cli", staticmethod(cli))
    config.data["trainer"]["epochs"] = 3
    trainer = Trainer(config, log=lambda *_: None)
    trainer.llm = ScriptedModel()
    assert trainer.train()["steps"] == 6
    assert not [c for c in _ if "error" in c]
    assert later == {"registered": ["probe:kept@v1"], "launch": "ok"}


# a check that is calibrated (1 on the reference "done", 0 on a blank run) but breaks on any other answer
def _breaks_otherwise(tail: str) -> str:
    return ('o=$(cat "$PROBE_OUTPUT")\nif [ "$o" = "done" ]; then echo \'{"reward": 1}\' > "$PROBE_REWARD"\n'
            'elif [ -z "$o" ]; then echo \'{"reward": 0}\' > "$PROBE_REWARD"\nelse ' + tail + '\nfi\n')


def test_calibration_refuses_a_check_that_cannot_score(tmp_path, monkeypatch):
    pytest.importorskip("skillopt")
    out = {}

    def script(tools, root, prompt, step):
        if step != 1:
            return
        for name, check, why in (
                ("crash", "exit 3\n", "the check failed on the reference run"),
                ("silent", "echo nothing\n", "wrote no reward file"),
                ("always", "echo '{\"reward\": 1}' > \"$PROBE_REWARD\"\n", "passes a run that did nothing"),
                ("never", "echo '{\"reward\": 0}' > \"$PROBE_REWARD\"\n", "does not accept the reference")):
            with pytest.raises(ValueError, match=why):
                tools["register_task"](spec=spec(name, check=check))
        with pytest.raises(ValueError, match="does not accept the reference"):
            tools["register_task"](spec={**spec("wrong-reference"), "reference": "maybe"})
        out["listed"] = tools["list_tasks"]()["registered"]
    _, _, rundir, _ = run(tmp_path, monkeypatch, script)
    assert out["listed"] == []                                 # nothing refused is kept
    said = json.loads((rundir / "registry" / "probe-always-v1" / "calibration.json").read_text())
    assert not said["calibrated"] and said["runs"]["blank"]["reward"] == 1.0


def test_the_cap_covers_both_kinds_and_check_failures_are_neither(tmp_path, monkeypatch):
    pytest.importorskip("skillopt")
    out = {}

    def script(tools, root, prompt, step):
        if step != 1:
            return
        tools["register_task"](spec=spec("crash", check=_breaks_otherwise("exit 3")))
        tools["register_task"](spec=spec("silent", check=_breaks_otherwise("echo nothing")))
        tools["register_task"](spec=spec("bad-reward", check=_breaks_otherwise(
            "echo '{\"reward\": 0.5}' > \"$PROBE_REWARD\"")))
        out["first"] = tools["launch"](task_ids=["probe:crash", "probe:silent", "t01"])
        out["second"] = tools["launch"](task_ids=["probe:bad-reward", "t02"])
        out["budget"] = tools["budget"]()
    _, _, rundir, _ = run(tmp_path, monkeypatch, script, max_launches_per_step=4, max_written_launches=4)
    statuses = [r["status"] for r in out["first"]["results"]]
    assert statuses == ["check_failed", "check_failed", "ok"]
    assert all(r["reward"] is None and not r["batch"] for r in out["first"]["results"][:2])
    second = out["second"]["results"]
    assert second[0]["status"] == "check_failed"
    assert second[1]["status"] == "rejected" and "no launch left" in second[1]["reason"]
    assert out["budget"]["launches_left"] == 0
    steps = [json.loads(l) for l in (rundir / "steps.jsonl").read_text().splitlines()]
    assert "written_tasks" not in steps[0]                     # a run whose check failed is no rollout


def test_written_tasks_take_at_most_their_share(tmp_path, monkeypatch):
    pytest.importorskip("skillopt")
    out = {}

    def script(tools, root, prompt, step):
        if step != 1:
            return
        for name in ("a", "b", "c"):
            tools["register_task"](spec=spec(name))
        out["launch"] = tools["launch"](task_ids=["probe:a", "probe:b", "probe:c"])
        out["budget"] = tools["budget"]()
    run(tmp_path, monkeypatch, script)
    assert [r["status"] for r in out["launch"]["results"]] == ["ok", "ok", "rejected"]
    assert "at most 2 of the step's 4" in out["launch"]["results"][2]["reason"]
    assert out["budget"]["written_left"] == 0 and out["budget"]["originals_left"] == 2


def test_nothing_launched_runs_the_default_batch_and_no_edit_skillopts_reflection(tmp_path, monkeypatch):
    pytest.importorskip("skillopt")
    _, _, rundir, _ = run(tmp_path, monkeypatch, lambda tools, root, prompt, step: None)
    state = json.loads((rundir / "workspace" / "state" / "skillopt.json").read_text())
    first = state["history"][0]
    assert first["proposal"] == "fallback_skillopt" and "n_failure_patches" in first   # SkillOpt's reflection ran
    assert len(first["explore"]["filled"]) == 4 and first["explore"]["rollouts"]["filled"] == 4
    steps = [json.loads(l) for l in (rundir / "steps.jsonl").read_text().splitlines()]
    assert sorted(steps[0]["tasks"]) == sorted(first["explore"]["filled"])
    assert sorted(steps[0]["tasks"] + steps[1]["tasks"]) == TRAIN                 # the epoch's order, as SkillOpt
    (tmp_path / "off").mkdir()
    _, _, rundir, _ = run(tmp_path / "off", monkeypatch, lambda tools, root, prompt, step: None, fallback_batch=False)
    state = json.loads((rundir / "workspace" / "state" / "skillopt.json").read_text())
    assert state["history"][0]["proposal"] == "none" and state["history"][0]["action"] == "skip_no_patches"
    steps = [json.loads(l) for l in (rundir / "steps.jsonl").read_text().splitlines()]
    assert all(len(s["tasks"]) == 4 for s in steps)                      # the batch is filled all the same


# ---------- the written task itself (hermit.trainer.probes) ----------

def test_validation_refuses_escapes_and_hidden_material():
    train = {"t00"}
    ok = probes.validate({**spec("fine"), "reference": {"src/a.py": "x = 1\n"}}, train, local=False)
    assert ok["check"] == CHECK and ok["reference"] == {"src/a.py": "x = 1\n"}
    assert probes.validate(spec("fine"), train, local=True)["reference"] == "done"
    for bad, local, why in (({"reference": ""}, True, "reference"), ({"reference": {"a": "b"}}, True, "reference"),
                            ({"reference": "done"}, False, "reference"),
                            ({"reference": {"tests/x.py": "y"}}, False, "never under tests/"),
                            ({"reference": {"../x.py": "y"}}, False, "without '..'")):
        with pytest.raises(ValueError, match=why):
            probes.validate({**spec("fine"), **bad}, train, local=local)
        assert "reference" not in probes.validate(spec("fine"), train, local=True)["instruction"]
    for bad, why in (({"base_task": "t09"}, "not a training task"),
                     ({"files": {"../up.txt": "x"}}, "without '..'"),
                     ({"files": {"/etc/passwd": "x"}}, "without '..'"),
                     ({"files": {"tests/test_x.py": "x"}}, "never under tests/"),
                     ({"check": "import os(\n", }, "does not parse"),
                     ({"check": "#!/usr/bin/env python3\nprint(\n"}, "does not compile"),
                     ({"check": "bash /tests/test.sh\n"}, "tests/ or solution/"),
                     ({"instruction": "Read ../solution/solve.sh first."}, "tests/ or solution/"),
                     ({"name": "Bad Name"}, "name")):
        with pytest.raises(ValueError, match=why):
            probes.validate({**spec("fine"), "reference": {"a.txt": "x"}, **bad}, train, local=False)
    with pytest.raises(ValueError, match="files are given only"):
        probes.validate({**spec("fine"), "files": {"a.txt": "x"}}, train, local=True)


def _base(tmp_path: Path) -> Path:
    base = tmp_path / "tasks" / "fix-the-bug"
    for d in ("environment", "tests", "solution"):
        (base / d).mkdir(parents=True)
    (base / "task.toml").write_text('[metadata]\ncategory = "x"\n\n[verifier]\ntimeout_sec = 60\n\n'
                                    '[verifier.env]\nGRADER_KEY = "${GRADER_KEY}"\n\n[agent]\ntimeout_sec = 600\n')
    (base / "instruction.md").write_text("Fix the bug.\n")
    (base / "environment" / "Dockerfile").write_text("FROM python:3.12\n")
    (base / "tests" / "test.sh").write_text("echo hidden\n")
    (base / "solution" / "solve.sh").write_text("echo answer\n")
    return base


def test_a_harbor_written_task_has_only_its_own_check(tmp_path):
    from hermit.task import Task
    base = _base(tmp_path)
    task = probes.harbor_task(probes.validate({**spec("p", check=CHECK), "files": {"src/a.txt": "x"},
                                               "reference": {"src/a.txt": "fixed"}}, {"t00"}, local=False),
                              Task("t00", {"id": "t00", "instruction": "Fix the bug.\n", "harbor_task": base.name}),
                              base, tmp_path / "registry" / "probe-p-v1", "probe-p-v1", "score")
    where = Path(task.private["task_dir"])
    assert where.name == base.name and task.public["instruction"].startswith("Toy task again")
    assert (where / "instruction.md").read_text().startswith("Toy task again")
    assert (where / "environment" / "Dockerfile").is_file()
    assert sorted(p.name for p in (where / "tests").iterdir()) == ["check", "test.sh"]
    assert (where / "tests" / "check").read_text() == CHECK
    assert not (where / "solution").exists()
    assert "GRADER_KEY" not in (where / "task.toml").read_text() and "timeout_sec = 600" in \
        (where / "task.toml").read_text()
    assert '"score"' in (where / "tests" / "test.sh").read_text()
    assert "fixed" not in "".join(f.read_text(errors="replace") for f in where.rglob("*") if f.is_file())


def test_calibration_runs_put_the_reference_or_nothing_in_place_of_the_agent(tmp_path):
    seen = []

    class Env:
        def upload(self, source, target):
            seen.append((target, Path(source).read_text()))
    spec_ = {"files": {"data/in.csv": "a,b\n"}, "reference": {"src/fix.py": "fixed\n"}}
    reference = probes.ReferencePipeline({"p": spec_}, {"p": tmp_path}, blank=False)
    out = reference({"id": "p"}, None, environment=Env())
    assert seen == [("data/in.csv", "a,b\n"), ("src/fix.py", "fixed\n")] and out.cost_usd == 0.0
    seen.clear()
    probes.ReferencePipeline({"p": spec_}, {"p": tmp_path}, blank=True)({"id": "p"}, None, environment=Env())
    assert seen == [("data/in.csv", "a,b\n")]                  # the task as the agent finds it
    text = {"q": {"reference": "<answer>C</answer>"}}
    assert probes.ReferencePipeline(text, {}, blank=False)({"id": "q"}, None).output == "<answer>C</answer>"
    assert probes.ReferencePipeline(text, {}, blank=True)({"id": "q"}, None).output == ""


@pytest.mark.parametrize("check, reward, failed", [
    ('echo \'{"reward": 1, "feedback": "yes"}\' > "$PROBE_REWARD"\n', 1, 0),
    ('echo \'{"reward": 0}\' > "$PROBE_REWARD"\n', 0, 0),
    ("exit 2\n", 0, 1),
    ("true\n", 0, 1),
    ('echo \'{"reward": 0.5}\' > "$PROBE_REWARD"\n', 0, 1),
    ('#!/usr/bin/env python3\nimport json, os\njson.dump({"reward": 1}, open(os.environ["PROBE_REWARD"], "w"))\n', 1, 0),
])
def test_the_wrapper_reads_the_check(tmp_path, check, reward, failed):
    if shutil.which("bash") is None:
        pytest.skip("no bash")
    tests, logs = tmp_path / "tests", tmp_path / "logs"
    tests.mkdir()
    (tests / "test.sh").write_text(probes.wrapper("reward"))
    (tests / "check").write_text(check)
    done = subprocess.run(["bash", str(tests / "test.sh")], env={**os.environ, "PROBE_LOGS": str(logs)},
                          capture_output=True, text=True)
    assert done.returncode == 0
    said = json.loads((logs / "reward.json").read_text())
    assert said == {"reward": reward, "probe_check_failed": failed}
    if failed:
        assert "check_failed" in (logs / "feedback.txt").read_text()


def test_the_probe_judge_reads_the_verdict():
    from hermit.common import RunOutput
    from hermit.task import Task
    from hermit.task.verify import Unscored
    judge = probes.ProbeJudge({}, None)
    task = Task("probe-p-v1", {"id": "probe-p-v1"})

    def verdict(**v):
        return RunOutput(output=None, extra={"verified": {"status": "ok", **v}})
    ok = judge(task, verdict(rewards={"reward": 1.0, "probe_check_failed": 0.0},
                             feedback='{"reward": 1, "feedback": "it read the file"}\n--- check output (tail)\n'))
    assert ok.score == 1.0 and ok.feedback.startswith("it read the file") and not ok.extra["check_failed"]
    failed = judge(task, verdict(rewards={"reward": 0.0, "probe_check_failed": 1.0}, feedback="check_failed: 2"))
    assert failed.extra["check_failed"]
    assert judge(task, verdict(rewards=None, status="agent_error")).extra["check_failed"]
    with pytest.raises(Unscored):
        judge(task, RunOutput(output=None, extra={"verified": {"status": "infra"}, "unscored": "harbor_failed"}))


def test_files_are_uploaded_before_the_agent(tmp_path):
    seen = []

    class Env:
        def upload(self, source, target):
            seen.append((Path(source).read_text(), target))

    def pipeline(given, adapter, **kwargs):
        seen.append("agent")
        return "out"
    wrapped = probes.ProbePipeline(pipeline, {"p": {"data/in.csv": "a,b\n"}}, {"p": tmp_path})
    assert wrapped({"id": "p"}, None, environment=Env()) == "out"
    assert seen == [("a,b\n", "data/in.csv"), "agent"]


def test_a_launch_whose_environment_failed_is_given_back(tmp_path):
    from hermit.agent.evolver.base import Progress
    from hermit.agent.evolver.methods.skillopt_explore.evolver import Harness
    (tmp_path / "adapter").mkdir()
    (tmp_path / "adapter" / "ADAPTER.md").write_text("skill\n")
    for d in ("scratch", "output", "root"):
        (tmp_path / d).mkdir()
    rows = {"t00": {"id": "t00", "status": "judge_error", "judge": {"score": 0.0, "feedback": "infra"},
                    "unscored": "harbor_failed"},
            "t01": {"id": "t01", "status": "ok", "judge": {"score": 1.0, "feedback": "passed"}}}
    tools = {"run_batch": lambda task_ids: {"results": [rows[t] for t in task_ids]}}
    ctx = SimpleNamespace(tools=tools, params={"file": "ADAPTER.md"}, cancel=None, progress=Progress(1, 1, False),
                          workspace=SimpleNamespace(scratch=tmp_path / "scratch", output=tmp_path / "output",
                                                    adapter=tmp_path / "adapter",
                                                    learning_material=tmp_path / "material"))
    harness = Harness(SkillOptExploreEvolver(), ctx, tmp_path / "root",
                      {"tasks": [{"id": "t00"}, {"id": "t01"}], "kind": "local"}, 2, "skill\n", False, {})
    out = harness.launch(task_ids=["t00", "t01"])
    assert [r["status"] for r in out["results"]] == ["infra", "ok"]
    assert out["launches_left"] == 1 and harness.budget()["given_back_infra"] == 1
    assert harness.launch(task_ids=["t00"])["launches_left"] == 1         # infra again: given back again


# ---------- the acting agent's tools (skill-tools template) ----------

SKILL_TOOLS = Path(__file__).resolve().parents[3] / "hermit" / "adapter" / "templates" / "skill_tools"
TOOL_PIPELINE = '''
from pathlib import Path
from hermit.task import RunOutput

def run(task, adapter):
    root = Path(adapter) if adapter else None
    text = (root / "ADAPTER.md").read_text() if root else ""
    name = "rule_" + task["kind"].lower()
    exports = (root / "exports.yaml").read_text() if root and (root / "exports.yaml").is_file() else ""
    tool = root is not None and (root / "tools" / (name + ".py")).is_file() and name in exports
    answer = "done" if f"RULE_{task['kind']}" in text or tool else "unsure"
    return RunOutput(output=answer, messages=[{"role": "user", "content": task["question"]},
                                              {"role": "assistant", "content": answer}], cost_usd=0.0, tokens=0)
'''


def tool_code(kind: str, body: str = "") -> str:
    return f"def rule(text: str) -> dict:\n{body or '    return {}'.format(chr(123) + repr('rule') + ': ' + repr(kind) + chr(125))}\n"


def tool_edit(action: str, name: str, **more) -> dict:
    base = {"action": action, "name": name, "rationale": f"{name}: the agent misses this rule"}
    if action == "add":
        base.update(function="rule", description=f"The rule for {name}.", sample_input={"text": "x"},
                    input_schema={"type": "object", "properties": {"text": {"type": "string"}},
                                  "required": ["text"], "additionalProperties": False},
                    output_schema={"type": "object", "properties": {"rule": {"type": "string"}},
                                   "required": ["rule"]})
    return {**base, **more}


def write_tools(root: Path, edits: list, files: dict) -> None:
    for name, code in files.items():
        (root / "adapter" / "tools" / f"{name}.py").write_text(code)
    (root / "tool_edits.json").write_text(json.dumps({"tools": edits}))


def test_the_learner_adds_updates_and_removes_the_agents_tools(tmp_path, monkeypatch):
    pytest.importorskip("skillopt")
    seen = {}

    def script(tools, root, prompt, step):
        assert "## The agent's tools" in prompt and "check_tools" in tools
        if step == 1:
            write_tools(root, [tool_edit("add", "rule_alpha")], {"rule_alpha": tool_code("ALPHA")})
            seen["check"] = tools["check_tools"]()
            out = tools["launch"](task_ids=["t00"], skill="candidate")["results"][0]
            seen["candidate"] = out["reward"]                  # the candidate runs with its tool
        elif step == 2:
            assert (root / "adapter" / "tools" / "rule_alpha.py").is_file()       # the accepted tool, to edit
            write_tools(root, [tool_edit("update", "rule_alpha", description="ALPHA's rule, sharper."),
                               tool_edit("add", "rule_beta")], {"rule_beta": tool_code("BETA")})
        elif step == 3:
            write_tools(root, [tool_edit("remove", "rule_beta")], {})          # worse on validation: rejected
        tools["launch"](task_ids=["t00", "t01", "t02", "t03"])
        (root / "edits.json").write_text(json.dumps({"edits": []}))
    cli, calls = session(script)
    monkeypatch.setattr(SkillOptExploreEvolver, "_cli", staticmethod(cli))
    config = make_run(tmp_path, "skillopt_explore", {**PARAMS, "total_steps": 0, "use_slow_update": False,
                                                     "use_meta_skill": False})
    (tmp_path / "pipeline.py").write_text(TOOL_PIPELINE)
    config.data["template"] = str(SKILL_TOOLS)
    trainer = Trainer(config, log=lambda *_: None)
    trainer.llm = ScriptedModel()
    trainer.train()
    assert not [c["error"] for c in calls if "error" in c]
    assert seen["check"]["problems"] == [] and seen["check"]["smoke"] == {"rule_alpha": None}
    assert seen["candidate"] == 1.0
    rundir = tmp_path / "runs" / "skillopt_explore-toy"
    state = json.loads((rundir / "workspace" / "state" / "skillopt.json").read_text())
    actions = [(h["step"], h["action"], [(c["action"], c["name"]) for c in (h.get("tools") or {}).get("changes", [])])
               for h in state["history"]]
    assert actions[0] == (1, "accept_new_best", [("add", "rule_alpha")])
    assert actions[1] == (2, "accept_new_best", [("update", "rule_alpha"), ("add", "rule_beta")])
    assert actions[2][1] == "reject" and actions[2][2] == [("remove", "rule_beta")]
    final = rundir / "checkout"
    assert sorted(p.name for p in (final / "tools").iterdir()) == ["PROVENANCE.json", "rule_alpha.py", "rule_beta.py"]
    exports = yaml.safe_load((final / "exports.yaml").read_text())
    assert [t["name"] for t in exports["tools"]] == ["rule_alpha", "rule_beta"]
    assert exports["tools"][0]["description"] == "ALPHA's rule, sharper."
    history = json.loads((final / "tools" / "PROVENANCE.json").read_text())["rule_alpha"]["history"]
    assert [h["action"] for h in history] == ["add", "update"] and history[0]["step"] == 1
    assert "hermit-tools:" in (final / "ADAPTER.md").read_text()
    from hermit.spec import check_spec
    assert check_spec(final, SKILL_TOOLS, deploy=False).passed


def test_a_tool_change_is_checked_before_it_is_taken(tmp_path):
    from hermit.agent.evolver.methods.skillopt_explore import tools as learned
    scan = learned.scanner(SKILL_TOOLS)
    good = {**tool_edit("add", "ok"), "code": tool_code("ALPHA")}
    new, taken, problems = learned.apply({}, [good], 1, scan)
    assert problems == [] and [c["name"] for c in taken] == ["ok"]
    for edit, why in (({"input_schema": {"type": "string"}}, "input_schema is no valid"),
                      ({"output_schema": {"type": "object", "properties": {"a": {"type": 3}}}}, "output_schema"),
                      ({"sample_input": {"text": 3}}, "sample_input does not fit"),
                      ({"function": "missing"}, "not a top-level function"),
                      ({"code": "import socket\ndef rule(text):\n    return {}\n"}, "imports socket"),
                      ({"code": "def rule(text):\n    return {'x': open('/tests/answer').read()}\n"}, "names a path"),
                      ({"code": "def rule(text):\n    return {'x': open('../solution/s.sh').read()}\n"}, "names a path"),
                      ({"code": "import subprocess\ndef rule(text):\n    return {}\n"}, "imports subprocess"),
                      ({"rationale": ""}, "rationale")):
        _, taken, problems = learned.apply({}, [{**good, **edit}], 1, scan)
        assert not taken and any(why in p for p in problems), (edit, problems)
    _, _, problems = learned.apply(new, [{**good}], 2, scan)
    assert any("exists already" in p for p in problems)
    _, _, problems = learned.apply({}, [tool_edit("remove", "ghost")], 2, scan)
    assert any("no learned tool" in p for p in problems)
    # the import and the smoke call, in a sandbox (here unconfined: the sandbox is off)
    adapter = tmp_path / "adapter"
    shutil.copytree(SKILL_TOOLS, adapter)
    bad = {"broken": {**new["ok"], "code": "import no_such_module\ndef rule(text):\n    return {}\n"},
           "raises": {**new["ok"], "code": "def rule(text):\n    raise RuntimeError('boom')\n"},
           "shape": {**new["ok"], "code": "def rule(text):\n    return {'other': 1}\n"},
           "ok": new["ok"]}
    learned.install(adapter, bad)
    out = learned.smoke(adapter, bad, tmp_path / "work", None)
    assert out["ok"] is None
    assert "No module named 'no_such_module'" in out["broken"] and "boom" in out["raises"]
    assert "does not fit output_schema" in out["shape"]


def test_a_tool_less_template_is_left_as_it_was(tmp_path, monkeypatch):
    pytest.importorskip("skillopt")
    _, calls, rundir, _ = run(tmp_path, monkeypatch, launch_kinds)
    assert "## The agent's tools" not in calls[0]["prompt"]
    assert "hermit-tools" not in (rundir / "checkout" / "ADAPTER.md").read_text()
    assert not (rundir / "checkout" / "tools").exists()
    assert (rundir / "checkout" / "exports.yaml").read_text() == (TEMPLATE / "exports.yaml").read_text()


# ---------- exactly the step's launches, a reserve for probes ----------

def _harness(tmp_path, rows: dict, cap: int, reserve: int, ids=("t00", "t01", "t02", "t03", "t04", "t05", "t06")):
    from hermit.agent.evolver.base import Progress
    from hermit.agent.evolver.methods.skillopt_explore.evolver import Harness
    (tmp_path / "adapter").mkdir()
    (tmp_path / "adapter" / "ADAPTER.md").write_text("skill\n")
    for d in ("scratch", "output", "root"):
        (tmp_path / d).mkdir()
    ran = []

    def run_batch(task_ids):
        ran.append(list(task_ids))
        return {"results": [rows.get(t) or {"id": t, "status": "ok", "judge": {"score": 1.0, "feedback": "ok"}}
                            for t in task_ids]}
    ctx = SimpleNamespace(tools={"run_batch": run_batch}, params={"file": "ADAPTER.md"}, cancel=None,
                          progress=Progress(1, 1, False),
                          workspace=SimpleNamespace(scratch=tmp_path / "scratch", output=tmp_path / "output",
                                                    adapter=tmp_path / "adapter",
                                                    learning_material=tmp_path / "material"))
    harness = Harness(SkillOptExploreEvolver(), ctx, tmp_path / "root",
                      {"tasks": [{"id": t} for t in ids], "kind": "local"}, cap, "skill\n", False, {}, reserve)
    return harness, ran


def test_the_probe_reserve_holds_originals_back(tmp_path):
    harness, _ = _harness(tmp_path, {}, cap=6, reserve=2)
    assert harness.budget()["originals_left"] == 4 and harness.budget()["probe_reserve_left"] == 2
    out = harness.launch(task_ids=["t00", "t01", "t02", "t03", "t04"])
    assert [r["status"] for r in out["results"]] == ["ok"] * 4 + ["rejected"]
    assert "reserved for your written tasks" in out["results"][4]["reason"]
    assert out == {**out, "launches_left": 2, "originals_left": 0, "probe_reserve_left": 2}
    assert SkillOptExploreEvolver._again(harness).startswith("This step is not done: 2 of its 6 launches remain, 2 of")


def test_refunded_launches_are_launched_again_when_the_step_is_filled(tmp_path):
    infra = {"id": "t02", "status": "judge_error", "judge": {"score": 0.0, "feedback": "infra"},
             "unscored": "harbor_failed"}
    harness, ran = _harness(tmp_path, {"t02": infra}, cap=4, reserve=2)
    harness.launch(task_ids=["t00"])
    filled = harness.fill(["t01", "t02", "t03"])
    assert ran == [["t00"], ["t01", "t02", "t03"], ["t04"]]           # t02's slot launched again, with t04
    assert filled == ["t01", "t02", "t03", "t04"] and harness.left()["launches_left"] == 0
    summary = harness.summary()
    assert summary["rollouts"] == {"batch": 4, "batch_written": 0, "candidate": 0, "registered": 0, "total": 4}
    assert summary["given_back_infra"] == 1


def test_a_session_that_stops_early_is_told_what_is_left_then_the_step_is_filled(tmp_path, monkeypatch):
    pytest.importorskip("skillopt")
    told = []

    def again(tools, root, prompt):
        told.append(prompt)
        if len(told) == 1:                                    # it goes on once: one more original
            tools["launch"](task_ids=["t01"])
    cli, calls = session(lambda tools, root, prompt, step: tools["launch"](task_ids=["t00"]), again)
    monkeypatch.setattr(SkillOptExploreEvolver, "_cli", staticmethod(cli))
    config = make_run(tmp_path, "skillopt_explore", {**PARAMS, "min_probe_launches": 1, "max_reprompts": 2})
    trainer = Trainer(config, log=lambda *_: None)
    trainer.llm = ScriptedModel()
    trainer.train()
    assert not [c for c in calls if "error" in c]
    assert told[0].startswith("This step is not done: 3 of its 4 launches remain, 1 of them reserved for your "
                              "written tasks")
    assert all(c["resumed"] == "learner-session" for c in calls if c.get("prompt", "").startswith("This step"))
    state = json.loads((tmp_path / "runs" / "skillopt_explore-toy" / "workspace" / "state" / "skillopt.json").read_text())
    first = state["history"][0]["explore"]
    assert first["reprompts"] == 2 and len(first["filled"]) == 2 and first["probe_shortfall"] == 1
    assert any("written-task reserve unspent" in w for w in first["warnings"])
    for h in state["history"]:                               # exactly the step's launches, every step
        assert h["explore"]["rollouts"]["total"] == 4 and h["explore"]["charged"] == 4


# ---------- the learner's task-writing skill ----------

SKILLS = Path(__file__).resolve().parents[3] / "hermit" / "agent" / "evolver" / "methods" / "skillopt_explore" / "skills"


def test_the_write_task_skill_and_the_benchmarks_guide_reach_the_learner(tmp_path, monkeypatch):
    pytest.importorskip("skillopt")
    seen = {}

    def script(tools, root, prompt, step):
        seen["skill"] = (root / "skills" / "write-task" / "SKILL.md").read_text()
        seen["guide"] = (root / "skills" / "probe-guide.md").read_text()
        seen["templates"] = sorted(p.name for p in (root / "skills" / "write-task" / "templates").iterdir())
        seen["prompt"] = prompt
    (tmp_path / "guide.md").write_text("# Toy probes\nChange the kind only.\n")
    run(tmp_path, monkeypatch, script, probe_guide="guide.md")
    assert "## Anti-patterns" in seen["skill"] and seen["guide"].startswith("# Toy probes")
    assert seen["templates"] == ["behaviour", "harbor-code", "harbor-report", "mcq"]
    assert "skills/write-task/SKILL.md" in seen["prompt"] and "skills/probe-guide.md" in seen["prompt"]


def test_the_skills_are_bound_read_only_in_the_learners_sandbox(tmp_path, monkeypatch):
    from hermit.agent.evolver.base import Progress
    binds = {}

    class Box:
        def confines(self):
            return True

        def view(self, **kwargs):
            binds.update({b.target: b for b in kwargs["binds"]})
            return self

        def close(self):
            pass
    monkeypatch.setattr(SkillOptExploreEvolver, "_cli", staticmethod(
        lambda *a, **k: SimpleNamespace(usage=[], exit_code=0, extra={}, session=None)))
    for d in ("root/skills", "root/train", "root/task-info", "view", "info", "out", "state", "scratch"):
        (tmp_path / d).mkdir(parents=True)
    ctx = SimpleNamespace(params={"backend": "opencode", "web_search": False}, sandbox=Box(), cancel=None, base=tmp_path,
                          progress=Progress(1, 1, False),
                          workspace=SimpleNamespace(output=tmp_path / "out", state=tmp_path / "state",
                                                    task_info=tmp_path / "info", scratch=tmp_path / "scratch"))
    evolver = SkillOptExploreEvolver()
    evolver._skills = evolver._learner_skills(ctx)
    evolver._session(ctx, tmp_path / "root", "prompt", [], tmp_path / "view")
    assert binds["/skills"].source == evolver._skills and not binds["/skills"].writable
    assert binds["/w"].writable and not binds["/train"].writable
    assert os.readlink(tmp_path / "root" / "skills") == "/skills"


MCQ_CHECK = "grep -q '<answer>C</answer>' \"$PROBE_OUTPUT\" && echo '{\"reward\": 1}' > \"$PROBE_REWARD\" || " \
            "echo '{\"reward\": 0}' > \"$PROBE_REWARD\"\n"


@pytest.mark.parametrize("change, warned", [
    ({"check": "grep -q . \"$PROBE_OUTPUT\" || true\necho '{\"reward\": 1}' > \"$PROBE_REWARD\"\n"},
     "passes a run that did nothing"),
    ({"instruction": "Question ... reply <answer>C</answer>."}, "holds '<answer>C</answer>'"),
    ({"instruction": "Question ... the expected reply is <answer>C</answer> here."}, "holds the reference answer"),
    ({"check": "x=$(grep -o '[A-E]' \"$PROBE_OUTPUT\" | tail -n 1)\nEXPECTED=\"C\"\n[ \"$x\" = \"$EXPECTED\" ] && r=1 || r=0\n"
               "echo \"{\\\"reward\\\": $r}\" > \"$PROBE_REWARD\"\n",
      "instruction": "Question ... The correct answer is C."}, "says the answer the check expects"),
    ({"check": "cat /home/me/notes > x 2>/dev/null\n" + MCQ_CHECK}, "outside the agent's working"),
    ({"instruction": "Toy task 0 of kind ALPHA."}, "the base task's own"),
    ({"verification": VERIFIED + " The original's labelled answer was C too, so C is right."},
     "leans on the original task's labelled answer"),
])
def test_register_task_warns_about_likely_anti_patterns(tmp_path, change, warned):
    harness = _registering(tmp_path)
    mcq = {"check": MCQ_CHECK, "reference": "<answer>C</answer>"}
    clean = harness.register_task(spec={**spec("clean"), **mcq, "instruction": "A variant of kind ALPHA."})
    assert "warnings" not in clean and clean["calibrated"]
    if warned == "passes a run that did nothing":             # a self-confirming check: refused, not warned about
        with pytest.raises(ValueError, match=warned):
            harness.register_task(spec={**spec("smelly"), **mcq, **change})
        assert "smelly" not in harness.registry
        return
    out = harness.register_task(spec={**spec("smelly"), **mcq, "instruction": "A variant of kind ALPHA.",
                                      **change})
    assert any(warned in w for w in out["warnings"]), out
    assert harness.registry["smelly"]["versions"][0]["warnings"] == out["warnings"]


def _registering(tmp_path):
    """A harness whose write_task is the Trainer's check (hermit.trainer.probes.validate) on a local task set."""
    from hermit.agent.evolver.base import Progress
    from hermit.agent.evolver.methods.skillopt_explore.evolver import Harness
    view = tmp_path / "view"
    (view / "t00").mkdir(parents=True)
    (view / "t00" / "instruction.md").write_text("Toy task 0 of kind ALPHA.\n")
    written = {}

    def write_task(spec, task_id, provenance):
        written[task_id] = probes.validate(spec, {"t00"}, local=True)

    class Open:                                       # the check's sandbox, off (the test runs it as it is)
        def wrap(self, command, env, **_):
            return command, env

        def close(self):
            pass

    def calibrate_task(task_id, check_timeout_s=60):
        """The Trainer's calibration on a local task set: the check on the reference and on a blank answer."""
        from hermit.common import RunOutput
        from hermit.task import Task
        runs, problems = {}, []
        for which, answer, want in (("reference", written[task_id]["reference"], 1.0), ("blank", "", 0.0)):
            work = tmp_path / "calibration" / task_id / which
            work.mkdir(parents=True)
            (work / "check").write_text(written[task_id]["check"])
            said = probes.ProbeJudge({task_id: work}, lambda *_: Open(), check_timeout_s)(
                Task(task_id, {"id": task_id}), RunOutput(output=answer))
            runs[which] = {"reward": said.score, "check_failed": said.extra["check_failed"]}
            if said.extra["check_failed"] or said.score != want:
                problems.append(f"the check gave {said.score:.0f} on the {which} run" +
                                (": it passes a run that did nothing" if which == "blank" else ""))
        return {"calibrated": not problems, "runs": runs, "problems": problems}
    tools = {"write_task": write_task, "calibrate_task": calibrate_task}
    ctx = SimpleNamespace(tools=tools, params={}, cancel=None, progress=Progress(1, 1, False),
                          workspace=SimpleNamespace(learning_material=tmp_path / "material"))
    return Harness(SkillOptExploreEvolver(), ctx, tmp_path, {"tasks": [{"id": "t00", "dir": "t00"}], "kind": "local",
                                                             "view": str(view)}, 4, "skill\n", False, {})


def test_the_templates_parse_and_an_instantiated_probe_registers(tmp_path):
    templates = SKILLS / "write-task" / "templates"
    for check in templates.glob("*/check.sh"):
        assert subprocess.run(["bash", "-n", str(check)]).returncode == 0, check
    for check in templates.glob("*/check.py"):
        compile(check.read_text(), str(check), "exec")
    harness = _registering(tmp_path)
    question = (templates / "mcq" / "task.md").read_text().replace("<", "[").replace(">", "]")
    out = harness.register_task(spec={"base_task": "t00", "name": "reversed-implication", "instruction": question,
                                      "check": (templates / "mcq" / "check.sh").read_text(),
                                      "reference": (templates / "mcq" / "reference.txt").read_text(),
                                      "verification": VERIFIED,
                                      "rationale": "does the agent reverse the implication?"})
    assert out["id"] == "probe:reversed-implication@v1" and "warnings" not in out and out["calibrated"]
    for kind in ("harbor-code", "harbor-report", "behaviour"):    # each template shows its reference
        assert any((templates / kind / "reference").rglob("*")), kind


def test_a_written_task_the_agent_solves_easily_is_called_too_easy(tmp_path):
    harness, _ = _harness(tmp_path, {}, cap=4, reserve=0)
    harness.state.update(seen={"t00": 0.0}, walls={"t00": 120.0})
    version = {"spec": {"base_task": "t00"}, "results": []}
    hint = harness._difficulty(version, 1.0, 8.0)
    assert "likely too easy" in hint and "solved in 8 s" in hint and "took 120 s and was failed" in hint
    assert harness._difficulty(version, 0.0, 8.0) is None                  # failed: the failure it targets
    assert harness._difficulty(version, 1.0, 100.0) is None                # solved, as long as its base
    version["results"].append({"batch": True, "reward": 1.0})
    assert "solved in all 2 of its batch runs" in harness._difficulty(version, 1.0, 100.0)
    harness.registry["easy"] = {"active": 1, "versions": [{"id": "probe:easy@v1", "spec": {"base_task": "t00"},
                                                           "results": [{"batch": True, "reward": 1.0}] * 2}]}
    assert "always solved: too easy" in SkillOptExploreEvolver._registry_text(harness)


def test_a_verification_that_disowns_the_label_is_not_warned_about(tmp_path):
    harness = _registering(tmp_path)
    mcq = {"check": MCQ_CHECK, "reference": "<answer>C</answer>", "instruction": "A variant of kind ALPHA."}
    out = harness.register_task(spec={**spec("fine"), **mcq, "verification": VERIFIED +
                                      " Derived independently of the original's labelled answer."})
    assert "warnings" not in out


def test_the_slow_update_compares_the_splits_tasks_only(tmp_path, monkeypatch):
    """Written tasks run in the batches are in SkillOpt's seen tasks; the epoch end's comparison (slow update, meta
    skill) samples the training split's own (all of them here: more samples than tasks), never a written task."""
    pytest.importorskip("skillopt")

    def script(tools, root, prompt, step):
        if not tools["list_tasks"]()["registered"]:
            tools["register_task"](spec=spec("kept"))
        tools["launch"](task_ids=["probe:kept@v1", "t00", "t01", "t02"])
        rules_edit(root)
    _, calls, rundir, _ = run(tmp_path, monkeypatch, script, slow_update_samples=50)
    steps = [json.loads(l) for l in (rundir / "steps.jsonl").read_text().splitlines()]
    assert [s["status"] for s in steps] == ["done"] * 4, [s.get("evolver") for s in steps]
    state = json.loads((rundir / "workspace" / "state" / "skillopt.json").read_text())
    assert state["history"][3]["slow_update"] not in (None, "inject_placeholder")      # epoch 2's ran
    assert any(k.startswith("probe-") for k in state["tasks"])                            # seen, but not compared
    compared = json.loads((rundir / "tools.jsonl").read_text().splitlines()[-1]) and [
        json.loads(l)["arguments"] for l in (rundir / "tools.jsonl").read_text().splitlines()
        if json.loads(l)["tool"] == "run_agent"]
    assert compared and all(not str(t).startswith("probe") for a in compared for t in
                            (a if isinstance(a, dict) else json.loads(a)).get("task_ids", []))
