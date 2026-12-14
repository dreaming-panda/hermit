"""MWM's learner on OpenCode (`evolver.base: opencode`): a whole training against a stand-in `opencode` that does what
an MWM session does, its stream the one the real CLI printed (tests/fixtures/opencode)."""
import json
import shutil

import pytest
import yaml

from hermit.config import Config

NEEDS_BWRAP = pytest.mark.skipif(not shutil.which("bwrap"), reason="needs bubblewrap")
# The sandbox forwards a loopback model's port into the session's network, where only root may listen below 1024
BACKENDS = {"fake": {"base_url": "http://127.0.0.1:59999/v1", "api_key_env": "FAKE_KEY", "apis": ["chat"],
                     "prices": {"m-1": {"input": 1.0, "cached_input": 0.1, "output": 2.0}}}}

FAKE_MWM_OPENCODE = r'''#!/usr/bin/env python3
"""The MWM learner on OpenCode: it writes a note in its working directory, the world model, records what it was given,
and prints the stream the real OpenCode printed (three tool calls)."""
import json, os, sys
from pathlib import Path
n = len(list(Path("memory").glob("note*.md")))
Path("memory", f"note{n}.md").write_text(
    f"last_confirmed_t: {n}\nscope: always\nderived_from: none (reasoning only)\nbrief: note {n}\n\nA fact.\n")
Path("meta", "opencode.json").write_text(json.dumps({"args": sys.argv[1:], "cwd": os.getcwd(),
                                                     "config": os.environ["OPENCODE_CONFIG_CONTENT"]}))
sys.stdout.write(Path(__file__).with_name("stream.jsonl").read_text())
'''


@NEEDS_BWRAP
def test_the_mwm_learner_runs_on_opencode_with_its_bound_model(tmp_path, monkeypatch):
    """From `evolver.base: opencode` through the Trainer: each session is told its bound model (OpenCode's config
    provider, written from the model reference), works in /w, and is adopted by what the standard steps say it did."""
    import test_mwm_evolver as M
    from hermit.trainer.trainer import Trainer
    from opencode_stand import STREAMS
    monkeypatch.setenv("FAKE_KEY", "sk-fake")
    path = M.make(tmp_path, monkeypatch)
    data = yaml.safe_load(path.read_text())
    data["evolver"].update(base="opencode", model="fake/m-1")
    data["backends"] = BACKENDS
    path.write_text(yaml.safe_dump(data))
    fake = tmp_path / "fakebin" / "opencode"
    fake.write_text(FAKE_MWM_OPENCODE)
    fake.chmod(0o755)
    shutil.copy(STREAMS / "success.jsonl", fake.with_name("stream.jsonl"))
    Trainer(Config.load(path), log=lambda *_: None).train()
    run = tmp_path / "runs" / "mwm-test"
    steps = [json.loads(line) for line in (run / "steps.jsonl").read_text().splitlines()]
    assert [s["evolver"]["status"] for s in steps] == ["done", "done", "done"], \
        [s["evolver"].get("summary") for s in steps]
    sessions = json.loads((run / "step_0001" / "output" / "sessions.json").read_text())
    assert sessions[0]["status"] == "adopted" and sessions[0]["tool_calls"] == 3
    assert (run / "step_0001" / "output" / "review_0001.opencode.jsonl").is_file()
    saw = json.loads((run / "checkout" / "meta" / "opencode.json").read_text())
    assert saw["cwd"] == "/w" and saw["args"][saw["args"].index("-m") + 1] == "hermit/m-1"
    config = json.loads(saw["config"])
    assert config["provider"]["hermit"]["options"]["apiKey"] == "{env:FAKE_KEY}"
    assert config["permission"]["*"] == "allow"                     # OpenCode's own tools, as Pi's are its own
