"""The patch `python -m hermit.harbor.dataset prepare` runs on LAB-Bench FigQA's tasks for Modal sandboxes
(benchmark.yaml: dataset.patch): LAB-Bench's own patch (../utils/patches.py: the shuffle's seed, the verifier's
fallback, and the agent's network: an allowlist of PyPI, since the public dataset on Hugging Face gives the answers),
then OpenCode in each task's image.

OpenCode. A Modal sandbox mounts nothing of this machine, and Harbor's installer (its opencode-v2 agent: Node by nvm,
then npm) takes about 7 minutes a trial, where the agent takes under one. So each image gets OpenCode 2.2.6 on its
PATH: npm's @opencode/cli-linux-x64 2.2.6, the same binary OpenCode's own package installs (byte for byte the
release this machine runs), its archive checked against the sha256 below, fetched by the image's own Python (no curl
in python:3.11-slim). The step goes before the image's `WORKDIR /app`, after the packages every task installs alike,
so the layer is the same in every task's image and Modal builds it once. Hermit finds `opencode` on the sandbox's
PATH and installs nothing.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

_UTILS = Path(__file__).resolve().parent.parent / "utils" / "patches.py"
_spec = importlib.util.spec_from_file_location("labbench_patches", _UTILS)
_base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_base)

OPENCODE_URL = "https://registry.npmjs.org/@opencode/cli-linux-x64/-/cli-linux-x64-2.2.6.tgz"
OPENCODE_SHA256 = "dfcd69f1d511ae10ed626768b41d84b8100cc4aa64cecb69da38ba7a29d33551"
MARK = "# Hermit (Modal): OpenCode 2.2.6 in the image"
STEP = (f"{MARK}, on PATH, so no trial installs it (modal/patches.py)\n"
        f"RUN python3 -c \"import urllib.request; urllib.request.urlretrieve('{OPENCODE_URL}', '/tmp/opencode.tgz')\" \\\n"
        f" && echo \"{OPENCODE_SHA256}  /tmp/opencode.tgz\" | sha256sum -c - \\\n"
        " && tar -xzf /tmp/opencode.tgz -C /tmp package/bin/opencode \\\n"
        " && install -m 755 /tmp/package/bin/opencode /usr/local/bin/opencode \\\n"
        " && rm -rf /tmp/opencode.tgz /tmp/package\n\n")
ANCHOR = "WORKDIR /app\n"


def patch_tasks(tasks: Path) -> str:
    """OpenCode in every task's Dockerfile, then LAB-Bench's patch; what was done. Idempotent (a Dockerfile counts as
    done only with this exact step before its anchor); every Dockerfile is read before any task is changed, and one
    in neither form (no single anchor, or a changed step) is refused."""
    files = sorted(Path(tasks).glob("*/environment/Dockerfile"))
    if not files:
        raise ValueError(f"no */environment/Dockerfile under {tasks}: not LAB-Bench's tasks")
    edits, already = [], 0
    for file in files:
        text = file.read_text(encoding="utf-8")
        if text.count(STEP + ANCHOR) == 1:
            already += 1
        elif MARK not in text and text.count(ANCHOR) == 1:
            edits.append((file, text.replace(ANCHOR, STEP + ANCHOR)))
        else:
            raise ValueError(f"{file}: neither as published (one `WORKDIR /app`) nor with this patch's OpenCode step; "
                             "read it first")
    said = _base.patch_tasks(tasks)                  # refuses, changing nothing, what it does not know
    for file, text in edits:
        file.write_text(text, encoding="utf-8")
    return f"{said}; Dockerfile: {len(edits)} with OpenCode 2.2.6, {already} already"
