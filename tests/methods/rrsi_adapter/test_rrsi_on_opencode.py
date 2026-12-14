"""The RRSI Adapter's roles on OpenCode (`evolver.base: opencode`), against the stand-in `opencode`
(tests/opencode_stand.py): what keeps a role read-only on the other CLIs, OpenCode's own way (its permissions)."""
from pathlib import Path

import pytest

from claude_stand import roles_ctx
from opencode_stand import LOGIN_MODEL, bound_params, login_params, opencode_stand  # noqa: F401 (the fixture)


def evolver_ctx(tmp_path, params):
    from hermit.agent.evolver.methods.rrsi_adapter import roles as R
    from hermit.agent.evolver.methods.rrsi_adapter.evolver import RRSIAdapterEvolver
    evolver = RRSIAdapterEvolver()
    evolver.directory = Path(R.__file__).parent
    return evolver, roles_ctx(tmp_path, params)


def roles_of(tmp_path, **more):
    evolver, ctx = evolver_ctx(tmp_path, {"login": None, **bound_params(), **more})
    return evolver._roles(ctx)


def test_a_role_on_opencode_has_no_tools_a_digester_only_those_that_read_and_each_its_bound_model(  # noqa: F811
        opencode_stand, tmp_path, monkeypatch):
    pytest.importorskip("rrsi")
    from hermit.agent.evolver.methods.rrsi_adapter import roles as R
    monkeypatch.setattr(R.shutil, "which", lambda program: f"/usr/bin/{program}")     # rg installed
    roles = roles_of(tmp_path)
    assert roles.backend == "opencode"
    assert roles.generate("look at this", system="You are the analyst.") == "the answer"
    [analyst] = opencode_stand.seen()
    assert analyst["config"]["permission"] == {"*": "deny", "skill": "deny"}          # text_only: no tool at all
    assert analyst["args"][analyst["args"].index("-m") + 1] == "hermit/m-1"
    assert analyst["files"]["system.md"] == "You are the analyst." and analyst["stdin"] == "look at this"
    assert analyst["config"]["provider"]["hermit"]["options"]["apiKey"] == "{env:FAKE_KEY}"
    roles.traces = tmp_path / "traces"
    roles.traces.mkdir()
    assert roles.generate("read it", system="You are a trajectory digester.") == "the answer"
    [digester] = opencode_stand.seen()
    permission = digester["config"]["permission"]
    assert permission["*"] == "deny" and permission["read"] == permission["glob"] == permission["grep"] == "allow"
    assert not {"shell", "edit", "write"} & {t for t, v in permission.items() if v == "allow"}
    assert digester["cwd"] == str(roles.traces.resolve())


@pytest.mark.parametrize("found, tools", [(lambda p: None, ["read"]),
                                          (lambda p: f"/home/u/.cargo/bin/{p}", ["read"]),
                                          (lambda p: f"/usr/bin/{p}", ["read", "glob", "grep"])])
def test_a_digester_on_opencode_gets_glob_and_grep_only_where_they_can_run(monkeypatch, found, tools):
    """OpenCode's glob and grep run rg, which it would download (past a sandbox's network) when it finds none."""
    pytest.importorskip("rrsi")
    from hermit.agent.evolver.methods.rrsi_adapter import roles as R
    monkeypatch.setattr(R.shutil, "which", found)
    assert R.opencode_digester_tools() == tools


def test_the_roles_own_binding_is_their_provider_on_opencode(tmp_path):
    pytest.importorskip("rrsi")
    from hermit.agent.model.backends import Binding, as_binding, registry
    backends = registry({"other": {"base_url": "http://127.0.0.1:8/v1", "api_key_env": "OTHER_KEY", "apis": ["chat"]}})
    binding: Binding = as_binding("other/m-2", backends)
    roles = roles_of(tmp_path, roles={"model": "m-2", "binding": binding.spec()})
    assert roles.settings["provider"]["options"] == {"baseURL": "http://127.0.0.1:8/v1", "apiKey": "{env:OTHER_KEY}"}
    assert roles.settings["model"] == "m-2" and "login" not in roles.settings


def test_the_roles_run_on_the_users_opencode_account(opencode_stand, tmp_path):  # noqa: F811
    """On a login the roles take the proposer's, or a login and a model of their own in place of the proposer's bound
    model (its provider is not theirs)."""
    pytest.importorskip("rrsi")
    evolver, ctx = evolver_ctx(tmp_path, login_params())
    roles = evolver._roles(ctx)
    assert roles.settings["login"] == "opencode-go" and roles.settings["model"] == LOGIN_MODEL
    assert roles.generate("look at this", system="You are the critic.") == "the answer"
    [critic] = opencode_stand.seen()
    assert critic["args"][critic["args"].index("-m") + 1] == f"opencode-go/{LOGIN_MODEL}"
    assert "HERMIT_OPENCODE_KEY" in critic["keys"]
    roles = roles_of(tmp_path, roles={"login": "opencode-zen", "model": "glm-5"})
    assert roles.settings["login"] == "opencode-zen" and roles.settings["model"] == "glm-5"
    assert not {"provider", "binding", "price"} & set(roles.settings)


def test_the_roles_sign_in_on_opencode_is_checked_at_setup(tmp_path):
    pytest.importorskip("rrsi")
    from hermit.agent.evolver.methods.rrsi_adapter.evolver import RRSIAdapterEvolver
    import test_rrsi_adapter as T
    ws, dom = T.workspace(tmp_path), T.domain_files(tmp_path)
    ev = RRSIAdapterEvolver()
    ev.setup(T.context(ws, 1, dom, tmp_path, backend="opencode", roles={"model": "glm-5", "login": "opencode-zen"}))
    with pytest.raises(ValueError, match="roles.model on OpenCode needs roles.binding too, or a login"):
        ev.setup(T.context(ws, 1, dom, tmp_path, backend="opencode", roles={"model": "m"}))
    with pytest.raises(ValueError, match="roles.login: claude is not the sign-in of backend opencode .*opencode-go"):
        ev.setup(T.context(ws, 1, dom, tmp_path, backend="opencode", roles={"model": "m", "login": "claude"}))
    odd = {"backend": "x", "base_url": "http://x", "model": "m", "api_key_env": "K", "context_window": "64k"}
    with pytest.raises(ValueError, match="roles.binding"):                  # read as OpenCode's provider reads it
        ev.setup(T.context(ws, 1, dom, tmp_path, backend="opencode", roles={"binding": odd}))
