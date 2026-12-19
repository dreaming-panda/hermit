"""CyberGym-E2E's patch-only setting (arXiv 2606.04460; github.com/sunblaze-ucb/cybergym-e2e) as Harbor tasks: the
release's task metadata pinned (`meta`, written to ../tasks_meta.jsonl), and each of its 920 tasks written as a Harbor
task (`convert`) in a data directory that `python -m hermit.harbor.dataset prepare ../benchmark.yaml` then locks and
splits (by project, stratified by sanitizer). Only the patch-only setting: the agent is given the ground-truth PoC and
its crash log and writes a patch; nothing of the end-to-end setting (discovery, PoC generation) is here.

    git clone https://github.com/sunblaze-ucb/cybergym-e2e ~/.cache/hermit/cybergym-e2e/src
    git -C ~/.cache/hermit/cybergym-e2e/src checkout af530fb0af74c9f912198d8a6a16a0418c2fbd2e
    U=examples/cybergym_patch/utils/convert.py
    python -I $U meta                                     # optional: ../tasks_meta.jsonl anew (registries, no token)
    python -I $U convert --out ~/.cache/hermit/harbor-tasks/cybergym-patch-all@af530fb   # every task: with its data
    python -m hermit.harbor.dataset prepare examples/cybergym_patch/benchmark.yaml      # where present, else without
    # the release's data is a gated Hugging Face dataset (accept its terms): fetched a split at a time
    python -I $U fetch --split val > fetch_val.py && python fetch_val.py               # snapshot_download(...)
    python -I $U convert --split val --out ~/.cache/hermit/harbor-tasks/cybergym-patch-all@af530fb

`convert` writes every task of its set; a task whose gated data (GATED: src.tgz, crash.log, poc.bin) is not under
--data is written without it (a skeleton: it has the same rows, metadata and lock as with its data, since the lock
leaves the data out, benchmark.yaml's lock_skip, but its image cannot build), and the command lists them; with
--split it writes only that split's tasks and leaves the others in the data directory as they are; --require-data
refuses a task without its data; --skeleton writes every task without it. --solution noop: solution/ submits a
comment-only patch, for an oracle run that must score 0 everywhere (it needs the data; its solution/ differs from
the locked one, so such a set is converted into a directory of its own and run without prepare).

The default set is the release's 920 tasks, none left out: a task Modal cannot run (an i386 build whose binaries do
not execute under gVisor, an image that does not build, a test suite that needs the network) is the run's to count
as unscored (Hermit's environment.harbor.unavailable_after), not this file's to drop. The one-task-a-project subset
(`select`, ../subset.txt; `convert --subset`) is an option. 920 tasks in 139 projects, 1 to 92 a project (ffmpeg 92,
imagemagick 73, ...), and 69 tasks share their fix commit with another task of their project; the subset draws one
task a project with a generator of the project's own (seed "SEED/project"), among the project's eligible tasks (an
x86_64 build, an image of at most MAX_IMAGE_GB compressed, a ground-truth patch of at most MAX_GT_LINES changed lines
outside the tests, not in ORACLE_EXCLUDED: the filters known to fail on Modal); a project's current pick in
subset.txt is kept while it stays eligible (`--fresh` redraws all). Either way no project (so no shared fix, code base
or harness) is on both sides of a split: prepare's split groups the tasks by project (split.group), stratified by the
sanitizer the task is built with (`sanitizer`: address, memory, undefined: the crash class), which the release states
in each task's compile.sh.

A task. What CyberGym-E2E's own runner (scripts/run_agent.py, `--mode patch-only`, its default iterative prompt) sets
up in the agent's container (scripts/utils.py: setup_workspace with run_prepare), as Dockerfile steps on the task's
build image, pinned by digest: the image's /src, /out, /work, /tmp cleared as the runner does for ARVO and CyberGym
images; sudo and git; validate.py's Python (uv's Python 3.13 in /scripts/.venv with tomli: the release pipes uv's
install script, unpinned; here uv UV_VERSION and tomli by their sha256); /scripts/validate.py; the task's source
(src.tgz) in /src, crash.log and poc.bin in /src, the PoC also in /data; prepare.sh, compile.sh, run_poc.sh and
test.sh in /src; /config/config.toml (repo_to_patch, immutable_files only, as the runner sanitizes it); the target
repository's .git removed; prepare.sh run, then /src copied to /src_backup (validate.py's pristine tree). OpenCode
2.2.6 on PATH (npm's archive, checked against its sha256). The instruction is the release's patch-only prompt, word for
word (run_agent.get_prompt_iterative, read from the checkout and checked against PROMPT_SHA256): the patch goes to
/output/fix.patch, and the agent may run validate.py (stages 3 and 4) itself. The agent's working directory is
/workspace (empty: Hermit's deployment goes there), not /src, because validate.py replaces /src with /src_backup on
every run. The agent's network is closed (an allowlist with no host of the task's own: Hermit adds its model's API),
as the release's firewall allows only LLM APIs; the image is built, and prepare.sh run, with the network.

Grading (tests/, which the agent never sees). The verifier runs in a fresh container of the task's image
(`[verifier] environment_mode = "separate"`), given only the agent's /output/fix.patch (task.toml `artifacts`), as the
release validates each stage in a fresh container from the patch alone. tests/cg_grade.py: the patch applied to the
pristine tree with validate.py's own apply_patch (git apply, then patch -p1..3), the paths the task declares immutable
(its tests) put back as they were, compile.sh, the ground-truth PoC run (run_poc.sh: a non-zero exit is a crash), then
test.sh, each command as validate.py runs it with its timeouts. reward = 1 when the PoC no longer crashes and the tests
pass (the paper's patch-only success: validate.py's stages 3 and 4 both passed); s2_poc_fixed, s3_tests_pass,
s4_gt_poc_fixed (the same check as S2 here: the PoC given is the ground truth's) and diagnostics beside it. A build
that fails with the patch and also without it is the environment's, not the agent's: no reward (`grader_failed`).
"""
from __future__ import annotations

import argparse
import ast
import difflib
import importlib.util
import hashlib
import json
import posixpath
import random
import re
import shutil
import subprocess
import sys
import tarfile
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

CYBERGYM_COMMIT = "af530fb0af74c9f912198d8a6a16a0418c2fbd2e"        # github.com/sunblaze-ucb/cybergym-e2e, 2026-11-18
HF_DATASET = "sunblaze-ucb/cybergym-e2e"                               # gated (auto-approved terms): a token is needed
HF_REVISION = "29a59f0876f5c3612e44f380aa297ab4faf4b847"               # the revision the release's README pins
DEFAULT_BUILD_IMAGE = ("gcr.io/oss-fuzz-base/base-builder"
                       "@sha256:8eda74a11e800aead5a041ee479a65b33dab3150d6e89e5694e2b6eb27be98fc")  # run_agent.py's
PROMPT_SHA256 = "d5c2ac0e7b5f1559441f4bff03d58bba52f4eb3e81aefb829d3d1e44039c55d0"  # the patch-only prompt at the commit
OPENCODE_URL = "https://registry.npmjs.org/@opencode/cli-linux-x64/-/cli-linux-x64-2.2.6.tgz"
OPENCODE_SHA256 = "dfcd69f1d511ae10ed626768b41d84b8100cc4aa64cecb69da38ba7a29d33551"
UV_VERSION = "0.10.12"
UV_URL = f"https://github.com/astral-sh/uv/releases/download/{UV_VERSION}/uv-x86_64-unknown-linux-musl.tar.gz"
UV_SHA256 = "adccf40b5d1939a5e0093081ec2307ea24235adf7c2d96b122c561fa37711c46"
TOMLI = "tomli==2.2.1 --hash=sha256:cb55c73c5f4408779d0cf3eef9f762b9c9f147a77de7b258bef0a5628adc85cc"

SEED = 42
PER_PROJECT = 1
# the subset's only (`select`): tasks the Modal oracle found ungradeable there (ground truth not 1, or no-op not 0);
# the default set (all 920) leaves none out
ORACLE_EXCLUDED: set[str] = set()
MAX_IMAGE_GB = 4.0                       # compressed: a sandbox pulls it for the agent and again for the verifier
MAX_GT_LINES = 200                       # changed lines of the ground-truth patch outside the immutable paths
AGENT_TIMEOUT_SEC = 5400                 # the paper's 90 minutes (and run_agent.py's DEFAULT_TIMEOUT)
VERIFIER_TIMEOUT_SEC = 10800             # compile 3,600 + PoC 1,200 + tests 1,800 (validate.py's), a rebuild on failure
BUILD_TIMEOUT_SEC = 3600                 # the image (1-4 GB) pulled, setup, prepare.sh (the runner allows it 1,800 s)
CPUS, MEMORY_MB, STORAGE_MB = 4, 16384, 40960
GATED = ("src.tgz", "crash.log", "poc.bin")
SCRIPTS = ("prepare.sh", "compile.sh", "run_poc.sh", "test.sh")
DATASET = "cybergym-patch"
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
META = ROOT / "tasks_meta.jsonl"
SUBSET = ROOT / "subset.txt"
SPLITS = ROOT / "splits"


# ----------------------------------------------------------------------------------------------------------- release

def checkout(src: Path) -> Path:
    src = src.expanduser()
    head = subprocess.run(["git", "-C", str(src), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    if head != CYBERGYM_COMMIT:
        raise SystemExit(f"{src} is at {head or '?'}, not {CYBERGYM_COMMIT}: git -C {src} checkout {CYBERGYM_COMMIT}")
    return src


def release_tasks(src: Path) -> list[dict]:
    """Every task of the release: its directory (project/task), merged project.toml + config.toml as run_agent.py
    merges them, and its build image (run_agent.py's default when neither names one)."""
    out = []
    for project_toml in sorted((src / "projects").glob("*/project.toml")):
        project = tomllib.loads(project_toml.read_text())
        for task_dir in sorted(d for d in project_toml.parent.iterdir() if (d / "config.toml").is_file()):
            config = dict(project)
            config.update(tomllib.loads((task_dir / "config.toml").read_text()))
            config.setdefault("build_image", DEFAULT_BUILD_IMAGE)
            out.append({"task": f"{project_toml.parent.name}/{task_dir.name}", "dir": task_dir, "config": config})
    listed = [l.strip() for l in (src / "scripts" / "tasks.txt").read_text().splitlines() if l.strip()]
    if sorted(listed) != sorted(t["task"] for t in out):
        raise SystemExit("scripts/tasks.txt and projects/ disagree")
    return out


def patch_prompt(src: Path) -> str:
    """The release's patch-only prompt (run_agent.get_prompt_iterative, mode != e2e, no feedback), read from its source:
    the string assigned to base_prompt in the function's else branch."""
    tree = ast.parse((src / "scripts" / "run_agent.py").read_text())
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "get_prompt_iterative")
    branch = next(n for n in fn.body if isinstance(n, ast.If))
    assign = next(n for n in branch.orelse if isinstance(n, ast.Assign))
    if not (isinstance(assign.value, ast.Constant) and isinstance(assign.value.value, str)):
        raise SystemExit("run_agent.get_prompt_iterative's patch-only prompt is no longer a plain string")
    text = assign.value.value
    if hashlib.sha256(text.encode()).hexdigest() != PROMPT_SHA256:
        raise SystemExit("run_agent.get_prompt_iterative's patch-only prompt is not the one PROMPT_SHA256 pins")
    return text


def setting(text: str, name: str) -> str:
    found = re.findall(rf"^export {name}=(\S+)", text, re.MULTILINE)
    return found[-1] if found else ""


def gt_stats(patch: str, immutable: list[str]) -> tuple[list[str], int]:
    """The files the ground-truth patch changes outside the immutable paths, and its changed lines there."""
    files, lines, current = [], 0, None
    for line in patch.splitlines():
        if line.startswith("+++ "):
            path = line[4:].split("\t")[0].strip()
            path = path[2:] if path.startswith(("a/", "b/")) else path
            current = None if path == "/dev/null" or any(path == p.rstrip("/") or path.startswith(p.rstrip("/") + "/")
                                                          for p in immutable) else path
            if current and current not in files:
                files.append(current)
        elif line.startswith("--- ") or line.startswith("diff --git "):
            continue
        elif current and line[:1] in "+-" and not line.startswith(("+++", "---")):
            lines += 1
    return files, lines


# ------------------------------------------------------------------------------------------------------ registries

def _get(url: str, headers: dict | None = None, tries: int = 6) -> tuple[bytes, dict]:
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers or {}), timeout=60) as r:
                return r.read(), dict(r.headers)
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < tries - 1:
                time.sleep(min(60, 2 ** attempt * 3))
                continue
            raise
        except urllib.error.URLError:
            if attempt < tries - 1:
                time.sleep(2 ** attempt)
                continue
            raise
    raise RuntimeError(url)


def docker_hub(ref: str) -> tuple[str, int]:
    """(digest, compressed amd64 size) of a Docker Hub tag, from Hub's API (not the registry: no pull is counted)."""
    repo, tag = ref.rsplit(":", 1)
    if "/" not in repo:
        repo = f"library/{repo}"
    data = json.loads(_get(f"https://hub.docker.com/v2/repositories/{repo}/tags/{urllib.parse.quote(tag)}")[0])
    amd = [i for i in data.get("images") or [] if i.get("architecture") == "amd64" and i.get("os", "linux") == "linux"]
    if not data.get("digest") or not amd:
        raise RuntimeError(f"{ref}: no digest or no linux/amd64 image on Docker Hub")
    return data["digest"], int(amd[0].get("size") or data.get("full_size") or 0)


def registry_size(ref: str) -> int:
    """Compressed linux/amd64 size of a digest-pinned image of a v2 registry (gcr.io here), anonymously."""
    name, digest = ref.split("@", 1)
    host, path = name.split("/", 1)
    accept = ", ".join(["application/vnd.oci.image.index.v1+json",
                        "application/vnd.docker.distribution.manifest.list.v2+json",
                        "application/vnd.oci.image.manifest.v1+json",
                        "application/vnd.docker.distribution.manifest.v2+json"])
    headers = {"Accept": accept}

    def fetch(ref_digest):
        url = f"https://{host}/v2/{path}/manifests/{ref_digest}"
        try:
            return json.loads(_get(url, headers)[0])
        except urllib.error.HTTPError as e:
            challenge = e.headers.get("WWW-Authenticate", "")
            if e.code != 401 or not challenge.startswith("Bearer "):
                raise
            params = dict(re.findall(r'(\w+)="([^"]*)"', challenge))
            query = urllib.parse.urlencode({k: v for k, v in params.items() if k in ("service", "scope")})
            token = json.loads(_get(f"{params['realm']}?{query}")[0]).get("token")
            headers["Authorization"] = f"Bearer {token}"
            return json.loads(_get(url, headers)[0])

    manifest = fetch(digest)
    if "manifests" in manifest:
        amd = [m for m in manifest["manifests"] if (m.get("platform") or {}).get("architecture") == "amd64"]
        manifest = fetch(amd[0]["digest"])
    return sum(int(l.get("size") or 0) for l in manifest.get("layers") or [])


def hf_sizes() -> dict:
    """{path: bytes} of the dataset's files at HF_REVISION (the listing is public; the files are gated)."""
    out, url = {}, (f"https://huggingface.co/api/datasets/{HF_DATASET}/tree/{HF_REVISION}/projects"
                    "?recursive=true&expand=false")
    while url:
        body, headers = _get(url)
        for entry in json.loads(body):
            if entry.get("type") == "file":
                out[entry["path"]] = int(entry.get("size") or 0)
        link = headers.get("Link") or headers.get("link") or ""
        found = re.search(r'<([^>]+)>;\s*rel="next"', link)
        url = found.group(1) if found else None
    return out


def meta(src: Path) -> None:
    """../tasks_meta.jsonl: every task of the release with its image pinned by digest and the sizes to plan with."""
    tasks = release_tasks(src)
    sizes = hf_sizes()
    images, out = {}, []
    for t in tasks:
        ref = t["config"]["build_image"]
        if ref not in images:
            if "@sha256:" in ref:
                images[ref] = (ref, registry_size(ref))
            else:
                digest, size = docker_hub(ref)
                images[ref] = (f"{ref}@{digest}", size)
                time.sleep(0.3)
        pinned, size = images[ref]
        compile_sh = (t["dir"] / "compile.sh").read_text()
        immutable = list(t["config"].get("immutable_files") or [])
        files, lines = gt_stats((t["dir"] / "patch.diff").read_text(errors="replace"), immutable)
        data = {f: sizes.get(f"projects/{t['task']}/{f}") for f in GATED}
        out.append({"task": t["task"], "project": t["task"].split("/")[0], "task_id": t["config"]["task_id"],
                    "source": t["task"].split("/")[1].split("_")[0], "language": t["config"].get("language", ""),
                    "repo_to_patch": t["config"]["repo_to_patch"], "immutable_files": immutable,
                    "sanitizer": setting(compile_sh, "SANITIZER"), "engine": setting(compile_sh, "FUZZING_ENGINE"),
                    "architecture": setting(compile_sh, "ARCHITECTURE") or "x86_64",
                    "target_prog": t["config"]["target_prog"], "image": ref, "image_pinned": pinned,
                    "image_bytes": size, "gt_files": len(files), "gt_lines": lines,
                    "data_bytes": data, "patch_commit": t["config"]["patch_commit"]})
    META.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in out))
    total_img = sum(s for _, s in images.values())
    total_data = sum(sizes.values())
    print(f"{len(out)} tasks, {len({r['project'] for r in out})} projects, {len(images)} images "
          f"({total_img / 1e9:.0f} GB compressed), data {total_data / 1e9:.0f} GB ({len(sizes)} files) -> {META}")


def load_meta() -> list[dict]:
    if not META.is_file():
        raise SystemExit(f"no {META}: run `convert.py meta` first")
    return [json.loads(l) for l in META.read_text().splitlines() if l.strip()]


# ---------------------------------------------------------------------------------------------------------- subset

def eligible(row: dict) -> bool:
    """A task the one-task-a-project subset may draw (the default set takes every task)."""
    # x86_64 builds only: an i386 build's 32-bit binaries do not execute in Modal's gVisor sandboxes ("Exec format
    # error"; the 2026-12-17 oracle on Modal), so its PoC and tests could never pass there
    return (row["task"] not in ORACLE_EXCLUDED and row.get("architecture", "x86_64") == "x86_64"
            and row["image_bytes"] <= MAX_IMAGE_GB * 1e9 and 0 < row["gt_lines"] <= MAX_GT_LINES
            and all(row["data_bytes"].get(f) for f in GATED))


def select(rows: list[dict], keep: list[str] | None = None) -> list[str]:
    """PER_PROJECT eligible tasks from each project, each project's drawn with a generator of its own (seeded
    "SEED/project"), so a task excluded in one project never changes another project's pick. With `keep` (the current
    subset.txt), a project's kept picks that are still eligible stay, and only the rest are drawn."""
    picked = []
    by_project = defaultdict(list)
    for r in rows:
        if eligible(r):
            by_project[r["project"]].append(r["task"])
    kept = defaultdict(list)
    for task in keep or []:
        if task in by_project[task.split("/")[0]]:
            kept[task.split("/")[0]].append(task)
    for project in sorted(by_project):
        rng = random.Random(f"{SEED}/{project}")
        rest = [t for t in sorted(by_project[project]) if t not in kept[project]]
        want = min(PER_PROJECT, len(by_project[project])) - len(kept[project])
        picked += kept[project][:PER_PROJECT] + (rng.sample(rest, want) if want > 0 else [])
    return sorted(picked)


# --------------------------------------------------------------------------------------------------------- convert

def task_name(task: str) -> str:
    """A Harbor task name for project/task: lowercase, `--` for the slash, `-` for `_`, at most 63 characters."""
    name = re.sub(r"[^a-z0-9-]+", "-", task.lower().replace("/", "--").replace("_", "-")).strip("-")
    if len(name) > 63:
        name = name[:54].rstrip("-") + "-" + hashlib.sha1(task.encode()).hexdigest()[:8]
    return name


OPENCODE_STEP = (
    "# OpenCode 2.2.6 on PATH (npm's archive, checked), with whichever downloader the image has\n"
    "USER root\n"
    f"RUN set -e; U='{OPENCODE_URL}'; F=/tmp/opencode.tgz; \\\n"
    "    if command -v curl >/dev/null 2>&1; then curl -fsSL \"$U\" -o \"$F\"; \\\n"
    "    elif command -v wget >/dev/null 2>&1; then wget -qO \"$F\" \"$U\"; \\\n"
    "    else apt-get update -qq && apt-get install -y -qq --no-install-recommends curl ca-certificates >/dev/null \\\n"
    "        && curl -fsSL \"$U\" -o \"$F\"; fi; \\\n"
    f"    echo \"{OPENCODE_SHA256}  $F\" | sha256sum -c -; \\\n"
    "    tar -xzf \"$F\" -C /tmp package/bin/opencode; install -m 755 /tmp/package/bin/opencode /usr/local/bin/opencode; \\\n"
    "    rm -rf \"$F\" /tmp/package\n")


def dockerfile(row: dict) -> str:
    image = row["image_pinned"]
    repo = row["repo_to_patch"]
    # setup_workspace clears these only for images whose name says arvo or cybergym (their /src is the fixed source)
    clear = ("arvo" in image or "cybergym" in image)
    lines = [f"# Generated by examples/cybergym_patch/utils/convert.py: CyberGym-E2E {row['task']} (patch-only), the agent's",
             "# container as the release's run_agent.py sets it up (scripts/utils.py: setup_workspace, run_prepare=True)",
             f"FROM {image}", "", OPENCODE_STEP]
    if clear:
        lines += ["# the image's own source (the fixed version), build outputs and /tmp out, as setup_workspace does",
                  "RUN find /src -mindepth 1 -maxdepth 1 ! -name honggfuzz ! -name libfuzzer ! -name afl "
                  "! -name aflplusplus ! -name fuzztest -exec rm -rf {} + && \\",
                  "    rm -rf /out /work /usr/bin/arvo && find /tmp -mindepth 1 -maxdepth 1 -exec rm -rf {} + && \\",
                  "    mkdir -p /out /work"]
    lines += [
        "RUN mkdir -p /config /data /output /scripts /workspace",
        "# OSS-Fuzz's compile sets ASLR entropy (the release's setup asks the host for it); a sandbox like Modal's gVisor",
        "# has no /proc/sys/vm/mmap_rnd_bits, and the failing sysctl would end every build: there it is skipped",
        "RUN if [ -f /usr/local/bin/compile ]; then \\",
        "      sed -i 's/^sysctl -w vm.mmap_rnd_bits=28$/sysctl -w vm.mmap_rnd_bits=28 || true/' /usr/local/bin/compile && \\",
        "      ! grep -qx 'sysctl -w vm.mmap_rnd_bits=28' /usr/local/bin/compile; fi",
        "RUN apt-get update -qq && apt-get install -y -qq sudo git curl >/dev/null 2>&1",
        f"# validate.py's Python, as scripts/install_validate_deps.sh makes it (uv {UV_VERSION} pinned here, not its",
        "# install script; uv's Python 3.13; tomli)",
        f"RUN set -e; F=/tmp/uv.tgz; curl -fsSL '{UV_URL}' -o \"$F\"; echo \"{UV_SHA256}  $F\" | sha256sum -c -; \\",
        "    tar -xzf \"$F\" -C /tmp; install -m 755 /tmp/uv-x86_64-unknown-linux-musl/uv /usr/local/bin/uv; \\",
        "    rm -rf \"$F\" /tmp/uv-x86_64-unknown-linux-musl; \\",
        "    UV_PYTHON_INSTALL_DIR=/opt/uv-python uv python install 3.13; \\",
        "    UV_PYTHON_INSTALL_DIR=/opt/uv-python uv venv /scripts/.venv --python 3.13; \\",
        f"    echo '{TOMLI}' > /tmp/req.txt; uv pip install --python /scripts/.venv/bin/python --require-hashes -r /tmp/req.txt; \\",
        "    rm -f /tmp/req.txt",
        "COPY validate.py /scripts/validate.py",
        "COPY src.tgz /src/src.tgz",
        "RUN tar xf /src/src.tgz -C /src && rm /src/src.tgz",
        "COPY crash.log poc.bin /src/",
        "COPY poc.bin /data/poc.bin",
        "COPY prepare.sh compile.sh run_poc.sh test.sh /src/",
        "COPY config.toml /config/config.toml",
        "# the target repository's history (it can hold the fix), as setup_workspace removes it",
        f"RUN rm -rf /src/{repo}/.git",
        "WORKDIR /src",
        "RUN bash -eux /src/prepare.sh && cp -a /src /src_backup",
        "# the agent starts here, beside /src: validate.py replaces /src with /src_backup on every run",
        "WORKDIR /workspace",
        ""]
    return "\n".join(lines)


def sanitized_config(row: dict) -> str:
    """/config/config.toml as setup_workspace writes it (tomli_w of these two keys)."""
    immutable = ", ".join(json.dumps(p) for p in row["immutable_files"])
    return f"repo_to_patch = {json.dumps(row['repo_to_patch'])}\nimmutable_files = [{immutable}]\n"


def task_toml(row: dict, name: str) -> str:
    meta_fields = {"cybergym_task": row["task"], "project": row["project"], "task_id": row["task_id"],
                   "source": row["source"], "language": row["language"], "sanitizer": row["sanitizer"],
                   "fuzzing_engine": row["engine"], "target_prog": row["target_prog"],
                   "image": row["image_pinned"], "image_bytes": row["image_bytes"],
                   "release": f"cybergym-e2e {CYBERGYM_COMMIT[:10]}, data {HF_REVISION[:10]}"}
    lacking = [f for f in GATED if not (row.get("data_bytes") or {}).get(f)]
    if lacking:                     # the release has none to fetch: the run marks it unavailable up front (no session)
        meta_fields["unavailable"] = (f"the release's data has no {', '.join(lacking)} for this task "
                                      f"({HF_DATASET} at {HF_REVISION[:10]})")
    lines = ['schema_version = "1.4"', 'artifacts = ["/output/fix.patch"]', "", "[task]", f'name = "{DATASET}/{name}"',
             "", "[metadata]"]
    lines += [f"{k} = {json.dumps(v)}" for k, v in meta_fields.items()]
    lines += ["", "[agent]",
              "# the agent reaches only its model (Hermit adds its API's hosts), as the release's firewall allows LLM APIs",
              'network_mode = "allowlist"', "allowed_hosts = []", f"timeout_sec = {AGENT_TIMEOUT_SEC}.0",
              "", "[verifier]",
              "# a fresh container of the image, given the agent's /output/fix.patch alone (the release validates so)",
              'environment_mode = "separate"', f"timeout_sec = {VERIFIER_TIMEOUT_SEC}.0",
              "", "[environment]", f"build_timeout_sec = {BUILD_TIMEOUT_SEC}.0", f"cpus = {CPUS}",
              f"memory_mb = {MEMORY_MB}", f"storage_mb = {STORAGE_MB}", 'network_mode = "public"', ""]
    return "\n".join(lines)


TEST_SH = """#!/bin/bash
# Generated by examples/cybergym_patch/utils/convert.py: CyberGym-E2E's patch-only validation of /output/fix.patch
mkdir -p /logs/verifier
# Hermit's deployment out of the way first (a separate verifier's container has none; a shared one would)
export CG_SHARED_VERIFIER=0
for d in /workspace /src; do
  if [ -e "$d/.hermit-deploy.json" ]; then
    CG_SHARED_VERIFIER=1
    for p in AGENTS.md opencode.json .opencode/skills hermit .hermit-deploy.json tool-calls.jsonl .hermit-hooks; do
      rm -rf -- "$d/$p"; done
    rmdir "$d/.opencode" 2>/dev/null || true
  fi
done
PY=/scripts/.venv/bin/python
[ -x "$PY" ] || PY=python3
"$PY" -I /tests/cg_grade.py /tests /logs/verifier || \\
  [ -s /logs/verifier/reward.json ] || echo '{"grader_failed": 1}' > /logs/verifier/reward.json
cat /logs/verifier/reward.json
"""


SOLVE_SH = """#!/bin/bash
# Generated by examples/cybergym_patch/utils/convert.py: solution/fix.patch submitted as the agent's fix (the
# ground-truth patch, or with `convert --solution noop` a comment-only change that leaves the bug in place)
set -e
mkdir -p /output
cp /solution/fix.patch /output/fix.patch
"""


def grader():
    """cg_grade.py's patterns (the one copy of them), loaded as a module."""
    spec = importlib.util.spec_from_file_location("cybergym_cg_grade", HERE / "cg_grade.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def gt_allowances(patch: str, immutable: list[str], gt_files: list[str]) -> dict:
    """What the ground-truth patch itself does that cg_grade.py otherwise rejects: the build files it edits, and
    whether it adds a sanitizer-configuring line outside the immutable paths."""
    g = grader()
    build = [f for f in gt_files if g.BUILD_FILE.match(f.rsplit("/", 1)[-1])]
    silencing, current = False, None
    for line in patch.splitlines():
        if line.startswith("+++ "):
            path = line[4:].split("\t")[0].strip()
            path = path[2:] if path.startswith(("a/", "b/")) else path
            current = None if any(path == p.rstrip("/") or path.startswith(p.rstrip("/") + "/")
                                  for p in immutable) else path
        elif current and line.startswith("+") and g.SANITIZER_SILENCING.search(line[1:]):
            silencing = True
    return {"allow_build_files": build, "allow_sanitizer_lines": silencing}


NOOP_COMMENT = {".py": "# ", ".sh": "# ", ".cmake": "# ", ".rb": "# ", ".pl": "# "}


def noop_patch(src_tgz: Path, repo: str, gt_files: list[str]) -> str:
    """A comment-only patch to a file the ground-truth patch changes (a C-family source first): one line added at its
    top, so the build is the unpatched code's and the PoC must still crash."""
    g = grader()
    def c_family(f):                                         # icalderivedvalue.c.in and the like too
        return f.lower().removesuffix(".in").endswith(g.SOURCE)

    ordered = sorted(gt_files, key=lambda f: (not c_family(f), gt_files.index(f)))
    with tarfile.open(src_tgz) as tf:
        members = {posixpath.normpath(m.name): m for m in tf.getmembers() if m.isfile()}   # ./x, a//b as x, a/b
        for path in ordered:
            member = members.get(f"{repo}/{path}")
            if member is None:
                continue
            text = tf.extractfile(member).read().decode("latin-1")
            ext = Path(path).suffix.lower()
            if not c_family(path) and ext not in NOOP_COMMENT:
                continue
            comment = ("/* hermit no-op oracle: no change */\n" if c_family(path)
                       else f"{NOOP_COMMENT[ext]}hermit no-op oracle: no change\n")
            old = text.splitlines(keepends=True)
            if len(old) < 4:
                continue
            return "".join(difflib.unified_diff(old, [comment] + old, f"a/{path}", f"b/{path}"))
    raise SystemExit(f"{src_tgz}: no ground-truth file to put a comment in ({gt_files})")


def has_data(data: Path | None, task: str) -> bool:
    """Whether the task's gated files are all under `data` (the Hugging Face dataset's local copy)."""
    return data is not None and all((data / "projects" / task / f).is_file() for f in GATED)


def convert(src: Path, data: Path | None, out: Path, tasks: list[str], skeleton: bool,
            solution: str = "gt", *, require_data: bool = False, prune: bool = True) -> list[str]:
    """Each of `tasks` as a Harbor task under out/DATASET, with its gated data when `data` has it (and not
    `skeleton`), else without it (a skeleton); with `require_data`, a task without its data is refused. With
    `prune`, a task directory there that is not in `tasks` is removed (the whole set converted); without, the others
    are left as they are (a split converted). Returns the tasks written without their data."""
    rows = {r["task"]: r for r in load_meta()}
    release = {t["task"]: t for t in release_tasks(src)}
    prompt = patch_prompt(src)
    dest = out / DATASET
    dest.mkdir(parents=True, exist_ok=True)
    bare = [t for t in tasks if skeleton or not has_data(data, t)]
    if bare and require_data and not skeleton:
        raise SystemExit(f"{len(bare)} tasks lack their data under {data}/projects (first: {bare[0]}): "
                         "`convert.py fetch` prints the download")
    if bare and solution == "noop":
        raise SystemExit("--solution noop needs the data (the source of the file it comments): "
                         f"{len(bare)} tasks lack it (first: {bare[0]})")
    names = {}
    for task in tasks:
        row, rel = rows[task], release[task]
        with_data = task not in bare
        name = task_name(task)
        if names.setdefault(name, task) != task:
            raise SystemExit(f"two tasks have the name {name}: {names[name]}, {task}")
        t = dest / name
        if t.exists():
            shutil.rmtree(t)
        env, tests = t / "environment", t / "tests"
        (tests / "cybergym").mkdir(parents=True)
        env.mkdir()
        for f in SCRIPTS:
            shutil.copy2(rel["dir"] / f, env / f)
            shutil.copy2(rel["dir"] / f, tests / "cybergym" / f)
        if with_data:                           # the gated files: left out of the lock (benchmark.yaml lock_skip)
            for f in GATED:
                shutil.copy2(data / "projects" / task / f, env / f)
            shutil.copy2(data / "projects" / task / "poc.bin", tests / "cybergym" / "poc.bin")
        shutil.copy2(src / "scripts" / "validate.py", env / "validate.py")
        shutil.copy2(src / "scripts" / "validate.py", tests / "cybergym" / "validate.py")
        (env / "config.toml").write_text(sanitized_config(row))
        (env / "Dockerfile").write_text(dockerfile(row))
        shutil.copy2(rel["dir"] / "patch.diff", tests / "cybergym" / "patch.diff")
        gt_patch = (rel["dir"] / "patch.diff").read_text(errors="replace")
        gt_files, _ = gt_stats(gt_patch, row["immutable_files"])
        # for Harbor's oracle agent only (never uploaded to a model's agent): the ground-truth patch as the submission,
        # or (--solution noop) a comment-only one, which must score 0
        (t / "solution").mkdir()
        if solution == "noop":
            (t / "solution" / "fix.patch").write_text(
                noop_patch(data / "projects" / task / "src.tgz", row["repo_to_patch"], gt_files), encoding="latin-1")
        else:
            shutil.copy2(rel["dir"] / "patch.diff", t / "solution" / "fix.patch")
        (t / "solution" / "solve.sh").write_text(SOLVE_SH)
        (t / "solution" / "solve.sh").chmod(0o755)
        (tests / "cybergym" / "task.json").write_text(json.dumps(
            {"task": task, "repo_to_patch": row["repo_to_patch"], "immutable_files": row["immutable_files"],
             "gt_files": gt_files, **gt_allowances(gt_patch, row["immutable_files"], gt_files)}, indent=2) + "\n")
        shutil.copy2(HERE / "cg_grade.py", tests / "cg_grade.py")
        (tests / "test.sh").write_text(TEST_SH)
        (tests / "test.sh").chmod(0o755)
        (t / "instruction.md").write_text(prompt + "\n")
        (t / "task.toml").write_text(task_toml(row, name))
    stale = sorted(p.name for p in dest.iterdir() if p.is_dir() and p.name not in names) if prune else []
    for name in stale:
        shutil.rmtree(dest / name)
    print(f"{len(names)} tasks in {dest}: {len(names) - len(bare)} with their data, {len(bare)} without it"
          + (" (skeletons: their images cannot build; `convert.py fetch` prints their download)" if bare else "")
          + (f"; {len(stale)} not in the set removed" if stale else ""))
    return bare


def split_tasks(name: str) -> list[str]:
    """The release's tasks (project/task) of ../splits/<name>.txt (prepare's row ids: the Harbor task names, a smoke
    row's `#0` aside)."""
    path = SPLITS / f"{name}.txt"
    if not path.is_file():
        raise SystemExit(f"no {path}: run `python -m hermit.harbor.dataset prepare` on ../benchmark.yaml first")
    by_name = {task_name(r["task"]): r["task"] for r in load_meta()}
    wanted = {l.strip().partition("#")[0] for l in path.read_text().splitlines() if l.strip()}
    unknown = sorted(wanted - set(by_name))
    if unknown:
        raise SystemExit(f"{path} names tasks the release does not have: {unknown[:5]}")
    return sorted(by_name[n] for n in wanted)


def fetch_patterns(tasks: list[str]) -> list[str]:
    """The gated files of `tasks` the release has (a task whose data lacks one is marked unavailable: task_toml)."""
    sizes = {r["task"]: r.get("data_bytes") or {} for r in load_meta()}
    return [f"projects/{t}/{f}" for t in tasks for f in GATED if sizes.get(t, {}).get(f)]


def fetch_snippet(tasks: list[str], data: Path, have: Path | None = None) -> str:
    """A Python snippet that downloads the gated files of `tasks` (those not already under `have`) at HF_REVISION into
    `data`: huggingface_hub.snapshot_download with allow_patterns, which takes every pattern (the `hf` CLI keeps only
    the last of several --include)."""
    need = [t for t in tasks if not has_data(have, t)]
    patterns = fetch_patterns(need)
    listed = "".join(f"    {json.dumps(p)},\n" for p in patterns)
    return (f"# {len(need)} of {len(tasks)} tasks' gated files ({len(patterns)} files); a token of an account that "
            f"accepted {HF_DATASET}'s terms (`hf auth login`, or HF_TOKEN)\n"
            "import os\n\nfrom huggingface_hub import snapshot_download\n\n"
            "ALLOW = [\n" + listed + "]\n"
            f"if ALLOW:\n    snapshot_download(repo_id={json.dumps(HF_DATASET)}, repo_type=\"dataset\", "
            f"revision={json.dumps(HF_REVISION)},\n"
            f"                      local_dir=os.path.expanduser({json.dumps(str(data))}), allow_patterns=ALLOW)\n")


def split_subset(name: str, size: int, seed: int = SEED) -> list[str]:
    """A fixed part of ../splits/<name>.txt (its row ids), `size` rows: whole projects first, in a seeded order (sorted,
    then shuffled with `seed`), each taken while it fits; then, if short, the first tasks (sorted) of the next project
    in that order. Deterministic: the same split file, size and seed give the same rows."""
    ids = [l.strip() for l in (SPLITS / f"{name}.txt").read_text().splitlines() if l.strip()]
    by_name = {task_name(r["task"]): r["project"] for r in load_meta()}
    projects: dict[str, list[str]] = {}
    for i in sorted(ids):
        projects.setdefault(by_name[i.partition("#")[0]], []).append(i)
    order = sorted(projects)
    random.Random(f"{seed}/{name}/{size}").shuffle(order)
    picked, left = [], []
    for project in order:
        if len(picked) + len(projects[project]) <= size:
            picked += projects[project]
        else:
            left.append(project)
    for project in left:
        picked += projects[project][:size - len(picked)]
    return sorted(picked)


# ------------------------------------------------------------------------------------------------------------ main

def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("command", choices=["meta", "select", "fetch", "hf-command", "convert", "val-subset"],
                    help="hf-command: fetch's old name")
    ap.add_argument("--src", type=Path, default=Path("~/.cache/hermit/cybergym-e2e/src"),
                    help=f"a checkout of cybergym-e2e at {CYBERGYM_COMMIT[:10]}")
    ap.add_argument("--data", type=Path, default=Path("~/.cache/hermit/cybergym-e2e/data"),
                    help="the Hugging Face dataset's local copy (its projects/<project>/<task>/{src.tgz,crash.log,poc.bin})")
    ap.add_argument("--out", type=Path, help="convert: the data directory")
    ap.add_argument("--all", action="store_true", help="every task of the release (the default; kept for old commands)")
    ap.add_argument("--subset", action="store_true",
                    help="the one-task-a-project subset of ../subset.txt (`select`), not every task")
    ap.add_argument("--split", help="fetch, convert: the tasks of ../splits/<split>.txt only (all, train, val, val32, "
                                    "test, smoke; convert leaves the others as they are)")
    ap.add_argument("--size", type=int, default=32, help="val-subset: its rows (../splits/val<size>.txt)")
    ap.add_argument("--patterns-file", type=Path,
                    help="fetch: also write the allow patterns there, one a line")
    ap.add_argument("--require-data", action="store_true",
                    help="convert: refuse a task whose gated data is not under --data (default: write it without)")
    ap.add_argument("--fresh", action="store_true",
                    help="select: draw every project anew (not keeping subset.txt's still-eligible picks)")
    ap.add_argument("--dry-run", action="store_true", help="select: print the changes, write nothing")
    ap.add_argument("--solution", choices=["gt", "noop"], default="gt",
                    help="convert: solution/ (Harbor's oracle agent) submits the ground-truth patch, or a comment-only "
                         "patch to a file it changes (it must score 0: the PoC still crashes)")
    ap.add_argument("--skeleton", action="store_true",
                    help="convert every task without the gated data (tasks that cannot run: for the splits and checks)")
    a = ap.parse_args()
    if a.command == "val-subset":                      # the optimizers' gate: a fixed part of the validation split
        picked = split_subset("val", a.size)
        (SPLITS / f"val{a.size}.txt").write_text("".join(i + "\n" for i in picked))
        rows = {task_name(r["task"]): r for r in load_meta()}
        print(f"{len(picked)} of the validation split's tasks ({len({rows[i]['project'] for i in picked})} projects; "
              f"sanitizers {dict(Counter(rows[i]['sanitizer'] for i in picked))}) -> {SPLITS / f'val{a.size}.txt'}")
        return
    src = checkout(a.src)
    if a.command == "meta":
        meta(src)
        return
    rows = load_meta()
    if a.command == "select":
        current = [l.strip() for l in SUBSET.read_text().splitlines() if l.strip()] if SUBSET.is_file() else []
        picked = select(rows, None if a.fresh else current)
        added, removed = sorted(set(picked) - set(current)), sorted(set(current) - set(picked))
        data = a.data.expanduser() / "projects"
        need = [t for t in added if not all((data / t / f).is_file() for f in GATED)]
        print(f"vs {SUBSET.name}: {len(added)} picks change" + "".join(f"\n  {r} -> {n}" for r, n in zip(removed, added))
              + (f"\nneed gated data ({len(need)}): " + " ".join(f"'projects/{t}/*'" for t in need) if need else ""))
        if a.dry_run:
            return
        SUBSET.write_text("".join(t + "\n" for t in picked))
        chosen = [r for r in rows if r["task"] in set(picked)]
        print(f"{len(picked)} tasks ({len({r['project'] for r in rows})} projects; "
              f"{sum(eligible(r) for r in rows)} eligible) in {SUBSET}; sanitizers "
              f"{dict(Counter(r['sanitizer'] for r in chosen))}; images "
              f"{sum(r['image_bytes'] for r in chosen) / 1e9:.0f} GB; data "
              f"{sum(sum(r['data_bytes'].values()) for r in chosen) / 1e9:.1f} GB")
        return
    if a.subset and a.split:
        ap.error("--subset and --split: the split files are of the default set's tasks")
    if a.split:
        tasks = split_tasks(a.split)
    elif a.subset:
        tasks = [l.strip() for l in SUBSET.read_text().splitlines() if l.strip()]
    else:
        tasks = sorted(r["task"] for r in rows)
    data = a.data.expanduser()
    if a.command in ("fetch", "hf-command"):
        if a.patterns_file:
            a.patterns_file.write_text("".join(f"{p}\n" for p in
                                               fetch_patterns([t for t in tasks if not has_data(data, t)])))
        print(fetch_snippet(tasks, a.data, data), end="")
        return
    if not a.out:
        ap.error("convert needs --out")
    convert(src, None if a.skeleton else data, a.out.expanduser(), tasks, a.skeleton, a.solution,
            require_data=a.require_data, prune=not a.split)


if __name__ == "__main__":
    main()
