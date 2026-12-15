"""The `opencode` Base Agent (hermit/agent/base/cli.py), its model binding (hermit/agent/model/backends.py) and the
Layer 3 code that runs it: the acting agent (hermit/agent/acting/workspace.py) and its deployment
(hermit/hosts/opencode.py), the config's `opencode` base, the `opencode` Evolver.

Stand-ins: a fake `opencode` on PATH that replays a stream recorded from OpenCode 2.2.6 (tests/fixtures/opencode,
whose README says how) and records what it was given; and, for the tests marked integration, the installed
`opencode` against a scripted chat-completions model on the loopback (`serve_chat`), never a provider."""
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import threading

import pytest

from hermit.environment import Container, placed

from hermit.agent.base import cli as base_cli
from hermit.agent.base import trajectory
from hermit.agent.base.interface import Unsupported, make
from hermit.agent.base.tool import Tool
from hermit.agent.model.backends import bind_agent_params, registry

ROOT = Path(__file__).resolve().parents[2]
STREAMS = ROOT / "tests" / "fixtures" / "opencode"
FILE_ADAPTER = ROOT / "docs" / "_examples" / "file_adapter"
SESSION = "ses_e40d3f481ffePQb8uaj39iK60v"          # the recorded success stream's session
OUTAGES = ("failure_500.jsonl", "failure_429.jsonl", "failure_refused.jsonl")

FAKE_OPENCODE = f'''#!{sys.executable}
"""A stand-in for `opencode run --format json ...`: records its arguments, OpenCode's variables, its home's files and
its stdin, then prints FAKE_OPENCODE_STREAM and exits FAKE_OPENCODE_EXIT."""
import json, os, sys
from pathlib import Path
home = Path(os.environ["OPENCODE_CONFIG"]).parent
files = {{p.name: p.read_text() for p in sorted(home.iterdir()) if p.is_file() and p.suffix in (".json", ".md")}}
seen = {{"args": sys.argv[1:], "env": {{k: v for k, v in os.environ.items()
                                     if k.startswith(("OPENCODE_", "XDG_"))
                                     or k in ("HOME", "PWD", "FAKE_KEY", "HERMIT_OPENCODE_KEY")}},
         "files": files, "stdin": sys.stdin.read(),
         "looked": sorted(os.listdir(os.environ["FAKE_OPENCODE_LOOK"])) if os.environ.get("FAKE_OPENCODE_LOOK") else None}}
with open(os.environ["FAKE_OPENCODE_SEEN"], "a") as f:
    f.write(json.dumps(seen) + "\\n")
sys.stdout.write(Path(os.environ["FAKE_OPENCODE_STREAM"]).read_text())
sys.exit(int(os.environ.get("FAKE_OPENCODE_EXIT", "0")))
'''


@pytest.fixture
def fake(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    exe = bin_dir / "opencode"
    exe.write_text(FAKE_OPENCODE)
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_OPENCODE_SEEN", str(tmp_path / "seen.jsonl"))
    monkeypatch.setenv("FAKE_OPENCODE_STREAM", str(STREAMS / "success.jsonl"))
    monkeypatch.setenv("FAKE_KEY", "sk-fake")
    return tmp_path


def replay(monkeypatch, name: str, code: int = 0) -> None:
    monkeypatch.setenv("FAKE_OPENCODE_STREAM", str(STREAMS / name))
    monkeypatch.setenv("FAKE_OPENCODE_EXIT", str(code))


def seen(tmp_path) -> list[dict]:
    return [json.loads(line) for line in (tmp_path / "seen.jsonl").read_text().splitlines()]


def bound(**backend) -> dict:
    """An `opencode` agent's params with its model bound to a backend of its own (`fake/m-1`)."""
    spec = {"base_url": "http://127.0.0.1:9/v1/", "api_key_env": "FAKE_KEY", "apis": ["chat"],
            "prices": {"m-1": {"input": 1.0, "cached_input": 0.1, "output": 2.0}}, **backend}
    return bind_agent_params({"model": "fake/m-1"}, "opencode", registry({"fake": spec}))


def agent(fake, **settings):
    return make("opencode", {**bound(), "web_search": False, "home": str(fake / "home"), **settings})


def echo() -> Tool:
    return Tool("echo", "Echo the text back.", lambda text="": {"echoed": text},
                input_schema={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]})


def test_a_bound_model_is_opencodes_provider_with_its_key_as_a_variable():
    """The key reaches OpenCode only as `{env:VARIABLE}` (the records keep its name, never the key)."""
    params = bound()
    assert params["model"] == "m-1" and params["binding"]["ref"] == "fake/m-1"
    assert params["provider"] == {"npm": "@ai-sdk/openai-compatible", "name": "hermit",
                                  "options": {"baseURL": "http://127.0.0.1:9/v1", "apiKey": "{env:FAKE_KEY}"},
                                  "models": {"m-1": {"name": "m-1"}}}
    assert bound(context_window=32000)["provider"]["models"]["m-1"]["limit"] == {"context": 32000}
    free = bound(api_key_env="NO_SUCH_KEY_VAR", key_required=False)["provider"]
    assert free["options"]["apiKey"] == "local"           # a server that needs no key gets the placeholder


def test_the_bindings_extra_body_is_the_models_options_and_the_effort_outranks_it(fake):
    """`extra_body` (fields for every chat request) becomes the model's options, which OpenCode adds to each request
    body; the effort setting replaces an extra_body `reasoning_effort`."""
    params = bound(extra_body={"chat_template_kwargs": {"enable_thinking": False}, "reasoning_effort": "low"})
    assert params["provider"]["models"]["m-1"]["options"] == {"chat_template_kwargs": {"enable_thinking": False},
                                                              "reasoning_effort": "low"}
    work = fake / "work"
    work.mkdir()
    make("opencode", {**params, "web_search": False, "home": str(fake / "home"), "effort": "high"}).run(
        "go", environment=work)
    held = json.loads(seen(fake)[0]["env"]["OPENCODE_CONFIG_CONTENT"])
    assert held["provider"]["hermit"]["models"]["m-1"]["options"] == {
        "chat_template_kwargs": {"enable_thinking": False}, "reasoningEffort": "high"}


def test_a_prompt_past_the_argument_limit_reaches_opencode_on_stdin(fake):
    """A prompt longer than one argument may be (E2BIG) still starts the session: it is OpenCode's stdin."""
    work = fake / "work"
    work.mkdir()
    prompt = "x" * (base_cli.ARG_MAX + 80_000)
    result = agent(fake).run(prompt, environment=work)
    [call] = seen(fake)
    assert result.extra["served"] and call["stdin"] == prompt and prompt not in call["args"]


def test_opencode_runs_in_its_home_with_its_model_held_and_the_tools_offered_directly(fake, monkeypatch):
    """What the session must hold (the provider, the permissions, no sharing) is the inline config, which outranks a
    workspace's opencode.json; the call's tools are the home's config, offered directly; the caller's own OpenCode
    settings do not reach the session."""
    monkeypatch.setenv("OPENCODE_CONFIG_DIR", str(fake / "elsewhere"))
    monkeypatch.setenv("OPENCODE_PERMISSION", '{"*": "ask"}')
    home, work = fake / "home", fake / "work"
    work.mkdir()
    result = agent(fake, effort="high", log=str(fake / "agent-opencode.jsonl")).run(
        "-a prompt that starts with a dash", environment=work, tools=[echo()])
    [call] = seen(fake)
    # a server of its own (never OpenCode's background service, which other sessions would share)
    assert call["args"][:7] == ["run", "--standalone", "--format", "json", "-m", "hermit/m-1", "--title"]
    assert "--thinking" in call["args"] and "--" not in call["args"]
    assert call["stdin"] == "-a prompt that starts with a dash"       # the prompt is stdin, never an argument
    env = call["env"]
    assert env["HOME"] == str(home) and env["XDG_DATA_HOME"] == str(home / "data")
    assert env["OPENCODE_CONFIG"] == str(home / "opencode.json") and env["OPENCODE_DISABLE_AUTOUPDATE"] == "1"
    assert env["OPENCODE_DISABLE_FILEWATCHER"] == "1"   # a watcher with no inotify instance hangs the server's start
    assert "OPENCODE_CONFIG_DIR" not in env and "OPENCODE_PERMISSION" not in env
    assert "PWD" not in env                     # OpenCode works where PWD names, before where it is started
    held = json.loads(env["OPENCODE_CONFIG_CONTENT"])
    assert held["model"] == "hermit/m-1" and held["enabled_providers"] == ["hermit"] and held["share"] == "disabled"
    assert held["provider"]["hermit"]["options"]["apiKey"] == "{env:FAKE_KEY}"
    assert held["provider"]["hermit"]["models"]["m-1"]["options"] == {"reasoningEffort": "high"}
    assert {held["permission"][t] for t in ("question", "subagent", "execute", "webfetch", "websearch")} == {"deny"}
    # the agent the session runs holds them too (a workspace's config could give it its own), and no skill is allowed
    assert held["default_agent"] == "build" and held["agent"]["build"]["permission"] == held["permission"]
    assert held["permission"]["skill"] == {"*": "deny"}
    assert "sk-fake" not in env["OPENCODE_CONFIG_CONTENT"] + json.dumps(call["files"])
    [(server, entry)] = json.loads(call["files"]["opencode.json"])["mcp"]["servers"].items()
    assert server == "hermit_tools" and entry["codemode"] is False and entry["url"].startswith("http://127.0.0.1:")
    assert entry["timeout"] == {"execution": 1800000}          # a Trainer tool runs longer than OpenCode's 30 s
    assert result.reply == "the answer" and result.exit_code == 0 and result.extra["served"]
    assert not result.extra["failed"] and result.session == SESSION
    [usage] = result.usage
    assert (usage.input_tokens, usage.cached_input_tokens, usage.output_tokens, usage.calls) == (4000, 1600, 80, 4)
    assert usage.cost_usd == pytest.approx(0.00272)             # the price's, not OpenCode's $0 for a custom model
    assert [s.kind for s in result.trajectory] == ["command", "tool_call", "file_change", "reasoning", "message"]
    command, tool = result.trajectory[0], json.loads(result.trajectory[1].text)
    assert (command.command, command.exit_code, command.output) == ("echo hi && exit 3", 3, "hi\n")
    assert tool == {"tool": "hermit_tools_echo", "input": {"text": "from opencode"}}
    assert json.loads(result.trajectory[1].output) == {"echoed": "from opencode"}


@pytest.mark.parametrize("stream", OUTAGES)
def test_a_provider_that_could_not_serve_is_an_outage_read_from_opencodes_own_error(fake, monkeypatch, stream):
    """A 5xx, a 429 and a connection that never reached the provider each end in OpenCode's error event, whose
    `type` says so: `unavailable` (the acting agent runs the task again), never read from the error's wording."""
    replay(monkeypatch, stream, code=1)
    work = fake / "work"
    work.mkdir()
    result = agent(fake).run("go", environment=work)
    assert result.exit_code == 1 and result.extra["failed"] and not result.extra["served"]
    assert result.extra["unavailable"] and not result.extra["rejected"]
    assert result.usage == [] and result.trajectory[-1].kind == "error"


@pytest.mark.parametrize("stream,kind", [("failure_401.jsonl", "provider.auth"),
                                         ("failure_402.jsonl", "provider.quota")])
def test_a_request_the_provider_refuses_is_rejected_not_an_outage(fake, monkeypatch, stream, kind):
    """A 401 (a wrong key) or a 402 (the account's quota) fails the same way however often it is sent: no retry."""
    replay(monkeypatch, stream, code=1)
    work = fake / "work"
    work.mkdir()
    result = agent(fake).run("go", environment=work)
    assert result.extra["failed"] and result.extra["rejected"] and not result.extra["unavailable"]
    assert result.extra["failure"].startswith(kind)


def test_the_acting_agent_runs_a_task_again_when_the_provider_could_not_serve_then_reports_an_error(fake, monkeypatch):
    """Through the caller that reads `unavailable`: a provider down for every attempt is an error, not an answer."""
    from hermit.agent.acting import workspace as acting
    replay(monkeypatch, "failure_500.jsonl", code=1)
    params = {**bound(), "backend": "opencode", "web_search": False, "prompt": "go", "workspaces": "ws",
              "retries": 2, "retry_wait_s": 0}
    with pytest.raises(RuntimeError, match="could not be served after 2 attempts"):
        acting.run({"id": "q1"}, None, params=params, base=fake)
    assert len(seen(fake)) == 2


def test_a_resumed_session_is_continued_by_its_id_and_counts_only_its_new_usage(fake, monkeypatch):
    replay(monkeypatch, "resume.jsonl")
    work = fake / "work"
    work.mkdir()
    opencode = agent(fake)
    result = opencode.run("again", environment=work, session=SESSION)
    args = seen(fake)[0]["args"]
    assert args[args.index("--session") + 1] == SESSION and result.session == SESSION
    [usage] = result.usage
    assert (usage.input_tokens, usage.calls) == (1000, 1)
    opencode.run("again", environment=work, session="../not-an-id")     # no OpenCode session id: a new session
    assert "--session" not in seen(fake)[1]["args"]


def keep_totals(home: Path, compactions: int, **tokens) -> None:
    """OpenCode's database in its home, as 2.2.6 keeps a session's totals (its tables' columns that are read): the
    recorded session's `tokens` (input, output, reasoning, cache_read, cache_write) and its `compactions`."""
    import sqlite3
    db = home / "data" / "opencode" / "opencode.db"
    db.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db) as c:
        c.execute("CREATE TABLE IF NOT EXISTS session_v2 (id text PRIMARY KEY, tokens_input integer, tokens_output "
                  "integer, tokens_reasoning integer, tokens_cache_read integer, tokens_cache_write integer)")
        c.execute("CREATE TABLE IF NOT EXISTS session_message (id text PRIMARY KEY, session_id text, type text)")
        c.execute("INSERT OR REPLACE INTO session_v2 VALUES (?, ?, ?, ?, ?, ?)",
                  (SESSION, *(tokens.get(k, 0) for k in ("input", "output", "reasoning", "cache_read", "cache_write"))))
        c.execute("DELETE FROM session_message")
        c.executemany("INSERT INTO session_message VALUES (?, ?, 'compaction')",
                      [(f"msg_{i}", SESSION) for i in range(compactions)])


def test_a_compactions_model_calls_are_counted_from_the_sessions_totals(fake, monkeypatch, capsys):
    """OpenCode streams no usage for a compaction's model calls; its session's totals (its database) count them. A
    resumed session's earlier totals are taken off; a database OpenCode no longer keeps this way leaves the stream's
    usage, said once."""
    work = fake / "work"
    work.mkdir()
    opencode = agent(fake)
    # the stream's four requests (600 + 400 cached in, 15 + 5 reasoning out each) and a compaction of 2000 + 1000
    keep_totals(fake / "home", 1, input=4400, cache_read=2600, output=90, reasoning=30)
    [usage] = opencode.run("go", environment=work).usage
    assert (usage.input_tokens, usage.cached_input_tokens, usage.output_tokens, usage.calls) == (7000, 2600, 120, 5)
    assert usage.cost_usd == pytest.approx((4400 * 1.0 + 2600 * 0.1 + 120 * 2.0) / 1e6)
    replay(monkeypatch, "resume.jsonl")                  # one request more, and a compaction like the first
    keep_totals(fake / "home", 2, input=7000, cache_read=4000, output=135, reasoning=45)
    [usage] = opencode.run("again", environment=work, session=SESSION).usage
    assert (usage.input_tokens, usage.cached_input_tokens, usage.output_tokens, usage.calls) == (4000, 1400, 60, 2)
    monkeypatch.setattr(base_cli, "_WARNED", set())
    (fake / "home" / "data" / "opencode" / "opencode.db").unlink()
    keep_totals(fake / "home", 0)
    import sqlite3
    with sqlite3.connect(fake / "home" / "data" / "opencode" / "opencode.db") as c:
        c.execute("ALTER TABLE session_v2 RENAME COLUMN tokens_input TO input")
    replay(monkeypatch, "success.jsonl")
    [usage] = agent(fake).run("go", environment=work).usage
    assert (usage.input_tokens, usage.calls) == (4000, 4)
    assert "OpenCode's session database could not be read" in capsys.readouterr().err


def test_opencode_runs_a_model_reference_or_its_accounts_login_and_refuses_roles_web_search_and_other_logins(
        fake, monkeypatch):
    """Each is refused before OpenCode starts, never ignored: no sign-in of the user's is ever copied."""
    work = fake / "work"
    work.mkdir()
    with pytest.raises(Unsupported, match="runs a <backend>/<model> reference"):
        make("opencode", {"model": "some-model", "web_search": False, "home": str(fake / "home")}).run(
            "go", environment=work)
    monkeypatch.setenv("OPENCODE_API_KEY", "oc-account-key")
    with pytest.raises(Unsupported, match="a <backend>/<model> reference pays"):
        agent(fake, login="opencode-go").run("go", environment=work)
    monkeypatch.delenv("OPENCODE_API_KEY")
    opencode = agent(fake)
    role = {"name": "reviewer", "description": "Review.", "instructions": "Check it."}
    with pytest.raises(Unsupported, match="no roles"):
        opencode.run("go", environment=work, roles=[role])
    with pytest.raises(Unsupported, match="no web search"):
        opencode.configured(web_search=True).run("go", environment=work)
    with pytest.raises(Unsupported, match="does not sign in with login: chatgpt"):
        opencode.configured(login="chatgpt").run("go", environment=work)
    assert not (fake / "seen.jsonl").exists()
    from hermit.agent.acting.workspace import _check
    with pytest.raises(ValueError, match="login: chatgpt is Codex's sign-in"):
        _check("opencode", {"login": "chatgpt", "model": "m", "web_search": False})
    assert _check("opencode", {"login": "opencode-go", "model": "m", "web_search": False}) == "opencode"
    with pytest.raises(ValueError, match="an OpenCode model name"):
        _check("opencode", {"login": "opencode-go", "web_search": False})


def test_on_its_accounts_login_opencode_runs_its_own_provider_with_the_key_by_a_name_of_its_own(fake, monkeypatch):
    """`login: opencode-go` (the Go subscription) and `opencode-zen` (the balance) run OpenCode's own provider of that
    name, the model as OpenCode names it, the account's key (OPENCODE_API_KEY) given to the session as
    HERMIT_OPENCODE_KEY, which the inline config reads; the caller's OPENCODE_* variables still never reach it. With
    no key set, the session is not run."""
    work = fake / "work"
    work.mkdir()
    settings = {"model": "deepseek-v4.1-flash", "web_search": False, "home": str(fake / "home"),
                "plan_dir": str(fake / "plan")}
    result = make("opencode", {**settings, "login": "opencode-go"}).run("go", environment=work)
    from hermit.agent.base.login import NO_OPENCODE_KEY
    assert result.extra["login_failed"] and result.extra["failure"] == NO_OPENCODE_KEY
    assert not (fake / "seen.jsonl").exists()
    monkeypatch.setenv("OPENCODE_API_KEY", "oc-account-key")
    for login, provider in (("opencode-go", "opencode-go"), ("opencode-zen", "opencode")):
        result = make("opencode", {**settings, "login": login, "effort": "high"}).run("go", environment=work)
        assert result.extra["served"]
        call = seen(fake)[-1]
        config = json.loads(call["env"]["OPENCODE_CONFIG_CONTENT"])
        assert config["provider"] == {provider: {"options": {"apiKey": "{env:HERMIT_OPENCODE_KEY}"},
                                                 "models": {"deepseek-v4.1-flash": {
                                                     "options": {"reasoningEffort": "high"}}}}}
        assert config["enabled_providers"] == [provider] and config["model"] == f"{provider}/deepseek-v4.1-flash"
        assert call["args"][call["args"].index("-m") + 1] == f"{provider}/deepseek-v4.1-flash"
        assert call["env"]["HERMIT_OPENCODE_KEY"] == "oc-account-key"
        assert "OPENCODE_API_KEY" not in call["env"]           # the caller's own OPENCODE_* stay out


def test_a_text_only_session_is_offered_no_tool_and_allowed_tools_only_those(fake, monkeypatch):
    """`text_only` (a model behind a chat endpoint, `llm: {cli: opencode}`) denies every tool and skill, and a session
    that ran one anyway is no answer; `allowed_tools` allows OpenCode's tools by name and the call's tools' server."""
    from hermit.agent.base.cli import OPENCODE_DENIED
    work = fake / "work"
    work.mkdir()
    agent(fake, text_only=True).run("go", environment=work)
    permission = json.loads(seen(fake)[-1]["env"]["OPENCODE_CONFIG_CONTENT"])["permission"]
    assert permission == {"*": "deny", "skill": "deny"}
    agent(fake, allowed_tools=["read", "grep"]).run("go", environment=work)
    permission = json.loads(seen(fake)[-1]["env"]["OPENCODE_CONFIG_CONTENT"])["permission"]
    assert permission["*"] == "deny" and permission["read"] == permission["grep"] == "allow"
    assert permission["hermit_tools_*"] == "allow" and "shell" not in permission
    assert all(permission[t] == "deny" for t in OPENCODE_DENIED)
    result = agent(fake, text_only=True).run("go", environment=work)   # the recorded stream ran tools
    assert not result.extra["served"] and "ran a tool" in result.extra["failure"]


def test_opencode_runs_in_a_container_of_its_own_with_dockers_own_profiles(monkeypatch):
    """OpenCode has no sandbox of its own: its container is its commands' boundary, so it keeps Docker's seccomp and
    AppArmor profiles, gets no SYS_ADMIN and no new privileges (Codex's and Claude Code's bubblewrap needs those)."""
    from hermit.environment import docker
    conf = docker.settings({}, "opencode")
    assert conf == {"image": "hermit-opencode:2.2.6", "network": "hermit-sandbox",
                    "proxy": "http://hermit-egress-opencode:3128"}
    profile = docker.OWN_SECURITY["opencode"]
    assert "SYS_ADMIN" not in profile and "seccomp=unconfined" not in profile and "no-new-privileges" in profile
    from hermit.agent.base.cli import ISOLATIONS, OpenCode
    assert OpenCode.isolations == ISOLATIONS


def test_a_model_through_opencode_is_a_chat_endpoint_on_a_login_or_a_reference():
    """`llm: {cli: opencode}`: its account's login or a <backend>/<model> reference, never both or neither; another
    CLI's login is refused; `evolver.base: opencode` makes the run's model OpenCode for a method that calls it."""
    from hermit.agent.base.endpoint import cli_problems
    assert cli_problems({"cli": "opencode", "login": "opencode-go", "model": "deepseek-v4.1-flash"}) == []
    assert any("needs login: opencode-go" in p for p in cli_problems({"cli": "opencode", "model": "m"}))
    assert any("login: claude is Claude Code's sign-in" in p
               for p in cli_problems({"cli": "opencode", "login": "claude", "model": "m"}))
    assert any("model is required" in p for p in cli_problems({"cli": "opencode", "login": "opencode-zen"}))
    assert any("web_search" in p for p in cli_problems({"cli": "opencode", "login": "opencode-go", "model": "m",
                                                        "web_search": True}))
    from hermit.config import layered
    data = {"agent": {"name": "react"}, "evolver": {"name": "gepa", "base": "opencode",
                                                    "model": {"name": "deepseek-v4.1-flash", "login": "opencode-go"}}}
    layered(data)
    assert data["llm"] == {"cli": "opencode", "model": "deepseek-v4.1-flash", "login": "opencode-go"}


def test_in_a_remote_environment_opencode_runs_by_the_path_its_installer_left(fake):
    """OpenCode's home moves HOME, which hides nvm's and Harbor's opencode-v2 places from the session's PATH: the CLI
    found there (or installed by Harbor's opencode-v2 agent) is run by its absolute path; the login's key variable is
    scrubbed by name from the records."""
    from hermit.agent.base.cli import REMOTE_INSTALL

    class Remote:
        isolation = "remote"

        def __init__(self, found):
            self.found, self.installed = found, []

        def exec(self, command, **kw):
            assert ".harbor/agents/opencode-v2/node_modules/.bin" in command[-1]
            return type("R", (), {"code": 0 if self.found else 1, "output": self.found})()

        def install(self, cli, version):
            self.installed.append((cli, version))
            self.found = "/root/.harbor/agents/opencode-v2/node_modules/.bin/opencode\n"

    assert REMOTE_INSTALL["opencode"] == "opencode-v2"
    opencode = agent(fake)
    opencode._remote_program(Remote("/usr/local/bin/opencode\n"))
    assert opencode.settings["bin"] == "/usr/local/bin/opencode"
    opencode = agent(fake, version="2.2.6")
    there = Remote("")
    opencode._remote_program(there)
    assert there.installed == [("opencode-v2", "2.2.6")]
    assert opencode.settings["bin"] == "/root/.harbor/agents/opencode-v2/node_modules/.bin/opencode"
    assert agent(fake).secret_names() == ()
    assert make("opencode", {"login": "opencode-go", "model": "m", "web_search": False}).secret_names() == \
        ("HERMIT_OPENCODE_KEY",)


def test_system_instructions_are_a_file_the_inline_config_names(fake):
    """OpenCode has no flag for them: a file in the home, named by its path in the inline config (a variable, which
    a sandbox spells as it is inside)."""
    work = fake / "work"
    work.mkdir()
    opencode = agent(fake)
    own, prompt = opencode.system_settings("Be exact.", "go")
    assert own == {"append_system_prompt": "Be exact."} and prompt == "go"
    opencode.configured(**own).run(prompt, environment=work)
    [call] = seen(fake)
    assert call["files"]["system.md"] == "Be exact."
    assert json.loads(call["env"]["OPENCODE_CONFIG_CONTENT"])["instructions"] == [str(fake / "home" / "system.md")]


def test_an_opencode_stream_is_read_back_by_its_name_or_by_its_events(tmp_path):
    """The learning material keeps the acting agent's log: an Evolver reads OpenCode's steps from it like Codex's."""
    named = tmp_path / "log"
    named.mkdir()
    shutil.copy(STREAMS / "success.jsonl", named / trajectory.OPENCODE_STREAM)
    other = tmp_path / "events.jsonl"
    shutil.copy(STREAMS / "success.jsonl", other)
    for log in (named, other):
        assert [s.kind for s in trajectory.log_steps(log)] == ["command", "tool_call", "file_change", "reasoning",
                                                               "message"]
    assert base_cli.served("opencode", (STREAMS / "success.jsonl").read_text())
    raw = (STREAMS / "failure_500.jsonl").read_text()
    assert not base_cli.served("opencode", raw) and base_cli.notices("opencode", raw).startswith("provider.internal")
    from hermit.agent.base.records import parse_log
    session, [usage] = parse_log(STREAMS / "success.jsonl", "opencode", "m")    # the generic reader, by its name
    assert session == SESSION and (usage.input_tokens, usage.calls) == (4000, 4)


def test_the_opencode_acting_agent_deploys_the_adapter_where_opencode_reads_it(fake):
    """The adapter's skills are .opencode/skills; its roles stay files AGENTS.md names, as OpenCode takes none; its
    tools are the session's own tool server (the home's opencode.json, running before OpenCode starts), not a server
    the project's opencode.json would have OpenCode start: OpenCode waits 2 s at most for one, less than it takes."""
    from hermit.agent.acting import workspace as acting
    params = {**bound(), "backend": "opencode", "web_search": False, "prompt": "go", "workspaces": "ws"}
    out = acting.run({"id": "q1"}, FILE_ADAPTER, params=params, base=fake)
    work = Path(out.extra["workspace"])
    [call] = seen(fake)
    assert out.output == "the answer" and out.extra["backend"] == "opencode" and "--approve" not in call["args"]
    held = json.loads(call["env"]["OPENCODE_CONFIG_CONTENT"])
    assert held["permission"]["skill"] == {"*": "deny", "verify-output": "allow"}     # the deployment's skills only
    assert json.loads((work / "opencode.json").read_text())["mcp"]["servers"] == {}
    [(name, server)] = json.loads(call["files"]["opencode.json"])["mcp"]["servers"].items()
    assert name == "file_example" and server["type"] == "remote" and server["codemode"] is False
    assert out.extra["deployed"]["harness_tools"] == "file-example"
    assert (work / ".opencode" / "skills" / "verify-output" / "SKILL.md").is_file()
    assert "do it yourself" in (work / "AGENTS.md").read_text()
    assert (out.log / "agent-opencode.jsonl").is_file()


def test_hermit_deploy_writes_an_opencode_workspace(tmp_path, capsys):
    """`hermit deploy --host opencode`: the command a person runs, writing what OpenCode reads."""
    from hermit.cli import main
    assert main(["deploy", "--adapter", str(FILE_ADAPTER), "--workspace", str(tmp_path / "ws"),
                 "--host", "opencode"]) == 0
    record = json.loads(capsys.readouterr().out)
    assert record["host"] == "opencode" and record["skills"] == ["verify-output"]
    assert set(json.loads((tmp_path / "ws" / "opencode.json").read_text())["mcp"]["servers"]) == {"file_example"}


def test_opencode_is_a_base_of_the_config_and_the_opencode_evolver_binds_its_model():
    from hermit.agent.base.login import evolver_problems
    from hermit.agent.evolver.loader import find, instantiate
    from hermit.config import layered
    data = {"agent": {"base": "opencode", "model": {"ref": "fake/m-1", "effort": "high"},
                      "opencode": {"timeout_s": 60}, "params": {"prompt": "go"}},
            "evolver": {"name": "opencode", "base": "opencode", "model": "fake/m-1", "params": {}}, "llm": None}
    layered(data)
    assert data["agent"]["name"] == "opencode" and data["agent"]["params"]["effort"] == "high"
    assert data["agent"]["params"]["timeout_s"] == 60 and data["evolver"]["params"]["backend"] == "opencode"
    backends = registry({"fake": {"base_url": "http://127.0.0.1:9/v1", "api_key_env": "FAKE_KEY", "apis": ["chat"]}})
    _, params = instantiate(find("opencode", ROOT), data["evolver"]["params"], backends=backends,
                            default_model="fake/m-1")
    assert params["backend"] == "opencode" and params["home"] == [] and params["web_search"] is False
    assert params["provider"]["options"]["apiKey"] == "{env:FAKE_KEY}"
    assert evolver_problems({"backend": "opencode", "login": "chatgpt"})


# ---------- the installed opencode (integration) ----------

def serve_chat(script, status: int | None = None, seen: list | None = None, prompt_tokens=lambda body: 1000):
    """A chat-completions model on the loopback: `script(request body) -> (tool call (name, arguments) | text |
    None)`; None answers `the answer`, with a reasoning text first. Every response is streamed, with usage
    (`prompt_tokens(body)` prompt tokens, 1000 by default, 400 of them cached; 20 completion tokens, 5 of them
    reasoning). With `status`, every request is answered that error. `seen` gets each request's body and
    Authorization header."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    def chunk(body):
        return f"data: {json.dumps(body)}\n\n".encode()

    class Model(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)) or b"{}")
            if seen is not None:
                seen.append({"body": body, "authorization": self.headers.get("authorization")})
            if status is not None:
                data = json.dumps({"error": {"message": "the model is down", "type": "server_error"}}).encode()
                self.send_response(status)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            call = script(body)
            deltas = [{"role": "assistant", "tool_calls": [{"index": 0, "id": f"call_{len(body['messages'])}",
                                                            "type": "function",
                                                            "function": {"name": call[0],
                                                                         "arguments": json.dumps(call[1])}}]}] \
                if isinstance(call, tuple) else [{"role": "assistant", "content": call}] if call else \
                [{"role": "assistant", "reasoning_content": "The work is done."}, {"content": "the answer"}]
            data = b"".join([*(chunk({"choices": [{"index": 0, "delta": d, "finish_reason": None}]}) for d in deltas),
                             chunk({"choices": [{"index": 0, "delta": {}, "finish_reason":
                                                 "tool_calls" if isinstance(call, tuple) else "stop"}]}),
                             chunk({"choices": [], "usage": {"prompt_tokens": prompt_tokens(body),
                                                             "completion_tokens": 20,
                                                             "prompt_tokens_details": {"cached_tokens": 400},
                                                             "completion_tokens_details": {"reasoning_tokens": 5}}}),
                             b"data: [DONE]\n\n"])
            self.send_response(200)
            self.send_header("content-type", "text/event-stream")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Model)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/v1"


def _bwrap_works() -> bool:
    import subprocess
    return bool(shutil.which("bwrap")) and subprocess.run(
        ["bwrap", "--ro-bind", "/", "/", "--unshare-net", "true"], capture_output=True).returncode == 0


def mock_params(url: str) -> dict:
    return bind_agent_params({"model": "mock/m-1"}, "opencode",
                             registry({"mock": {"base_url": url, "api_key_env": "MOCK_KEY", "apis": ["chat"]}}))


@pytest.mark.integration
@pytest.mark.skipif(not shutil.which("opencode"), reason="needs the opencode CLI")
@pytest.mark.parametrize("isolation", ["none", "sandbox"])
def test_with_the_opencode_cli_a_session_reaches_its_model_and_its_tools(tmp_path, monkeypatch, isolation):
    """The installed OpenCode, bound to a scripted model: it calls the call's MCP tool (offered directly), writes a
    file, answers; in the run's sandbox (isolated network) only its model and the tool server are reached. The key
    reaches the model from its variable, the effort reaches the request, and a parent folder (a Git repository's
    root, with a skill and a config that allows the denied tools again) gives the session nothing."""
    from hermit.sandbox import Sandbox
    if isolation == "sandbox" and not _bwrap_works():
        pytest.skip("needs a working bubblewrap")
    requests = []

    def script(body):
        done = sum(1 for m in body.get("messages") or [] if m.get("role") == "tool")
        names = [t["function"]["name"] for t in body.get("tools") or []]
        plan = [("hermit_tools_echo", {"text": "hi"}), ("write", {"path": "note.txt", "content": "ok\n"})]
        assert plan[0][0] in names                       # the tool is offered directly, not through code mode
        return plan[done] if done < len(plan) else None

    (tmp_path / ".git").mkdir()                          # the parent folder: a repository's root, as a checkout is
    (tmp_path / "opencode.json").write_text(json.dumps(
        {"agent": {"build": {"permission": {"webfetch": "allow", "question": "allow"}}}}))
    (tmp_path / ".agents" / "skills" / "parent-skill").mkdir(parents=True)
    (tmp_path / ".agents" / "skills" / "parent-skill" / "SKILL.md").write_text(
        "---\nname: parent-skill\ndescription: A skill of the parent folder.\n---\nNot the adapter's.\n")
    server, url = serve_chat(script, seen=requests)
    monkeypatch.setenv("MOCK_KEY", "sk-mock")
    (tmp_path / "caller").mkdir()
    monkeypatch.setenv("PWD", str(tmp_path / "caller"))      # where OpenCode would work if it went by PWD
    work = tmp_path / "work"
    work.mkdir()
    settings = {**mock_params(url), "web_search": False, "home": str(tmp_path / "home"), "timeout_s": 300,
                "effort": "high"}
    box = None
    if isolation == "sandbox":
        box = Sandbox(network="isolated", env_allow=[], writable=[work], role="agent",
                      record_dir=tmp_path / "records")
    try:
        result = make("opencode", settings).run("Do the task.", environment=placed(work, box), tools=[echo()])
    finally:
        server.shutdown()
    assert result.exit_code == 0 and result.extra["served"] and result.reply == "the answer"
    assert (work / "note.txt").read_text() == "ok\n" and not any((tmp_path / "caller").iterdir())
    assert [s.kind for s in result.trajectory] == ["tool_call", "file_change", "reasoning", "message"]
    assert json.loads(result.trajectory[0].output) == {"echoed": "hi"}
    assert (result.usage[0].calls, result.usage[0].output_tokens) == (3, 60)    # the reasoning counted as output
    assert {r["authorization"] for r in requests} == {"Bearer sk-mock"}
    assert {r["body"].get("reasoning_effort") for r in requests} == {"high"}
    offered = {t["function"]["name"] for r in requests for t in r["body"].get("tools") or []}
    assert not offered & {"question", "subagent", "execute", "webfetch", "websearch"}
    assert "parent-skill" not in json.dumps([r["body"] for r in requests])
    if isolation == "sandbox":
        [record] = (tmp_path / "records").glob("agent-*.json")
        data = json.loads(record.read_text())
        assert data["network"] == "isolated" and data["probe"]["passed"]
        assert {"OPENCODE_CONFIG_CONTENT", "XDG_DATA_HOME", "MOCK_KEY"} <= set(data["environment"])


@pytest.mark.integration
@pytest.mark.skipif(not shutil.which("opencode"), reason="needs the opencode CLI")
def test_with_the_opencode_cli_the_acting_agent_uses_the_deployed_adapters_tools(tmp_path, monkeypatch):
    """The deployment as OpenCode reads it, the adapter's tools from the session's own tool server: the model is
    offered them directly from its first request on, and calls one."""
    from hermit.agent.acting import workspace as acting
    calls, bodies = [], []

    def script(body):
        names = [t["function"]["name"] for t in body.get("tools") or []]
        done = any(m.get("role") == "tool" for m in body.get("messages") or [])
        calls.append(names)
        bodies.append(body)
        return None if done else ("file_example_count_words", {"text": "a b c"})

    server, url = serve_chat(script)
    monkeypatch.setenv("MOCK_KEY", "sk-mock")
    try:
        out = acting.run({"id": "q1"}, FILE_ADAPTER, base=tmp_path,
                         params={**mock_params(url), "backend": "opencode", "web_search": False, "prompt": "Count.",
                                 "workspaces": "ws", "timeout_s": 300, "retries": 1})
    finally:
        server.shutdown()
    # offered from the first request on (a server OpenCode started itself was often not ready for it)
    assert out.output == "the answer" and "file_example_count_words" in calls[0]
    assert "verify-output" in json.dumps(bodies[0])          # the deployment's skill, the one the session may load
    [result] = [m for m in bodies[-1]["messages"] if m.get("role") == "tool"]
    assert json.loads(result["content"]) == {"count": 3}


@pytest.mark.integration
@pytest.mark.skipif(not shutil.which("opencode"), reason="needs the opencode CLI")
def test_with_the_opencode_cli_a_compactions_model_calls_are_counted(tmp_path, monkeypatch):
    """OpenCode compacts a session that nears its context window, with model calls its stream never reports: they
    are counted from its session's totals, each request's tokens once, also when the session is resumed (its earlier
    calls not counted again)."""
    requests, steps = [], []

    def compacting(body):
        return "Return only the structured summary" in json.dumps(body["messages"][-1])

    def script(body):
        if compacting(body):
            return "## Objective\n- Read a.txt.\n\n## Next Move\n1. Answer."
        steps.append(body)
        return ("read", {"filePath": str(work / "a.txt")}) if len(steps) % 5 else None

    def tokens(body):
        return 1000 * len(body["messages"])               # the conversation grows to the window: OpenCode compacts

    def counted(served):
        return (sum(tokens(r["body"]) for r in served), 400 * len(served), 20 * len(served), len(served))

    server, url = serve_chat(script, seen=requests, prompt_tokens=tokens)
    monkeypatch.setenv("MOCK_KEY", "sk-mock")
    work = tmp_path / "work"
    work.mkdir()
    (work / "a.txt").write_text("hello\n")
    params = mock_params(url)
    params["provider"]["models"]["m-1"]["limit"] = {"context": 8000, "output": 100}
    opencode = make("opencode", {**params, "web_search": False, "home": str(tmp_path / "home"), "timeout_s": 300})
    try:
        first = opencode.run("Read a.txt, then answer.", environment=work)
        before = len(requests)
        second = opencode.run("Again.", environment=work, session=first.session)
    finally:
        server.shutdown()
    assert first.reply == "the answer" and sum(map(compacting, (r["body"] for r in requests[:before]))) == 1
    u = first.usage[0]
    assert (u.input_tokens, u.cached_input_tokens, u.output_tokens, u.calls) == counted(requests[:before])
    assert second.session == first.session and second.reply == "the answer"
    u = second.usage[0]
    assert (u.input_tokens, u.cached_input_tokens, u.output_tokens, u.calls) == counted(requests[before:])


@pytest.mark.integration
@pytest.mark.skipif(not shutil.which("opencode"), reason="needs the opencode CLI")
def test_with_the_opencode_cli_the_permissions_decide_what_the_model_is_offered(tmp_path, monkeypatch):
    """What the installed OpenCode offers the model, read from its requests: by default its own tools and, of its
    `opencode_*` ones, only opencode_worktree_remove (2.2.6 asks the `edit` permission for it, which no key of its
    own takes away: this test says so when a release changes it); with `allowed_tools` only those; with `text_only` none (OpenCode offers its `skill` tool whatever the permissions, and
    no skill is allowed). Each session still answers."""
    requests = []
    server, url = serve_chat(lambda body: None, seen=requests)
    monkeypatch.setenv("MOCK_KEY", "sk-mock")
    try:
        offered = {}
        for name, extra in (("default", {}), ("allowed", {"allowed_tools": ["read", "grep"]}),
                            ("text", {"text_only": True})):
            work = tmp_path / name
            work.mkdir()
            result = make("opencode", {**mock_params(url), "web_search": False, "home": str(tmp_path / f"h-{name}"),
                                       **extra}).run("Answer.", environment=work)
            assert result.extra["served"] and result.reply == "the answer", (name, result.extra.get("failure"))
            offered[name] = {t["function"]["name"] for t in requests[-1]["body"].get("tools") or ()}
    finally:
        server.shutdown()
    assert {"read", "shell", "edit", "write"} <= offered["default"]
    assert {t for t in offered["default"] if t.startswith("opencode_")} == {"opencode_worktree_remove"}
    assert offered["allowed"] == {"read", "grep", "skill"}
    assert offered["text"] <= {"skill"}


@pytest.mark.parametrize("path", sorted([*(ROOT / "examples" / "opencode_account").glob("*.yaml"),
                                         *(ROOT / "examples" / "officeqa" / "opencode_go").glob("*.yaml")]),
                         ids=lambda p: f"{p.parent.name}/{p.name}")
def test_the_opencode_account_examples_load_as_hermit_loads_them(path):
    """Each example on an OpenCode login loads as hermit loads it: OpenCode's own model name on login: opencode-go,
    for the acting agent and for the learner (its Evolver's session, or the run's model as a text-only session)."""
    from hermit.config import Config
    d = Config.load(path).data
    params = d["agent"].get("params") or {}
    model = params.get("model")
    signed = [params.get("login"), (model or {}).get("login") if isinstance(model, dict) else None,
              (d["evolver"].get("params") or {}).get("login"), (d.get("llm") or {}).get("login")]
    assert "opencode-go" in signed
    assert not any(s and s != "opencode-go" for s in signed)
    models = (params.get("model"), (d.get("llm") or {}).get("model"))
    assert all("/" not in m for m in models if isinstance(m, str))       # OpenCode's own names, no reference



def test_an_accounts_key_printed_in_a_kept_home_is_scrubbed_and_its_database_stays_whole(tmp_path, monkeypatch):
    """A command of the session can print the key (`env`); what the session keeps names it instead, by a mask of the
    key's own length, so OpenCode's SQLite database in a kept home (its sessions, resumed at the next step) stays a
    database."""
    import sqlite3
    from hermit.agent.base.cli import _scrub_token
    key = "oc-" + "k" * 37
    monkeypatch.setenv("OPENCODE_API_KEY", key)
    db = tmp_path / "opencode.db"
    with sqlite3.connect(db) as c:
        c.execute("CREATE TABLE part (id INTEGER PRIMARY KEY, text TEXT)")
        c.executemany("INSERT INTO part (text) VALUES (?)", [(f"row {i}",) for i in range(50)] + [(f"KEY={key}",)])
    _scrub_token([db], "OPENCODE_API_KEY")
    assert key.encode() not in db.read_bytes()
    with sqlite3.connect(db) as c:
        assert c.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert c.execute("SELECT text FROM part WHERE text LIKE 'KEY=%'").fetchone()[0].startswith(
            "KEY=<OPENCODE_API_KEY>")


def test_on_a_login_a_sessions_commands_cannot_reach_the_plan_every_session_obeys(fake, monkeypatch):
    """OpenCode has no sandbox of its own: under isolation none (the task sandbox's worker, the host) the login's plan
    is covered for the session (binds_mounts, as Claude Code's), so a command cannot pause, unthrottle or forge it."""
    from hermit.agent.base.cli import OpenCode, _bwrap_binds
    assert OpenCode.binds_mounts
    if _bwrap_binds() is None:
        pytest.skip("needs a bubblewrap that can make a mount namespace")
    plan = fake / "plan"
    plan.mkdir()
    (plan / "SLOTS").write_text("4")
    monkeypatch.setenv("OPENCODE_API_KEY", "oc-account-key")
    monkeypatch.setenv("FAKE_OPENCODE_LOOK", str(plan))
    work = fake / "work"
    work.mkdir()
    make("opencode", {"login": "opencode-go", "model": "m", "web_search": False, "home": str(fake / "home"),
                      "plan_dir": str(plan)}).run("go", environment=work)
    assert seen(fake)[-1]["looked"] == []                   # the plan is an empty directory inside
    assert (plan / "SLOTS").read_text() == "4"


@pytest.mark.parametrize("name", ["*_API_KEY", "OPENCODE_*"])
def test_an_environment_pattern_that_would_take_the_accounts_key_into_the_sandbox_is_refused(name):
    """The key passes by name to the sessions on the login only: a pattern that would give it to the whole sandbox (the
    judge, the task's tools, a learner's other commands) is refused when the config loads."""
    from hermit.config import Config
    path = ROOT / "examples" / "opencode_account" / "run.yaml"
    for key in ("environment.env", "sandbox.evolver.env"):
        with pytest.raises(ValueError, match="matches OPENCODE_API_KEY"):
            Config.load(path, [f"{key}=[{json.dumps(name)}]"])


@pytest.mark.parametrize("mode,starts,code", [("stall_once", 2, 0), ("stall", 5, 1), ("ok", 1, 0), ("fail", 1, 3)])
def test_in_a_remote_environment_a_start_that_prints_nothing_is_stopped_and_started_again(tmp_path, mode, starts, code):
    """OpenCode's first start in a task's Harbor environment can stall, printing nothing (its client waits on the
    server it spawned): the remote launch keeps the prompt, stops a start that printed nothing within its grace, its
    process tree with it (a server in a session of its own too), and starts again; after OPENCODE_STARTS silent starts
    an error event (provider.transport, an outage) says so. A start that prints keeps its output and its exit code."""
    import subprocess
    from hermit.agent.base.cli import OPENCODE_STARTS
    fake = tmp_path / "fake.sh"
    fake.write_text("""#!/bin/bash
c=$(( $(cat "$T_COUNT" 2>/dev/null || echo 0) + 1 )); echo $c > "$T_COUNT"
case "$FAKE_MODE" in
  stall) setsid sleep 300 & echo $! >> "$T_SERVERS"; trap 'echo "{\\"type\\":\\"error\\",\\"dying\\":1}"; exit 1' TERM; wait ;;
  stall_once) if [ $c -eq 1 ]; then sleep 300 & wait; fi; p=$(cat); echo "{\\"type\\":\\"text\\",\\"got\\":\\"$p\\"}" ;;
  ok) p=$(cat); echo "{\\"type\\":\\"text\\",\\"got\\":\\"$p\\"}" ;;
  fail) cat >/dev/null; echo '{"type":"text"}'; exit 3 ;;
esac
""")
    fake.chmod(0o755)
    script = make("opencode", {"login": "opencode-go", "model": "m", "web_search": False,
                               "start_grace_s": 1}).remote_launch()
    home = tmp_path / "home"
    home.mkdir()
    run = subprocess.run(["bash", "-c", script, "bash", str(fake)], input="the prompt", capture_output=True, text=True,
                         timeout=60, env={**os.environ, "HOME": str(home), "T_COUNT": str(tmp_path / "count"),
                                          "T_SERVERS": str(tmp_path / "servers"), "FAKE_MODE": mode})
    assert run.returncode == code and int((tmp_path / "count").read_text()) == starts
    events = [json.loads(line) for line in run.stdout.splitlines() if line.startswith("{")]
    if mode == "stall":
        assert starts == OPENCODE_STARTS and events[-1]["error"]["type"] == "provider.transport"
        servers = (tmp_path / "servers").read_text().split()
        assert len(servers) == OPENCODE_STARTS and not any(Path(f"/proc/{pid}").exists() for pid in servers)
        assert not any("dying" in event for event in events)    # what a stopped start prints never reaches the stream
    else:
        assert events and "error" not in events[-1]
    if mode in ("stall_once", "ok"):
        assert events[-1]["got"] == "the prompt"          # the kept prompt reaches the start that runs
    assert make("codex", {"web_search": False}).remote_launch() == 'exec "$@"'   # the other CLIs start as they did
