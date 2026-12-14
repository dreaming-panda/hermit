"""Harness²'s editors on OpenCode (`evolver.base: opencode`), against the stand-in `opencode` (tests/opencode_stand.py):
on a bound model and on the user's OpenCode account."""
import pytest

from opencode_stand import LOGIN_MODEL, bound_params, login_params, opencode_stand  # noqa: F401 (the fixture)


def proposer(params=None, **more):
    pytest.importorskip("harness2")
    from harness2.core.spec import ChannelSpec
    from hermit.agent.evolver.methods.harness2_upstream.channel import FrameworkProposer
    return FrameworkProposer(spec=ChannelSpec(kind="claude_cli", model="m-1", effort="max"),
                             params={**(params or bound_params()), **more})


def test_harness2s_session_on_opencode_takes_its_bound_model_and_keeps_its_usage(opencode_stand,  # noqa: F811
                                                                                  tmp_path):
    from hermit.agent.base.cli import OPENCODE_TOOLS
    prop = proposer()
    cwd = tmp_path / "session"
    cwd.mkdir()
    text, cost, problem = prop._claude_cli(cwd, "the mission", "be brief", wall=60)
    [call] = opencode_stand.seen()
    assert (text, problem) == ("the answer", "") and prop.served == 1 and cost == pytest.approx(prop.usages[0].cost_usd)
    assert call["stdin"] == "the mission" and call["files"]["system.md"] == "be brief"
    assert call["args"][call["args"].index("-m") + 1] == "hermit/m-1"
    config = call["config"]
    assert config["provider"]["hermit"]["options"]["apiKey"] == "{env:FAKE_KEY}"
    assert config["provider"]["hermit"]["models"]["m-1"]["options"]["reasoningEffort"] == "xhigh"   # Claude's max
    assert config["permission"]["*"] == "allow" and not set(OPENCODE_TOOLS) & {
        t for t, v in config["permission"].items() if v == "deny"}                 # OpenCode's own tools


def test_harness2s_session_on_the_users_opencode_account(opencode_stand, tmp_path):  # noqa: F811
    prop = proposer(login_params())
    cwd = tmp_path / "session"
    cwd.mkdir()
    text, _, problem = prop._claude_cli(cwd, "the mission", "", wall=60)
    [call] = opencode_stand.seen()
    assert (text, problem) == ("the answer", "") and prop.served == 1
    assert call["args"][call["args"].index("-m") + 1] == f"opencode-go/{LOGIN_MODEL}"
    assert "HERMIT_OPENCODE_KEY" in call["keys"]


@pytest.mark.parametrize("play, said", [({"stream": "failure_500"}, "rc=1"), ({"cut": True}, "rc=0")])
def test_an_opencode_session_that_failed_or_was_cut_is_no_reply(opencode_stand, tmp_path, play, said):  # noqa: F811
    prop = proposer()
    cwd = tmp_path / "session"
    cwd.mkdir()
    opencode_stand.play(**play)
    text, _, problem = prop._claude_cli(cwd, "the mission", "", wall=60)
    assert text == "" and problem.startswith(said) and prop.served == 0


def test_harness2_runs_its_editors_on_opencode_and_pins_its_binary(opencode_stand, tmp_path):  # noqa: F811
    pytest.importorskip("harness2")
    from types import SimpleNamespace as NS
    from hermit.agent.evolver.methods.harness2_upstream.evolver import Harness2UpstreamEvolver
    Harness2UpstreamEvolver().setup(NS(params=bound_params()))
    Harness2UpstreamEvolver().setup(NS(params=login_params()))
    # refused at setup, not by each session: upstream would take a failed session for the starting harness
    with pytest.raises(ValueError, match="evolver.base: opencode and evolver.model"):
        Harness2UpstreamEvolver().setup(NS(params={"backend": "opencode"}))
    with pytest.raises(ValueError, match="not the sign-in of backend opencode .*opencode-go or opencode-zen"):
        Harness2UpstreamEvolver().setup(NS(params={"backend": "opencode", "login": "claude", "model": "m"}))
    with pytest.raises(ValueError, match="evolver.params.model is the CLI's model name"):
        Harness2UpstreamEvolver().setup(NS(params={**bound_params(), "login": "opencode-go"}))
    with pytest.raises(ValueError, match="set params.backend: claude, codex, pi or opencode"):
        Harness2UpstreamEvolver().setup(NS(params={"backend": "dsh"}))
    ws = NS(state=tmp_path / "state")
    ws.state.mkdir()
    assert Harness2UpstreamEvolver()._claude(ws, "opencode") == str((opencode_stand.folder / "opencode").resolve())
