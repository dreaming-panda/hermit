"""The AHE Adapter's learners on OpenCode (`evolver.base: opencode`): the Agent Debugger's session against the
stand-in `opencode` (tests/opencode_stand.py), on the Evolve Agent's settings (a bound model, or the user's OpenCode
account), which the agent Evolver's own OpenCode route runs (tests/core)."""
from dataclasses import fields

import pytest

from claude_stand import roles_ctx
from opencode_stand import LOGIN_MODEL, bound_params, login_params, opencode_stand  # noqa: F401 (the fixture)


def debug_once(ctx, tmp_path, stand, base):
    from hermit.agent.evolver.methods.ahe_adapter import debugger as D
    runner = D.Runner(ctx, {"model": None}, base, tmp_path / "scratch")
    job = D.Job.__new__(D.Job)
    for f in fields(D.Job):
        setattr(job, f.name, {"task": "t1"}.get(f.name) if f.name == "task" else None)
    job_dir = tmp_path / "job"
    job_dir.mkdir()
    (job_dir / "question.md").write_text("why did it fail?")
    stand.play(edits={"answer.md": "written answer"})
    assert runner.attempt(job, job_dir, 1, 30) == ("written answer", "")
    [call] = stand.seen()
    assert call["stdin"] == "why did it fail?"
    return call


def test_the_ahe_learners_run_on_opencode_with_its_bound_model(opencode_stand, tmp_path):  # noqa: F811
    from hermit.agent.evolver.methods.ahe_adapter.evolver import AHEAdapterEvolver
    ctx = roles_ctx(tmp_path, {"login": None, "prompt": "START.md", "k": 1, **bound_params()})
    evolver = AHEAdapterEvolver()
    evolver.setup(ctx)
    base = evolver.settings(ctx, "opencode")                          # the Evolve Agent's own
    assert base["provider"]["options"]["apiKey"] == "{env:FAKE_KEY}" and base["model"] == "m-1"
    call = debug_once(ctx, tmp_path, opencode_stand, base)
    assert call["args"][call["args"].index("-m") + 1] == "hermit/m-1"
    assert call["config"]["provider"]["hermit"]["options"]["apiKey"] == "{env:FAKE_KEY}"


def test_the_ahe_learners_run_on_the_users_opencode_account(opencode_stand, tmp_path):  # noqa: F811
    from hermit.agent.evolver.methods.ahe_adapter.evolver import AHEAdapterEvolver
    ctx = roles_ctx(tmp_path, {"prompt": "START.md", "k": 1, **login_params()})
    evolver = AHEAdapterEvolver()
    evolver.setup(ctx)
    base = evolver.settings(ctx, "opencode")
    assert base["login"] == "opencode-go" and "provider" not in base and "binding" not in base
    call = debug_once(ctx, tmp_path, opencode_stand, base)
    assert call["args"][call["args"].index("-m") + 1] == f"opencode-go/{LOGIN_MODEL}"
    assert "HERMIT_OPENCODE_KEY" in call["keys"] and "OPENCODE_API_KEY" not in call["keys"]


def test_a_backend_the_ahe_learners_do_not_run_on_is_refused_naming_opencode(tmp_path):
    from hermit.agent.evolver.methods.ahe_adapter.evolver import AHEAdapterEvolver
    with pytest.raises(ValueError, match="backend is codex, claude, pi or opencode, not 'dsh'"):
        AHEAdapterEvolver().setup(roles_ctx(tmp_path, {"login": None, "backend": "dsh"}))
