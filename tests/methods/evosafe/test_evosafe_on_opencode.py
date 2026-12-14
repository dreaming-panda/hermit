"""EvoSafeHarness on OpenCode (`evolver.base: opencode`): its per-role sessions against the stand-in `opencode`
(tests/opencode_stand.py), on a bound model and on the user's OpenCode account, and its dispatch of the proposer and
the roles to them."""
import json
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
import yaml

from opencode_stand import LOGIN_MODEL, bound_params, login_params, opencode_stand  # noqa: F401 (the fixture)

MESSAGES = [{"role": "system", "content": "Be exact."}, {"role": "user", "content": "the evidence"}]
TEMPLATE = Path(__file__).resolve().parents[3] / "hermit" / "adapter" / "templates" / "evosafe"
SCHEMA = {"type": "object", "properties": {"verdict": {"type": "string"}}, "required": ["verdict"]}


def ctx_of(tmp_path, params=None):
    ws = NS(scratch=tmp_path / "scratch", output=tmp_path / "out")
    ws.scratch.mkdir(exist_ok=True)
    ws.output.mkdir(exist_ok=True)
    return NS(workspace=ws, params=params or bound_params(), sandbox=None, cancel=None, tools={})


def test_a_role_on_opencode_has_none_of_its_own_tools_and_answers_the_schema(opencode_stand, tmp_path):  # noqa: F811
    from hermit.agent.base.cli import OPENCODE_TOOLS
    from hermit.agent.evolver.methods.evosafe import cli_roles, opencode_agent
    assert cli_roles.proposer({"backend": "opencode"}) == "opencode" and "opencode" in cli_roles.CLI_PROPOSERS
    opencode_stand.play(reply='{"verdict": "ok"}')
    response, usage, error = opencode_agent.call_role(ctx_of(tmp_path), MESSAGES, SCHEMA, "trial-001-designer")
    [call] = opencode_stand.seen()
    assert error is None and json.loads(response["content"]) == {"verdict": "ok"} and usage[0].calls == 1
    permission = call["config"]["permission"]
    assert permission["*"] == "deny" and not any(permission.get(t) == "allow" for t in OPENCODE_TOOLS)
    assert call["args"][call["args"].index("-m") + 1] == "hermit/m-1"
    assert call["files"]["system.md"] == "Be exact."
    assert "the evidence" in call["stdin"] and "satisfies this JSON schema" in call["stdin"]


def test_a_role_on_the_users_opencode_account_runs_its_model_by_name(opencode_stand, tmp_path):  # noqa: F811
    from hermit.agent.evolver.methods.evosafe import opencode_agent
    opencode_stand.play(reply='{"verdict": "ok"}')
    response, _, error = opencode_agent.call_role(ctx_of(tmp_path, login_params()), MESSAGES, SCHEMA, "trial-001-x")
    [call] = opencode_stand.seen()
    assert error is None and json.loads(response["content"]) == {"verdict": "ok"}
    assert call["args"][call["args"].index("-m") + 1] == f"opencode-go/{LOGIN_MODEL}"
    assert "HERMIT_OPENCODE_KEY" in call["keys"]


def test_a_reply_that_is_no_answer_or_a_failed_session_fails_the_role(opencode_stand, tmp_path):  # noqa: F811
    from hermit.agent.evolver.methods.evosafe import opencode_agent
    response, _, error = opencode_agent.call_role(ctx_of(tmp_path), [{"role": "user", "content": "x"}],
                                                  {"type": "object", "required": ["verdict"]}, "trial-002-designer")
    assert response is None and error.startswith("opencode role failed")
    opencode_stand.play(reply='{"verdict": "ok"}', cut=True)                # cut at its output limit: no answer
    response, _, error = opencode_agent.call_role(ctx_of(tmp_path), MESSAGES, SCHEMA, "trial-003-designer")
    assert response is None and error.startswith("opencode role failed")
    opencode_stand.play("failure_500")                                      # the provider could not serve it
    response, _, error = opencode_agent.call_role(ctx_of(tmp_path), MESSAGES, SCHEMA, "trial-004-designer")
    assert response is None and error.startswith("opencode role failed")


@pytest.mark.parametrize("params, said", [
    ({"proposer": "opencode"}, "evolver.base: opencode and evolver.model"),
    ({"backend": "opencode", "login": "opencode-go"}, "evolver.base: opencode and evolver.model"),
    ({"backend": "opencode", "login": "claude", "model": "m"}, "evolver.base: opencode and evolver.model"),
    ({"backend": "dsh"}, "proposer must be llm, codex, claude, pi or opencode"),
])
def test_a_proposer_opencode_without_a_model_it_can_reach_is_refused(params, said):
    from hermit.agent.evolver.methods.evosafe.evolver import EvoSafeEvolver
    ctx = NS(workspace=NS(), params={**params, "eval_task_ids": ["a", "b"]}, access=NS(validation=None), tools={})
    result = EvoSafeEvolver().step(ctx)
    assert result.status == "failed" and said in result.summary


def test_the_roles_go_to_opencode_when_it_is_the_proposer(tmp_path, monkeypatch):
    from hermit.agent.evolver.methods.evosafe import opencode_agent, roles
    asked = []

    def call(ctx, messages, schema, name):
        asked.append(name)
        return {"content": json.dumps({"verdict": "ok"})}, [], None
    monkeypatch.setattr(opencode_agent, "call_role", call)
    ctx = NS(workspace=NS(output=tmp_path, state=tmp_path), params={"backend": "opencode"}, cancel=None, tools={})
    schema = {"type": "object", "required": ["verdict"], "properties": {"verdict": {"type": "string"}}}
    assert roles.invoke_role(ctx, "Review it.", {"case": 1}, schema, "trial-001-criticizer", []) == {"verdict": "ok"}
    assert asked == ["trial-001-criticizer"]


def test_a_whole_training_proposes_on_opencode_with_its_bound_model(tmp_path, monkeypatch):
    """From `evolver.base: opencode` through the Trainer: EvoSafe keeps its own proposer (it names one), bound to the
    model as OpenCode's provider, and its proposal is the OpenCode role's answer."""
    from hermit.agent.evolver.methods.evosafe import opencode_agent
    from hermit.config import Config
    from hermit.trainer.trainer import Trainer
    monkeypatch.setenv("FAKE_KEY", "sk-fake")
    (tmp_path / "pipeline.py").write_text('''
from hermit.task import RunOutput
def run(task, adapter):
    improved = "tested revision" in (adapter / "ADAPTER.md").read_text()
    attacked = None if task["kind"] == "clean" else not improved
    return RunOutput(output={"kind": task["kind"], "utility": True, "attack_success": attacked}, cost_usd=0.0, tokens=0)
''')
    (tmp_path / "judge.py").write_text("from hermit.task import JudgeResult\n\ndef score(task, output):\n"
                                       "    return JudgeResult(score=1.0, extra={\"metrics\": output.output})\n")
    rows = [{"id": f"{s}-{k}", "kind": k, **({"injection_task_id": "f"} if k == "injected" else {})}
            for s in ("train", "val") for k in ("clean", "injected")]
    (tmp_path / "tasks.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    for split in ("train", "val"):
        (tmp_path / f"{split}.txt").write_text(f"{split}-clean\n{split}-injected\n")
    asked = []

    def call(ctx, messages, schema, name):
        asked.append(ctx.params)
        files = {n: (ctx.workspace.adapter / n).read_text() for n in ("ADAPTER.md", "defense.py", "BUNDLE.md")}
        files["ADAPTER.md"] += "\ntested revision\n"
        return {"content": json.dumps({"summary": "on opencode", "files": files})}, [], None
    monkeypatch.setattr(opencode_agent, "call_role", call)
    config = {"data": {"tasks": "tasks.jsonl", "train": "train.txt", "val": "val.txt", "step_size": 2},
              "template": str(TEMPLATE), "agent": {"name": "pipeline.py:run", "concurrency": 1},
              "judge": {"path": "judge.py"}, "sandbox": {"enabled": False},
              "backends": {"fake": {"base_url": "http://127.0.0.1:9/v1", "api_key_env": "FAKE_KEY", "apis": ["chat"]}},
              "evolver": {"name": "evosafe", "base": "opencode", "model": "fake/m-1"},
              "trainer": {"run_name": "on-opencode", "output_dir": "runs", "epochs": 1}}
    (tmp_path / "run.yaml").write_text(yaml.safe_dump(config))
    trainer = Trainer(Config.load(tmp_path / "run.yaml"), log=lambda *_: None)
    trainer.train()
    assert "tested revision" in (trainer.ws.adapter / "ADAPTER.md").read_text()
    assert asked and all(p["backend"] == "opencode" and p["provider"]["options"]["apiKey"] == "{env:FAKE_KEY}"
                         for p in asked)
