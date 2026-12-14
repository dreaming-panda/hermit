"""The stand-in `opencode` the methods' OpenCode tests run (tests/methods/*/test_*_on_opencode.py): a script on PATH
that replays a stream the real CLI printed (tests/fixtures/opencode), makes the edits a test names and records what
each call was given. No test reaches a real host or needs the real CLI."""
import json
import os
from pathlib import Path
import stat
import sys

import pytest

from hermit.agent.model.backends import bind_agent_params, registry

ROOT = Path(__file__).resolve().parents[1]
STREAMS = ROOT / "tests" / "fixtures" / "opencode"
LOGIN_MODEL = "deepseek-v4.1-flash"                  # a model as OpenCode names it, on login: opencode-go

SCRIPT = f'''#!{sys.executable}
"""A stand-in for `opencode run --format json ...`: records its arguments, working directory, home files, its inline
config, the keys it was given and stdin, makes the edits in edits.json (relative to its working directory), then prints
stream.jsonl and exits with code.txt's code."""
import json, os, sys
from pathlib import Path
here = Path(__file__).resolve().parent
if sys.argv[1:] == ["--version"]:
    print("2.2.6")
    sys.exit(0)
home = Path(os.environ["OPENCODE_CONFIG"]).parent
seen = {{"args": sys.argv[1:], "cwd": os.getcwd(), "stdin": sys.stdin.read(),
         "files": {{p.name: p.read_text() for p in sorted(home.iterdir())
                   if p.is_file() and p.suffix in (".json", ".md")}},
         "config": json.loads(os.environ.get("OPENCODE_CONFIG_CONTENT") or "{{}}"),
         "keys": sorted(k for k in os.environ if k.endswith("_KEY"))}}
with open(here / "seen.jsonl", "a") as f:
    f.write(json.dumps(seen) + "\\n")
for name, text in json.loads((here / "edits.json").read_text()).items():
    Path(name).parent.mkdir(parents=True, exist_ok=True)
    Path(name).write_text(text)
sys.stdout.write((here / "stream.jsonl").read_text())
sys.exit(int((here / "code.txt").read_text()))
'''


class Stand:
    def __init__(self, folder: Path):
        self.folder = folder

    def play(self, stream: str = "resume", reply: str | None = None, edits: dict | None = None, cut: bool = False,
             code: int | None = None) -> None:
        """The next calls replay `stream` (a file of tests/fixtures/opencode), `reply` as the final answer, and make
        `edits`; with `cut`, the last step ends at its output limit. `resume` has no tool calls, `success` has three;
        a `failure_*` stream exits 1, as OpenCode does, unless `code` says otherwise."""
        text = (STREAMS / f"{stream}.jsonl").read_text()
        if cut:
            text = text.replace('"reason":"stop"', '"reason":"length"')
        (self.folder / "stream.jsonl").write_text(
            text if reply is None else text.replace('"text":"the answer"', f'"text":{json.dumps(reply)}'))
        (self.folder / "edits.json").write_text(json.dumps(edits or {}))
        (self.folder / "code.txt").write_text(str(code if code is not None else int(stream.startswith("failure"))))

    def seen(self) -> list[dict]:
        """What each call so far was given, and forget them."""
        path = self.folder / "seen.jsonl"
        out = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
        path.unlink(missing_ok=True)
        return out


@pytest.fixture
def opencode_stand(tmp_path, monkeypatch):
    folder = tmp_path / "opencode-bin"
    folder.mkdir()
    exe = folder / "opencode"
    exe.write_text(SCRIPT)
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{folder}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_KEY", "sk-fake")
    monkeypatch.setenv("OPENCODE_API_KEY", "oc-account-key")
    stand = Stand(folder)
    stand.play()
    return stand


def bound_params(key_env: str = "FAKE_KEY", **more) -> dict:
    """A learner's params with its model bound for OpenCode (`fake/m-1`, its key in `key_env`), as the Evolver's
    loader binds them."""
    backends = registry({"fake": {"base_url": "http://127.0.0.1:9/v1", "api_key_env": key_env, "apis": ["chat"],
                                  "prices": {"m-1": {"input": 1.0, "cached_input": 0.1, "output": 2.0}}}})
    return {**bind_agent_params({"model": "fake/m-1", "backend": "opencode"}, "opencode", backends),
            "web_search": False, **more}


def login_params(login: str = "opencode-go", **more) -> dict:
    """A learner's params on the user's OpenCode account: the model by OpenCode's name, no binding."""
    return {"backend": "opencode", "login": login, "model": LOGIN_MODEL, "web_search": False, **more}
