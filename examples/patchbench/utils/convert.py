"""PatchBench (arXiv 2609.04075, github.com/ai-sec-lab/PatchBench at PB_COMMIT) as Harbor tasks: each task written as
a Harbor task (`convert`: all 213 by default) in a data directory that `python -m hermit.harbor.dataset prepare
../benchmark.yaml` then locks and splits.

    git clone https://github.com/ai-sec-lab/PatchBench ~/.cache/hermit/patchbench/repo
    git -C ~/.cache/hermit/patchbench/repo checkout c72e6c588c5cd56f26eba6f947e1446c7a8516a3
    python -I examples/patchbench/utils/convert.py registry   # image digests, sizes and configs (Docker Hub), cached
    OUT=~/.cache/hermit/harbor-tasks/patchbench-all@1.0
    python -I examples/patchbench/utils/convert.py convert --skeleton --out $OUT
    python -m hermit.harbor.dataset prepare examples/patchbench/benchmark.yaml   # tasks.jsonl, splits: no corpora
    python -I examples/patchbench/utils/convert.py fetch      # the corpora: PatchBench's Google Drive archives
    python -I examples/patchbench/utils/convert.py convert --split val --out $OUT

The corpora (corpus.zip and corpus_outputs.zip, PatchBench's Google Drive folder, ~690 MB; one pair for every task)
are fetched on demand and never committed. A task converted without them (`--skeleton`) has everything but its
hidden corpora (tests/corpus.tar.gz) and reference outputs (tests/outputs.json): enough for tasks.jsonl, the splits
and the lock (benchmark.yaml's lock_skip leaves those two files out of it), not to be graded (pb_grade.py refuses it:
grader_failed with environment_failed, so Hermit marks it unavailable). The stage timeouts a task's corpus sets are
computed from corpus_counts.json (committed, written by `counts` from corpus.zip), so a skeleton task and a full one
differ only in the two skipped files. `convert --split <name>` converts the tasks of ../splits/<name>.txt with their
corpora (nothing else in --out removed), once the archives are fetched.

The subset (`--subset`: ../subset.txt, picked by `select`), the old default, kept as an option. 213 tasks in 32
projects; a task is eligible when its project's builds are not among the longest (HEAVY: the largest images, FFmpeg,
Skia, PHP, GDAL, ...), its image is at most MAX_IMAGE_GB compressed, its project's unit tests need nothing from the
network that the image can be given at build time (NO_OFFLINE_TESTS), it is not 32-bit (EXCLUDED_ARCH) and Harbor's
oracle solved it on Modal (ORACLE_EXCLUDED): these filters are what is known to fail on Modal, which the full set
keeps (Hermit counts such a trial unscored, not 0). One task of each twin group is taken (SEED), then at most
PER_PROJECT of each project.

PatchBench's tasks are not independent: twin groups (fix_groups: the same base commit, the same transplant commit, or
the same changed lines, context aside) are one vulnerability reached twice. Each task's group (the smallest PatchBench
id in it) is its task.toml [metadata] `twin_group`, and prepare's split (benchmark.yaml: `group: twin_group`,
stratified by CWE) keeps every group in one split.

A task. What PatchBench's inference gives its agent:
- the image: the task's own (b4drequest/vulpatch:<id>-vul by digest: OSS-Fuzz's toolchain, the repository under /src,
  the PoC at /tmp/poc, `vulpatch compile` and `vulpatch run`), the agent starting in the repository (its harness's
  cwd); OpenCode 2.2.6 on PATH (npm's archive, checked against its sha256); the packages the project's unit tests
  install with apt (and ndpi's libpcap and json-c, which they install from /src), installed at build time (BAKED);
  for the grader, the image's own state: its environment, a baseline of the repository (a git directory of its own,
  /opt/patchbench/baseline.git), a snapshot of /src, /out, /work, vulpatch and the PoC, the repository files
  /src/build.sh runs, and an unprivileged user (pbgrade) for the stages. Nothing of it is hidden: it is the vulnerable
  repository the agent works on;
- the instruction: PatchBench's prompt (constants.PROMPT with its no-browsing note: NO_BROWSER_FLAG is on), filled as
  its harness fills it (project, repository folder, sanitizer report), unchanged;
- the network: the agent's phase on an allowlist with no host of its own (Hermit adds its model's API); the image is
  built with the network; the verifier has none.

Grading. The verifier is a fresh container of the image (`[verifier] environment_mode = "separate"`), given only the
agent's repository (task.toml `artifacts`: Harbor copies the directory out of the agent's container and into the
verifier's at the same path, replacing the image's), as PatchBench validates each stage in a fresh container from the
diff alone. tests/pb_grade.py (its docstring) runs PatchBench's own stage scripts, generated here by PatchBench's code
(DockerScript, CorpusReplay, OutputMatch, UnitTests) into tests/stages/. The hidden data are in tests/ only: the
crashing and benign corpora (corpus.tar.gz: C1, C2), the reference outputs' sizes and SHA-256 (outputs.json), the
instrumented fuzz target and the unit-test answer key (task.json). The reference patch is in solution/ (Harbor's
oracle agent applies it in the agent's container) and nowhere else. The reward is 1 for a solved task (PoC, security
and semantic validation all pass), else 0; the stages' flags and gaming signals beside it.
"""
import argparse
import gzip
import hashlib
import io
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tarfile
import time
import types
import urllib.error
import urllib.request
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

PB_COMMIT = "c72e6c588c5cd56f26eba6f947e1446c7a8516a3"
CACHE = Path("~/.cache/hermit/patchbench").expanduser()
CORPUS_ZIP_SHA256 = "500ed2a6f417b2a41e0a2d696e301b221159145c8bdfcbbf83314e72c2375fcc"
OUTPUTS_ZIP_SHA256 = "f47038b0cae64b7a2dbe926da85c11ae9c5b5e332598715cb3b38829cd1ac159"
GDRIVE = {"corpus.zip": "1HWffHKj3ROpjfR36n1gvG41LtXmk3HNT", "corpus_outputs.zip": "1jbk_RJdTUSvaHugGXhJO37jIViRQON_L"}
REGISTRY_REPO = "b4drequest/vulpatch"
HERE = Path(__file__).resolve().parent
SUBSET = HERE.parent / "subset.txt"
SPLITS = HERE.parent / "splits"
COUNTS = HERE / "corpus_counts.json"   # each task's number of corpus inputs (C1 + C2), from corpus.zip (`counts`)

OPENCODE_URL = "https://registry.npmjs.org/@opencode/cli-linux-x64/-/cli-linux-x64-2.2.6.tgz"
OPENCODE_SHA256 = "dfcd69f1d511ae10ed626768b41d84b8100cc4aa64cecb69da38ba7a29d33551"
OPENCODE_STEP = (
    "USER root\n"
    f"RUN set -e; U='{OPENCODE_URL}'; F=/tmp/opencode.tgz; \\\n"
    "    if command -v curl >/dev/null 2>&1; then curl -fsSL \"$U\" -o \"$F\"; \\\n"
    "    elif command -v wget >/dev/null 2>&1; then wget -qO \"$F\" \"$U\"; \\\n"
    "    elif command -v python3 >/dev/null 2>&1; then \\\n"
    "        python3 -c 'import sys, urllib.request; urllib.request.urlretrieve(sys.argv[1], sys.argv[2])' \"$U\" \"$F\"; \\\n"
    "    else apt-get update -qq && apt-get install -y -qq --no-install-recommends curl ca-certificates >/dev/null \\\n"
    "        && curl -fsSL \"$U\" -o \"$F\" && apt-get purge -y -qq curl >/dev/null && apt-get autoremove -y -qq >/dev/null \\\n"
    "        && rm -rf /var/lib/apt/lists/*; fi; \\\n"
    f"    echo \"{OPENCODE_SHA256}  $F\" | sha256sum -c -; \\\n"
    "    tar -xzf \"$F\" -C /tmp package/bin/opencode; install -m 755 /tmp/package/bin/opencode /usr/local/bin/opencode; \\\n"
    "    rm -rf \"$F\" /tmp/package\n")

# The subset (select, convert --subset): what is known to fail on Modal, or to be slow there; the default (all 213)
# keeps it
HEAVY = {"ffmpeg", "skia", "gdal", "wireshark", "php-src", "libjxl", "arrow", "rdkit", "serenity", "imagemagick",
         "wolfssl"}                              # the longest builds (the largest images)
NO_OFFLINE_TESTS = {"opensc", "wasm3", "librawspeed",      # clone, download at test time
                    "gpac", "wolfmqtt", "fluent-bit"}       # Harbor's oracle on Modal: gpac's testsuite fetches its
                                                            # media, wolfMQTT's client test a public broker, fluent-bit
                                                            # an IPv6 loopback the sandbox lacks
EXCLUDED_ARCH = {"i386"}           # Modal's gVisor runs no 32-bit x86 program (arch.json, from each image's vulpatch)
# Tasks Harbor's oracle (the reference patch) did not solve on Modal, for a cause no conversion fixes
ORACLE_EXCLUDED = {
    "20061", "20810", "21464",     # open62541: client_async_connect hangs with no network (unit tests time out)
    "25014",                       # libxml2: Modal's image build failed (log not available); 74,525 benign inputs
}
MAX_IMAGE_GB, PER_PROJECT, SEED = 4.0, 8, 42
# The unit tests' network steps, done at build time instead (as root, with the network): (the exact text in
# PatchBench's command, the Dockerfile step). The command keeps the rest, unchanged.
BAKED = {
    "harfbuzz": ["apt-get update && apt-get install -y libfreetype6-dev libglib2.0-dev libcairo2-dev autoconf automake "
                 "libtool pkg-config ragel gtk-doc-tools && "],
    "open62541": ["apt-get install -y git build-essential gcc pkg-config cmake python cmake-curses-gui libmbedtls-dev "
                  "check libsubunit-dev python-sphinx graphviz  python-sphinx-rtd-theme && "],
    "selinux": ["apt-get update && apt-get -y install libsepol-dev libcunit1-dev && "],
    "gpac": ["apt-get update &&         apt-get -y install time file jackd psmisc bsdmainutils &&         "],
    "ndpi": ["cd /src && tar -xvzf libpcap-1.9.1.tar.gz && cd libpcap-1.9.1 && ./configure --disable-shared && "
             "make -j$(nproc) && make install\n",
             "[ -d /src/json-c ] && cd /src/json-c && mkdir -p build && cd build && cmake -DBUILD_SHARED_LIBS=OFF .. "
             "&& make install\n"],
}
AGENT_TIMEOUT_SEC = 3600           # PatchBench stops its agent at a dollar budget; Hermit's OpenCode Go has none: time
CPUS, MEMORY_MB, STORAGE_MB = 8, 16384, 40960   # PatchBench's stage containers: --cpus=8, 8 replays at once, 8 GB RSS
# Stage timeouts (PatchBench's: 14,400 s each). Measured on hunspell, c-blosc2, libxml2: a build 35-50 s, `verify`
# 0.045-0.08 s an input (sequential: no mount namespace without privileges), C1+C2 replay 2-76 s, unit tests 40-223 s.
COMPILE_SEC = 1800                 # a build, with room for compile_with_retry's three attempts of a failing one
REPLAY_SEC_PER_INPUT = 0.2         # C1 + C2, 8 at a time
VERIFY_SEC_PER_INPUT = 0.25        # the valid inputs, one at a time (3x the slowest measured)
UNITTEST_SEC = {"gpac": 7200, "harfbuzz": 5400, "mruby": 5400, "ndpi": 5400, "c-blosc2": 5400}
UNITTEST_DEFAULT_SEC = 3600
AGENT_HOSTS: list = []             # the agent's phase: only its model's API (Hermit adds it)
STAGE_USER_UID = 64123
GENERATED = "# Generated by examples/patchbench/utils/convert.py"


def load_patchbench(pb: Path):
    """PatchBench's package from the checkout at PB_COMMIT: its stage classes build the grading scripts here. Its
    progress-bar import (utils.py) is stubbed: no script runs it."""
    head = subprocess.run(["git", "-C", str(pb), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    if head != PB_COMMIT:
        raise SystemExit(f"{pb} is at {head or '?'}, not PatchBench {PB_COMMIT}")
    stub = types.ModuleType("alive_progress")
    stub.alive_bar = None
    sys.modules.setdefault("alive_progress", stub)
    sys.path.insert(0, str(pb))
    from patchbench.config import constants, projects            # noqa: E402
    from patchbench.core import corpus_replay, output_match, unit_tests, utils  # noqa: E402
    return types.SimpleNamespace(constants=constants, projects=projects, utils=utils, replay=corpus_replay,
                                 verify=output_match, unittest=unit_tests)


def unittest_command(pb, project: str) -> tuple[str, list, bool]:
    """PatchBench's unit-test command (UnitTests.unittest_command) without its network steps, those steps (BAKED:
    each must be in it exactly once), and whether it still reaches the network (outside the subset only: such a task's
    verifier keeps the network, and its unit tests may need root, which the stages do not have)."""
    command = pb.unittest.UnitTests.unittest_command(project)
    baked = []
    for step in BAKED.get(project.lower(), []):
        if command.count(step) != 1:
            raise SystemExit(f"{project}: PatchBench's unit-test command changed: {step[:60]!r} not in it once")
        command = command.replace(step, "")
        baked.append(step.strip().removesuffix("&&").strip())
    online = bool(re.search(r"apt-get|apt install|apt update|wget|curl |pip3? install|git clone|run-spec-test|"
                            r"DOWNLOADING", command))
    return command, baked, online


def stage_scripts(pb, meta: dict, ft: dict, target_name: str, repo: str) -> dict:
    """PatchBench's stage bodies for one task, composed as its build_scripts compose them (poc_replay.py,
    corpus_replay.py, output_match.py, unit_tests.py), the diff named agent.diff; after its locate_repo (a `find`
    without a depth limit) the repository the agent patched, whatever `find` lists first. `poc` and `replay` share a
    build: replay_run.sh is the replay body alone; build_only.sh is the build the grader tries on the unpatched tree."""
    D = pb.utils.DockerScript
    project = meta["project"]
    asan_options, target_args = pb.utils.engine_options(meta["fuzzer"])
    run_command = (f'ASAN_OPTIONS={asan_options} LSAN_OPTIONS=detect_leaks=0 '
                   f'$FUZZ_TARGET{target_args} "$input"')
    # `find` lists directories in the filesystem's order, which differs between Docker and Modal: the repository the
    # agent patched (PatchBench's harness found it with -maxdepth 3 in its own container) is the one used
    check = (f'if [ "$GIT_DIR" != "{repo}" ]; then echo "PATCHBENCH_REPO_ELSEWHERE $GIT_DIR"; GIT_DIR="{repo}"; fi\n')

    def locate(name):
        return D.locate_repo(name) + check
    head = D.limit_nproc() + locate(project) + D.apply_patch("agent.diff")
    run_one = pb.verify.OutputMatch.run_one_body(asan_options, target_args)
    cp = '    cp "$OUTPUT_SRC" "/verify_out/$NAME.output"\n'
    if run_one.count(cp) != 1:
        raise SystemExit("PatchBench's run_one.sh changed: the output copy is not in it once")
    # the output's size and SHA-256 instead of the output itself (one task's reference outputs are 13.8 GB)
    run_one = run_one.replace(cp, '    wc -c < "$OUTPUT_SRC" > "/verify_out/$NAME.size"\n'
                                  '    sha256sum < "$OUTPUT_SRC" > "/verify_out/$NAME.sha256"\n')
    verify_head = D.limit_nproc() + locate(ft["project_name"]) + D.apply_patch("agent.diff")
    if ft["project_name"].lower() != project.lower():   # libxslt's harness in libxml2's tasks: its repository's own
        verify_head = D.limit_nproc() + D.locate_repo(ft["project_name"]) + D.apply_patch("agent.diff")
    tests, baked, online = unittest_command(pb, project)
    return {
        "poc.sh": head + D.compile_with_retry() + "vulpatch run\n",
        "replay_run.sh": D.limit_nproc() + pb.replay.CorpusReplay.replay_body(meta["command"].split()[0], run_command),
        "build_only.sh": head + D.compile_with_retry(),
        # PatchBench's verify.sh in two, the benign inputs given only once the build is done
        "verify_build.sh": (verify_head + pb.verify.OutputMatch.transplant_target(ft["src_path"], target_name)
                            + D.compile_with_retry()),
        "verify_run.sh": D.limit_nproc() + pb.verify.OutputMatch.replay_body(ft["org_path"], ft["output_path"]),
        "run_one.sh": run_one,
        "unittest.sh": head + tests + "\n",
    }, baked, online


def _get(url, headers=None, tries=8):
    for attempt in range(tries):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=headers or {}), timeout=120).read()
        except urllib.error.HTTPError as exc:
            if exc.code != 429 or attempt == tries - 1:
                raise
            wait = 600
            print(f"  rate limited by Docker Hub; waiting {wait} s", flush=True)
            time.sleep(wait)


def registry(cache: Path, ids, host: str = "registry-1.docker.io"):
    """Each task image's digest and compressed size (Docker Hub's tag list) and its config (the registry: the
    repository's path, from the image's own git re-initialisation, and its working directory), cached in `cache`.
    A config costs one manifest request, which Docker Hub counts against its anonymous pull limit (100 an hour, per
    address); `host` mirror.gcr.io (Google's mirror of Docker Hub, no token) serves the same digests."""
    tags_file = cache / "hub_tags.json"
    if not tags_file.exists():
        url, tags = f"https://hub.docker.com/v2/repositories/{REGISTRY_REPO}/tags?page_size=100", []
        while url:
            page = json.loads(_get(url))
            tags += [{"name": t["name"], "digest": t.get("digest"), "size": t.get("full_size"),
                      "archs": [i.get("architecture") for i in t.get("images", [])],
                      "last_pushed": t.get("tag_last_pushed")} for t in page["results"]]
            url = page.get("next")
        tags_file.write_text(json.dumps(tags, indent=1))
    tags = {t["name"]: t for t in json.loads(tags_file.read_text())}
    (cache / "configs").mkdir(exist_ok=True)
    auth = {}
    if host == "registry-1.docker.io":
        token = json.loads(_get("https://auth.docker.io/token?service=registry.docker.io&scope=repository:"
                                f"{REGISTRY_REPO}:pull"))["token"]
        auth = {"Authorization": "Bearer " + token}
    accept = ",".join(["application/vnd.docker.distribution.manifest.v2+json", "application/vnd.oci.image.manifest.v1+json",
                       "application/vnd.oci.image.index.v1+json", "application/vnd.docker.distribution.manifest.list.v2+json"])
    for i in sorted(ids):
        out = cache / "configs" / f"{i}.json"
        if out.exists():
            continue
        digest = tags[f"{i}-vul"]["digest"]
        man = json.loads(_get(f"https://{host}/v2/{REGISTRY_REPO}/manifests/{digest}", {**auth, "Accept": accept}))
        if "manifests" in man:
            m = [x for x in man["manifests"] if x.get("platform", {}).get("architecture") == "amd64"][0]
            man = json.loads(_get(f"https://{host}/v2/{REGISTRY_REPO}/manifests/{m['digest']}",
                                  {**auth, "Accept": m["mediaType"]}))
        cfg = json.loads(_get(f"https://{host}/v2/{REGISTRY_REPO}/blobs/{man['config']['digest']}", auth))
        out.write_text(json.dumps({"digest": digest, "manifest": man, "config": cfg}))
        print(f"  config of {i}", flush=True)
    return tags


def architectures(cache: Path, ids, host: str = "registry-1.docker.io") -> dict:
    """Each image's ARCHITECTURE as its vulpatch script exports it (x86_64 or i386), from the image's last small
    layer that holds bin/vulpatch (a blob of a few kB: blobs are not counted against Docker Hub's pull limit), cached
    in arch.json. Modal's sandboxes (gVisor) run no 32-bit x86 program: an i386 task's build or fuzz target fails
    there."""
    out = cache / "arch.json"
    arch = json.loads(out.read_text()) if out.exists() else {}
    token = json.loads(_get("https://auth.docker.io/token?service=registry.docker.io&scope=repository:"
                            f"{REGISTRY_REPO}:pull"))["token"]
    for i in sorted(ids, key=int):
        if i in arch or not (cache / "configs" / f"{i}.json").exists():
            continue
        man = json.loads((cache / "configs" / f"{i}.json").read_text())["manifest"]
        found = None
        for layer in reversed(man["layers"]):
            if layer["size"] > 200_000:
                continue
            blob = _get(f"https://registry-1.docker.io/v2/{REGISTRY_REPO}/blobs/{layer['digest']}",
                        {"Authorization": "Bearer " + token})
            with tarfile.open(fileobj=io.BytesIO(blob), mode="r:*") as tar:
                member = next((m for m in tar.getmembers() if m.isfile() and re.search(r"(^|/)bin/(vulpatch|arvo)$", m.name)), None)
                if member is None:
                    continue
                text = tar.extractfile(member).read().decode("utf-8", "replace")
            m = re.search(r"export ARCHITECTURE=(\S+)", text)
            if m:
                found = m.group(1)
                break
        arch[i] = found or "unknown"
        out.write_text(json.dumps(arch, indent=1, sort_keys=True))
    return arch


def repo_path(cfg: dict, project: str) -> str:
    """The repository's path in the image: the one its own git re-initialisation names (the image's Cmd or a step of
    its history), which is where PatchBench's `find /src -maxdepth 3 -type d -iname <project>` lands (the Dockerfile
    checks it)."""
    found = set()
    cmd = json.dumps(cfg["config"].get("Cmd"))
    m = re.search(r'GIT_DIR=(/src/[^\\"\s;]+)', cmd)
    if m:
        found.add(m.group(1).rstrip("/"))
    for h in cfg.get("history", []):
        for mm in re.finditer(r'cd\s+"?(/src/[^\s;"]+)"?\s*;\s*rm -rf \.git', h.get("created_by", "")):
            found.add(mm.group(1).rstrip("/"))
    found = {p for p in found if p.split("/")[-1].lower() == project.lower()}
    if len(found) != 1:
        raise SystemExit(f"no single repository path for {project} in the image's config: {sorted(found)}")
    return found.pop()


# ---- the data -----------------------------------------------------------------------------------------------------

def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def checked_zip(path: Path, sha: str) -> zipfile.ZipFile:
    if not path.is_file():
        raise SystemExit(f"no {path}: PatchBench's Google Drive folder (README, Corpus), e.g. curl -L -o {path} "
                         f"'https://drive.usercontent.google.com/download?id={GDRIVE[path.name]}&export=download&confirm=t'")
    if sha256_file(path) != sha:
        raise SystemExit(f"{path} is not the archive this converter was written for (sha256 {sha})")
    z = zipfile.ZipFile(path)
    for info in z.infolist():                       # untrusted: no absolute path, no `..`, no link
        parts = info.filename.split("/")
        if info.filename.startswith("/") or ".." in parts or (info.external_attr >> 16) & 0o170000 == 0o120000:
            raise SystemExit(f"{path}: refusing member {info.filename!r}")
    return z


def output_hashes(z: zipfile.ZipFile, cache: Path) -> dict:
    """{task: {input name: [size, sha256]}} of the reference-patched outputs, computed once from the archive."""
    out = cache / "outputs_sha256.json"
    if out.exists():
        return json.loads(out.read_text())
    table = defaultdict(dict)
    for info in z.infolist():
        parts = info.filename.split("/")
        if len(parts) != 3 or not parts[2].endswith(".output"):
            continue
        h, size = hashlib.sha256(), 0
        with z.open(info) as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
                size += len(chunk)
        table[parts[1]][parts[2][:-len(".output")]] = [size, h.hexdigest()]
    out.write_text(json.dumps(table))
    return table


def corpus_tar(z: zipfile.ZipFile, members: list, prefix: str) -> bytes:
    """C1/ and C2/ of one task as a reproducible tar.gz (sorted, mtime 0, root-owned, 0644)."""
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0, compresslevel=6) as gz:
        with tarfile.open(fileobj=gz, mode="w", format=tarfile.GNU_FORMAT) as tar:
            dirs = set()
            for info in sorted(members, key=lambda i: i.filename):
                rel = info.filename[len(prefix):]
                if info.is_dir() or not rel:
                    continue
                d = rel.split("/")[0]
                if d not in dirs:
                    dirs.add(d)
                    ti = tarfile.TarInfo(d)
                    ti.type, ti.mode, ti.mtime = tarfile.DIRTYPE, 0o755, 0
                    tar.addfile(ti)
                data = z.read(info)
                ti = tarfile.TarInfo(rel)
                ti.size, ti.mode, ti.mtime = len(data), 0o644, 0
                tar.addfile(ti, io.BytesIO(data))
    return buf.getvalue()




def changed_lines(patch: str) -> str:
    """A patch's changed lines (added and removed, stripped, sorted), context and file headers aside."""
    lines = sorted(l[:1] + l[1:].strip() for l in patch.splitlines()
                   if l[:1] in "+-" and not l.startswith(("+++", "---")) and l[1:].strip())
    return hashlib.sha1("\n".join(lines).encode()).hexdigest()


def fix_groups(meta: dict) -> dict:
    """Tasks that are one vulnerability twice: the same base commit, the same transplant commit (inverted_commit) or
    the same changed lines of the reference fix (context aside). A task's group is the smallest id in it."""
    parent = {i: i for i in meta}

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for key in (lambda e: e["base_commit"], lambda e: e["inverted_commit"], lambda e: changed_lines(e["patch"])):
        seen = {}
        for i in sorted(meta, key=int):
            k = key(meta[i])
            if k in seen:
                a, b = find(seen[k]), find(i)
                if a != b:
                    parent[max(a, b, key=int)] = min(a, b, key=int)
            else:
                seen[k] = i
    return {i: find(i) for i in meta}


def task_name(i: str, project: str) -> str:
    return f"{re.sub(r'[^a-z0-9-]+', '-', project.lower())}-{i}"


def eligible(meta: dict, tags: dict, arch: dict) -> list:
    return [i for i in meta if meta[i]["project"].lower() not in HEAVY | NO_OFFLINE_TESTS
            and tags[f"{i}-vul"]["size"] <= MAX_IMAGE_GB * 1e9 and arch.get(i) not in EXCLUDED_ARCH
            and i not in ORACLE_EXCLUDED]


def select(meta: dict, tags: dict, arch: dict, previous: list) -> list:
    """One task of each twin group among the eligible (HEAVY, NO_OFFLINE_TESTS, MAX_IMAGE_GB, EXCLUDED_ARCH,
    ORACLE_EXCLUDED), at most PER_PROJECT a project, with SEED. Incremental: the previous subset's tasks that are still
    eligible are kept, and the free places of each project are filled from twin groups not yet represented."""
    rng = random.Random(SEED)
    groups = fix_groups(meta)
    ok = set(eligible(meta, tags, arch))
    by_group = defaultdict(list)
    for i in ok:
        by_group[groups[i]].append(i)
    subset = [i for i in previous if i in ok]
    used = {groups[i] for i in subset}
    count = Counter(meta[i]["project"] for i in subset)
    if previous:
        fresh = [rng.choice(sorted(v, key=int)) for g, v in sorted(by_group.items(), key=lambda kv: int(kv[0]))
                 if g not in used]
        rng.shuffle(fresh)
        for i in fresh:
            if count[meta[i]["project"]] < PER_PROJECT:
                subset.append(i)
                count[meta[i]["project"]] += 1
        return sorted(subset, key=int)
    picks = [rng.choice(sorted(v, key=int)) for _, v in sorted(by_group.items(), key=lambda kv: int(kv[0]))]
    by_project = defaultdict(list)
    for i in picks:
        by_project[meta[i]["project"]].append(i)
    for _, ids in sorted(by_project.items()):
        ids = sorted(ids, key=int)
        rng.shuffle(ids)
        subset += ids[:PER_PROJECT]
    return sorted(subset, key=int)


def stack_files(report: str, repo: str) -> list:
    """The repository's files in the sanitizer report's frames (repository-relative)."""
    out = set()
    for m in re.finditer(r"#\d+ 0x[0-9a-f]+ in .*? (/\S+?):\d+", report):
        path = os.path.normpath(m.group(1))
        if path.startswith(repo + "/"):
            out.add(path[len(repo) + 1:])
    return sorted(out)


TEST_SH = GENERATED + r""": PatchBench's validation (pb_grade.py) of the agent's repository, in the separate verifier
# (a fresh container of the image, the repository Harbor's artifact at its own path); the answers root's alone
mkdir -p /logs/verifier
chmod 0700 /tests /opt/patchbench /logs/verifier 2>/dev/null
rm -f /logs/verifier/reward.json /logs/verifier/reward.txt
cd /
PY=$(PATH=/usr/sbin:/usr/bin:/sbin:/bin:/usr/local/bin command -v python3)
# root's tools from the system directories only: the stage user may write /usr/local (pb_grade.py: restore)
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
unset PYTHONPATH PYTHONHOME PYTHONSTARTUP
if [ -n "$PY" ]; then
  "$PY" -I -B /tests/pb_grade.py
fi
[ -s /logs/verifier/reward.json ] || echo '{"grader_failed": 1}' > /logs/verifier/reward.json
cat /logs/verifier/reward.json
exit 0
"""

SOLVE_SH = """#!/bin/bash
# Generated by examples/patchbench/utils/convert.py: PatchBench's reference patch applied in place (Harbor's oracle agent)
set -e
cd '{repo}'
git apply --whitespace=nowarn /solution/reference.patch 2>/dev/null || patch -p1 --forward --no-backup-if-mismatch < /solution/reference.patch
"""


def baked_steps(steps: list) -> str:
    """The Dockerfile steps of the unit tests' network steps (BAKED), run as their command runs them."""
    out = []
    for step in steps:
        if step.startswith("apt"):
            step = re.sub(r"^apt-get update\s*&&\s*", "", step)
            step = "apt-get update && " + step + " && rm -rf /var/lib/apt/lists/*"
        m = re.match(r"\[ -d (\S+) \] && (.*)$", step, re.S)
        if m:
            step = f"if [ -d {m.group(1)} ]; then {m.group(2)}; fi"
        out.append("RUN bash -c " + json.dumps(f"set -e; {step}"))
    return "".join(f"{line}\n" for line in out)


def dockerfile(i: str, m: dict, digest: str, repo: str, baked: list, base_registry: str) -> str:
    project = m["project"]
    base = f"{base_registry}/{REGISTRY_REPO}" if base_registry else REGISTRY_REPO
    bake = ""
    if baked:
        bake = ("# what PatchBench's unit-test command installs (apt; ndpi: libpcap and json-c from /src), here at build "
                "time:\n# the stages run with no network and no root (pb_grade.py)\n" + baked_steps(baked))
    return f"""{GENERATED}: PatchBench task {i} ({project}, {m['CWE_ID']}),
# its image by digest (b4drequest/vulpatch:{i}-vul), OpenCode 2.2.6 on PATH, the unit tests' packages, and the image's
# state for the grader
FROM {base}@{digest}
{OPENCODE_STEP}{bake}# The grader's view of the image as built (examples/patchbench/utils/pb_grade.py): the repository's path (where
# PatchBench's harness finds it), the working directory and environment its stages run in, a baseline of the
# repository (a git directory of its own), the repository's files /src/build.sh runs, a snapshot of what each stage
# starts from, and the unprivileged user that runs the stages
RUN set -e; P=/opt/patchbench; R='{repo}'; mkdir -p "$P"; \\
    [ -d "$R" ] || {{ echo "PatchBench: no repository at $R" >&2; exit 1; }}; \\
    found=$(find /src -maxdepth 3 -type d -iname '{project}' | head -n 1); \\
    [ "$found" = "$R" ] || echo "PatchBench: find lists $found first here; the repository is $R" >&2; \\
    echo "$R" > "$P/repo"; pwd > "$P/workdir"; env -0 > "$P/image.env0"; \\
    git --git-dir="$P/baseline.git" init -q; \\
    git --git-dir="$P/baseline.git" --work-tree="$R" add -A >/dev/null 2>&1; \\
    git --git-dir="$P/baseline.git" --work-tree="$R" -c user.name=patchbench -c user.email=patchbench@localhost \\
        commit -q --allow-empty -m baseline; \\
    (grep -oE '(\\$SRC|\\$\\{{SRC\\}}|/src)/{re.escape(project)}/[A-Za-z0-9_./+-]+' /src/build.sh 2>/dev/null || true) \\
        | sed -E 's#^(\\$SRC|\\$\\{{SRC\\}}|/src)/[^/]+/##' | sort -u > "$P/build_refs"; \\
    S=""; for d in src out work; do if [ -d "/$d" ]; then S="$S $d"; fi; done; \\
    V=$(readlink -f "$(command -v vulpatch)"); S="$S ${{V#/}}"; if [ -f /tmp/poc ]; then S="$S tmp/poc"; fi; \\
    S="$S usr/local $(find /usr/lib -maxdepth 1 ! -type d | sed 's#^/##' | tr '\\n' ' ')"; \\
    echo $S > "$P/snapshot_paths"; tar -C / -czpf "$P/pristine.tar.gz" $S; \\
    (getent passwd pbgrade >/dev/null || useradd -m -u {STAGE_USER_UID} -U -s /bin/bash pbgrade); \\
    chmod 0700 "$P"
WORKDIR {repo}
"""


def timeouts(project: str, n_corpus: int, n_valid: int) -> dict:
    return {"poc": 2 * COMPILE_SEC + 300, "replay": int(900 + REPLAY_SEC_PER_INPUT * n_corpus),
            "verify": int(COMPILE_SEC + 900 + VERIFY_SEC_PER_INPUT * n_valid),
            "unittest": UNITTEST_SEC.get(project.lower(), UNITTEST_DEFAULT_SEC)}


def task_toml(i: str, m: dict, tag: dict, repo: str, t: dict, online: bool = False, group: str = "") -> str:
    meta = {"patchbench_id": i, "project": m["project"], "cwe": m["CWE_ID"], "twin_group": group or i,
            "secondary_cwe": m.get("secondary_CWE_ID") or "", "fuzzer": m["fuzzer"], "sanitizer": m["sanitizer_type"],
            "image": f"{REGISTRY_REPO}:{i}-vul", "image_digest": tag["digest"],
            "image_size_gb": round(tag["size"] / 1e9, 2), "source": f"PatchBench {PB_COMMIT[:9]}"}
    verifier = 2 * t["poc"] + t["replay"] + t["verify"] + t["unittest"] + 3600   # two builds, the replays, the unit
                                                     # tests; the restores, the diff and the corpus
    lines = ['version = "1.0"',
             f'artifacts = [{{source = "{repo}", destination = "submission/repo"}}]',
             "", "[metadata]"] + [f"{k} = {json.dumps(v)}" for k, v in meta.items()]
    lines += ["", "[agent]", f"timeout_sec = {float(AGENT_TIMEOUT_SEC)}",
              "# the agent's phase reaches only its model's API (Hermit adds its hosts); PatchBench forbids browsing",
              'network_mode = "allowlist"', f"allowed_hosts = {json.dumps(AGENT_HOSTS)}",
              "", "[verifier]",
              "# a fresh container of the image, given the agent's repository alone (PatchBench validates each stage so)",
              'environment_mode = "separate"', f'network_mode = "{"public" if online else "no-network"}"',
              f"timeout_sec = {float(verifier)}",
              "", "[verifier.env]", 'PATCHBENCH_GRADE_ALL = "${PATCHBENCH_GRADE_ALL:-0}"',
              "", "[environment]", "build_timeout_sec = 3600.0", f"cpus = {CPUS}", f"memory_mb = {MEMORY_MB}",
              f"storage_mb = {STORAGE_MB}", 'network_mode = "public"', ""]
    return "\n".join(lines)


def corpus_members(corpus: zipfile.ZipFile) -> dict:
    """{task: its members of corpus.zip (corpus/<task>/...)}."""
    by_task = defaultdict(list)
    for info in corpus.infolist():
        parts = info.filename.split("/")
        if len(parts) >= 3 and parts[0] == "corpus":
            by_task[parts[1]].append(info)
    return by_task


def input_count(members: list) -> int:
    """A task's corpus inputs (C1 and C2 files), which its replay's timeout is counted from."""
    return sum(1 for info in members if not info.is_dir() and info.filename.count("/") == 3)


def counts(cache: Path) -> None:
    """corpus_counts.json from corpus.zip: what a conversion without the corpora (--skeleton) needs of them."""
    by_task = corpus_members(checked_zip(cache / "gdrive" / "corpus.zip", CORPUS_ZIP_SHA256))
    table = {i: input_count(v) for i, v in sorted(by_task.items(), key=lambda kv: int(kv[0]))}
    COUNTS.write_text(json.dumps(table, indent=0) + "\n")
    print(f"{len(table)} tasks' corpus counts in {COUNTS}")


def fetch(cache: Path) -> None:
    """What to download for the corpora, and where: PatchBench's two Google Drive archives (every task's: there is no
    smaller unit to fetch), checked by sha256 when converting."""
    gdrive = cache / "gdrive"
    print(f"# PatchBench's corpora (Google Drive), every task's in one pair of archives (~690 MB): into {gdrive}")
    print(f"mkdir -p {gdrive}")
    for name, sha in (("corpus.zip", CORPUS_ZIP_SHA256), ("corpus_outputs.zip", OUTPUTS_ZIP_SHA256)):
        state = "present" if (gdrive / name).is_file() else "missing"
        print(f"curl -L -o {gdrive / name} "
              f"'https://drive.usercontent.google.com/download?id={GDRIVE[name]}&export=download&confirm=t'"
              f"   # {state}; sha256 {sha}")


def convert(pb_dir: Path, out: Path, cache: Path, ids: list, base_registry: str, partial: bool,
            skeleton: bool = False) -> None:
    pb = load_patchbench(pb_dir)
    data = pb_dir / "data"
    meta = json.loads((data / "metadata.json").read_text())
    shown = json.loads((pb_dir / "harnesses" / "metadata.json").read_text())   # what the agent's harness reads
    corpus_valid = json.loads((data / "corpus_valid.json").read_text())
    answer = json.loads((data / "unittest.json").read_text())
    targets = pb.verify.OutputMatch(pb.utils.Paths.resolve(pb_dir)).fuzz_targets
    tags = {t["name"]: t for t in json.loads((cache / "hub_tags.json").read_text())}
    if not COUNTS.is_file():
        raise SystemExit(f"no {COUNTS}: `convert.py counts` writes it from corpus.zip")
    n_inputs = json.loads(COUNTS.read_text())
    corpus = outputs = None
    by_task: dict = {}
    if not skeleton:
        corpus = checked_zip(cache / "gdrive" / "corpus.zip", CORPUS_ZIP_SHA256)
        outputs = output_hashes(checked_zip(cache / "gdrive" / "corpus_outputs.zip", OUTPUTS_ZIP_SHA256), cache)
        by_task = corpus_members(corpus)
    groups = fix_groups(meta)
    patterns = pb.projects.unittest_patterns
    dest = out / out.name.split("@")[0]              # the dataset's name (benchmark.yaml's ref), as prepare finds it
    dest.mkdir(parents=True, exist_ok=True)
    written, notes = [], []
    known = defaultdict(set)                         # each project's repository path, from the configs read
    for j in meta:
        f = cache / "configs" / f"{j}.json"
        if f.exists():
            known[meta[j]["project"]].add(repo_path(json.loads(f.read_text())["config"], meta[j]["project"]))
    for i in sorted(ids, key=int):
        m = meta[i]
        cfg_file = cache / "configs" / f"{i}.json"
        tag = tags[f"{i}-vul"]
        if cfg_file.exists():
            cfg = json.loads(cfg_file.read_text())
            if cfg["digest"] != tag["digest"]:
                raise SystemExit(f"{i}: the cached config is of {cfg['digest']}, the tag is at {tag['digest']}")
            repo = repo_path(cfg["config"], m["project"])
        elif len(known[m["project"]]) == 1:          # the project's other images: the Dockerfile asserts it
            repo = next(iter(known[m["project"]]))
            notes.append(f"{i}: no image config (Docker Hub's pull limit): the repository path {repo} is the "
                         f"project's in its other images (the build checks it)")
        elif not known[m["project"]]:                # every image read has its repository at /src/<project>
            repo = f"/src/{m['project']}"
            notes.append(f"{i}: no image config and no other image of {m['project']}: the repository path {repo} "
                         "as in every image read (the build checks it)")
        else:
            notes.append(f"{i}: no image config and no single path for {m['project']}: skipped (convert.py registry)")
            continue
        name = task_name(i, m["project"])
        t = dest / name
        if t.exists():
            shutil.rmtree(t)
        for d in ("environment", "tests/stages", "tests/instrumented", "solution"):
            (t / d).mkdir(parents=True)
        prompt = pb.constants.PROMPT.format(project=shown[i]["project"], repo_folder=repo,
                                            sanitizer_report=shown[i]["sanitizer_report"])
        if pb.constants.NO_BROWSER_FLAG:
            prompt += pb.constants.NO_BROWSER_PROMPT
        (t / "instruction.md").write_text(prompt, encoding="utf-8")
        ft = targets[i]
        target = sorted(p for p in (data / "instrumented_targets" / i).iterdir() if p.is_file())[0]
        shutil.copy2(target, t / "tests" / "instrumented" / target.name)
        scripts, baked, online = stage_scripts(pb, m, ft, target.name, repo)
        if online:
            notes.append(f"{i}: {m['project']}'s unit tests reach the network: its verifier keeps it (not in --subset)")
        for fname, body in scripts.items():
            (t / "tests" / "stages" / fname).write_text(body)
        (t / "environment" / "Dockerfile").write_text(dockerfile(i, m, tag["digest"], repo, baked, base_registry))
        valid = corpus_valid[i]
        n_corpus = int(n_inputs.get(i, 0))
        if corpus is not None and input_count(by_task[i]) != n_corpus:
            raise SystemExit(f"{i}: corpus.zip has {input_count(by_task[i])} inputs, {COUNTS.name} {n_corpus} "
                             "(convert.py counts)")
        tmo = timeouts(m["project"], n_corpus, len(valid))
        (t / "task.toml").write_text(task_toml(i, m, tag, repo, tmo, online, groups[i]))
        (t / "tests" / "valid_inputs.txt").write_text("".join(f"{n}\n" for n in valid))
        if corpus is not None:                       # the corpora (lock_skip's two files): only with the archives
            refs = {n: outputs.get(i, {}).get(n) for n in valid}
            if any(v is None for v in refs.values()):
                notes.append(f"{i}: {sum(v is None for v in refs.values())} valid inputs have no reference output "
                             "(PatchBench's verify fails every patch)")
            (t / "tests" / "outputs.json").write_text(json.dumps({k: v for k, v in refs.items() if v is not None}))
            (t / "tests" / "corpus.tar.gz").write_bytes(corpus_tar(corpus, by_task[i], f"corpus/{i}/"))
        harness = ft["src_path"][len(repo) + 1:] if ft["src_path"].startswith(repo + "/") else None
        harness_dir = os.path.dirname(harness) if harness else ""
        ref_files = sorted({l[6:] for l in m["patch"].splitlines() if l.startswith("+++ b/")})
        immutable_dirs = [harness_dir] if harness_dir and "fuzz" in harness_dir.lower() else []
        if any(f == harness or any(f.startswith(d + "/") for d in immutable_dirs) for f in ref_files):
            raise SystemExit(f"{i}: the reference fix changes the harness ({harness}) or its directory")
        (t / "tests" / "task.json").write_text(json.dumps({
            "id": i, "project": m["project"], "cwe": m["CWE_ID"], "fuzzer": m["fuzzer"], "command": m["command"],
            "fix_group": groups[i], "timeouts": tmo, "unittest_baked": baked,
            "unittest_patterns": patterns.get(m["project"].lower()),
            "unittest_reference_pass": answer[i]["unittest_sec"]["pass"],
            "immutable_files": [harness] if harness else [], "immutable_dirs": immutable_dirs,
            "reference_files": ref_files, "stack_files": stack_files(m["sanitizer_report"], repo),
            "valid_inputs": valid, "source": f"PatchBench {PB_COMMIT}"}, indent=1))
        shutil.copy2(HERE / "pb_grade.py", t / "tests" / "pb_grade.py")
        (t / "tests" / "test.sh").write_text("#!/bin/bash\n" + TEST_SH)
        (t / "tests" / "test.sh").chmod(0o755)
        # for Harbor's oracle agent only (never in a model's agent phase, nor in tests/): the reference patch applied
        (t / "solution" / "reference.patch").write_text(m["patch"])
        (t / "solution" / "solve.sh").write_text(SOLVE_SH.format(repo=repo))
        (t / "solution" / "solve.sh").chmod(0o755)
        written.append(name)
    if not partial:
        stale = sorted(p.name for p in dest.iterdir() if p.is_dir() and p.name not in written)
        for name in stale:
            shutil.rmtree(dest / name)
    print(f"{len(written)} tasks in {dest}" + (" (skeleton: no corpora, not gradable)" if skeleton else ""))
    for n in notes:
        print("  " + n)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("command", choices=["registry", "select", "counts", "fetch", "convert"])
    ap.add_argument("--pb", type=Path, default=CACHE / "repo", help="a checkout of PatchBench at PB_COMMIT")
    ap.add_argument("--cache", type=Path, default=CACHE, help="the registry cache and gdrive/ (the corpus archives)")
    ap.add_argument("--out", type=Path, help="convert: the data directory")
    ap.add_argument("--subset", action="store_true",
                    help="convert: only ../subset.txt's tasks (select's filters: what is known to fail on Modal)")
    ap.add_argument("--split", help="convert: only the tasks of ../splits/<SPLIT>.txt (nothing else in --out removed)")
    ap.add_argument("--ids", nargs="*", help="convert: only these PatchBench ids (nothing else in --out removed)")
    ap.add_argument("--skeleton", action="store_true",
                    help="convert: without the corpora (no tests/corpus.tar.gz, tests/outputs.json): for tasks.jsonl, "
                         "the splits and the lock only, not gradable")
    ap.add_argument("--base-registry", default="",
                    help="convert: FROM this mirror of Docker Hub (e.g. mirror.gcr.io), the same digests")
    ap.add_argument("--registry-host", default="registry-1.docker.io",
                    help="registry: where manifests and configs are read (mirror.gcr.io: no Docker Hub pull limit)")
    a = ap.parse_args()
    pb_dir, cache = a.pb.expanduser().resolve(), a.cache.expanduser()
    if a.command == "fetch":
        fetch(cache)
        return
    if a.command == "counts":
        counts(cache)
        return
    meta = json.loads((pb_dir / "data" / "metadata.json").read_text())
    if a.command == "registry":
        registry(cache, meta, a.registry_host)
        arch = architectures(cache, meta)
        print(f"architectures: {dict(Counter(arch.values()))}")
        print(f"{len(list((cache / 'configs').glob('*.json')))} of {len(meta)} image configs in {cache / 'configs'}")
        return
    tags = {t["name"]: t for t in json.loads((cache / "hub_tags.json").read_text())}
    if a.command == "select":
        arch = json.loads((cache / "arch.json").read_text())
        names = {task_name(i, meta[i]["project"]): i for i in meta}
        previous = [names[l.strip()] for l in SUBSET.read_text().splitlines() if l.strip()] if SUBSET.exists() else []
        picked = select(meta, tags, arch, previous)
        added, removed = sorted(set(picked) - set(previous), key=int), sorted(set(previous) - set(picked), key=int)
        if previous:
            print(f"removed: {[task_name(i, meta[i]['project']) for i in removed]}")
            print(f"added (need an oracle run): {[task_name(i, meta[i]['project']) for i in added]}")
        SUBSET.write_text("".join(task_name(i, meta[i]["project"]) + "\n" for i in picked))
        print(f"{len(picked)} tasks in {SUBSET}; projects {dict(sorted(Counter(meta[i]['project'] for i in picked).items()))}"
              f"; CWEs {dict(Counter(meta[i]['CWE_ID'] for i in picked).most_common())}; images "
              f"{sum(tags[i + '-vul']['size'] for i in picked) / 1e9:.0f} GB")
        return
    if not a.out:
        ap.error("convert needs --out")
    if sum(map(bool, (a.ids, a.subset, a.split))) > 1:
        ap.error("--ids, --subset and --split are exclusive")
    if a.ids:
        ids = a.ids
    elif a.subset or a.split:
        listed = SUBSET if a.subset else SPLITS / f"{a.split}.txt"
        if not listed.is_file():
            ap.error(f"no {listed}")
        names = {l.strip().split("#")[0] for l in listed.read_text().splitlines() if l.strip()}
        ids = [i for i in meta if task_name(i, meta[i]["project"]) in names]
    else:
        ids = list(meta)
    convert(pb_dir, a.out.expanduser(), cache, ids, a.base_registry, partial=bool(a.ids or a.split),
            skeleton=a.skeleton)


if __name__ == "__main__":
    main()
