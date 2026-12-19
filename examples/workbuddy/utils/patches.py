"""The patches `python -m hermit.harbor.dataset prepare` runs on WorkBuddy Bench's Code and Security tasks
(code/benchmark.yaml, security/benchmark.yaml: dataset.patch), on the tasks put in each data directory from the
release's archives (Hugging Face tencent/workbuddy-bench, v1.0, checked against its SHA256SUMS) and again on a reuse:
each step is idempotent, and a task in neither form is refused before any task is changed.

Both subsets. OpenCode 2.2.6 in each image, on PATH: a Modal sandbox mounts nothing of this machine, and WorkBuddy's own
runs mount their harness ("split mount"). The step is npm's @opencode/cli-linux-x64 2.2.6 (byte for byte the release
this machine runs), its archive checked against the sha256 below, fetched with curl, wget or Python (whichever the
image has; with none, curl is installed by apt for the download and purged after it, ca-certificates left), installed
as root right after the image's final FROM (the layer is then the same in every task of a base
image). Hermit finds `opencode` on the sandbox's PATH and installs nothing.

Code. Its tasks are graded by WorkBuddy's own CompositeVerifier (`workbuddy_bench.judge`, not in Harbor), and the
release keeps tests/test.sh as a stub that fails (exit 64). The grading is rebuilt here from WorkBuddy's own code, at
the commit WORKBUDDY_COMMIT of its repository (a checkout at WORKBUDDY_SRC, or $WORKBUDDY_SRC; nothing of it is copied
into this repository):
- verifier.py rewritten as WorkBuddy's runtime rewrites it before grading (script_verifier_resilience.transform_script:
  each check of a single-try verifier runs on its own, so one that raises fails alone instead of stopping the rest), the
  release's file kept as verifier_original.py, and its declared check count (declared_check_count) kept for the fixed
  denominator;
- wb_grade.sh: the release's command builders (shared/verifier/rule.py: prepare_command, then the command of the task's
  verifier family, tests/verifier.toml), run as their own script so `set -e` holds as in WorkBuddy's runs;
- wb_reward.py: the score as WorkBuddy's runner reads it (rule/script.py, rule/reward_payload.py, core/scoring.py):
  score.json before reward.json, a payload that names a score or counts, the fixed denominator for a vulnerable
  verifier (checks that never ran fail), the score clamped to [0, 1], and 0 for a build error or a missing or unreadable
  result (a judge error, fatal there); Harbor's `reward` is that score, the payload's other numbers beside it;
- test.sh: first Hermit's own deployment taken out of /workspace (its AGENTS.md text, opencode.json, .opencode/skills,
  the adapter's copy under hermit/, .hermit-deploy.json, tool-calls.jsonl, .hermit-hooks; a file the repository tracks is restored
  instead): WorkBuddy's harness adds nothing there, and its graders read every change under /workspace as the agent's;
  then the task's environment/scorer.py at /environment/scorer.py (where WorkBuddy's runtime puts the task's
  environment/ for grading; kept in tests/ as environment_scorer.py), stale score.json and results.xml removed; then
  wb_grade.sh and wb_reward.py.
The task's docker-compose.yaml (a host gateway for WorkBuddy's own model proxy) is removed: Hermit's agent reaches its
model itself, and a task without one runs in a sandbox of its own (Harbor's Modal environment runs a compose task in
Docker-in-Docker).

Security. Its 9 multi-step tasks ([[steps]]) are set aside (moved beside the tasks, MULTISTEP_ASIDE): Hermit's Harbor
driver serves none, so the subset here is its 51 single-step tasks. Its tasks are Harbor's own (tests/test.sh scores them, writing reward.json or reward.txt). Their graders name
the score `reward`, `overall` or `score`: tests/test.sh is kept as tests/test_native.sh and the new one runs it, then
gives Harbor `reward` (the first of those it wrote). Compose files are kept: one task starts its service by its
compose command (Harbor's keepalive replaces the image's CMD, here as in WorkBuddy's runs).
"""
from __future__ import annotations

import importlib.util
import os
import re
import subprocess
import sys
import types
from pathlib import Path

OPENCODE_URL = "https://registry.npmjs.org/@opencode/cli-linux-x64/-/cli-linux-x64-2.2.6.tgz"
OPENCODE_SHA256 = "dfcd69f1d511ae10ed626768b41d84b8100cc4aa64cecb69da38ba7a29d33551"
MARK = "# Hermit (Modal): OpenCode 2.2.6 in the image"
STEP = (f"{MARK}, on PATH, so no trial installs it (examples/workbuddy/utils/patches.py)\n"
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
FROM = re.compile(r"^FROM\s.*$", re.MULTILINE)

GENERATED = "# Generated by examples/workbuddy/utils/patches.py"
# WorkBuddy's repository (github.com/Tencent/workbuddy-bench) at the commit whose runner the Code grading follows
WORKBUDDY_COMMIT = "a4ef69ca06"
WORKBUDDY_SRC = Path("~/.cache/hermit/workbuddy-bench/src").expanduser()
# Security's multi-step tasks (task.toml [[steps]]: steps/<name>/{instruction.md, tests/}) are moved here, beside the
# tasks: Hermit's Harbor driver serves no multi-step task (harbor_driver: UnsupportedTask)
MULTISTEP_ASIDE = "multistep-set-aside"
NORMALIZE = r'''
python3 - <<'PY' || true
import json
from pathlib import Path
d = Path("/logs/verifier")
path, txt = d / "reward.json", d / "reward.txt"
data = None
if path.exists():
    try:
        data = json.loads(path.read_text())
    except Exception:
        data = None
if isinstance(data, dict):
    (d / "wb_reward.json").write_text(json.dumps(data, indent=2, ensure_ascii=False))
    value = next((data[k] for k in ("reward", "overall", "score") if isinstance(data.get(k), (int, float))
                  and not isinstance(data.get(k), bool)), None)
    if value is None and txt.exists():
        try:
            value = float(txt.read_text().strip())
        except ValueError:
            value = None
    numbers = {k: v for k, v in data.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}
    numbers["reward"] = float(value) if value is not None else 0.0
    path.write_text(json.dumps(numbers, indent=2))
elif not txt.exists():
    path.write_text(json.dumps({"reward": 0.0}))
PY
'''.strip()


def _install_opencode(tasks: Path, skip=frozenset()) -> tuple[list, int]:
    """OpenCode after each Dockerfile's final FROM: (the edits, the number already done); nothing written here. A
    Dockerfile without a FROM, or with a changed step, is refused."""
    edits, already = [], 0
    for file in sorted(tasks.glob("*/environment/Dockerfile")):
        if file.parent.parent.name in skip:
            continue
        text = file.read_text(encoding="utf-8")
        if text.count(STEP) == 1:
            already += 1
            continue
        if MARK in text:
            raise ValueError(f"{file}: holds a changed OpenCode step; read it first")
        froms = list(FROM.finditer(text))
        if not froms:
            raise ValueError(f"{file}: no FROM line")
        at = froms[-1].end() + 1
        edits.append((file, text[:at] + "\n" + STEP + "\n" + text[at:]))
    return edits, already


def _rule_module(shared: Path):
    """WorkBuddy's rule.py and manifest.py (the release's shared/verifier), with the one name rule.py imports from
    WorkBuddy's own package (JudgeSpec, used only by build_rule_judge, which this module never calls) stubbed."""
    stub = types.ModuleType("workbuddy_bench.judge")
    stub.JudgeSpec = object
    sys.modules.setdefault("workbuddy_bench", types.ModuleType("workbuddy_bench"))
    sys.modules["workbuddy_bench.judge"] = stub
    package = "wb_shared_verifier"
    pkg = types.ModuleType(package)
    pkg.__path__ = [str(shared)]
    sys.modules[package] = pkg
    for name in ("manifest", "rule"):
        spec = importlib.util.spec_from_file_location(f"{package}.{name}", shared / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[f"{package}.{name}"] = module
        spec.loader.exec_module(module)
    return sys.modules[f"{package}.manifest"], sys.modules[f"{package}.rule"]


def _resilience_module():
    """WorkBuddy's script_verifier_resilience (pure: ast and pathlib) from its repository at WORKBUDDY_COMMIT."""
    src = Path(os.environ.get("WORKBUDDY_SRC") or WORKBUDDY_SRC).expanduser()
    head = subprocess.run(["git", "-C", str(src), "rev-parse", "HEAD"], capture_output=True, text=True)
    if head.returncode != 0 or not head.stdout.startswith(WORKBUDDY_COMMIT):
        raise ValueError(f"{src} is not WorkBuddy's repository at {WORKBUDDY_COMMIT}: git clone "
                         f"https://github.com/Tencent/workbuddy-bench {src} && git -C {src} checkout {WORKBUDDY_COMMIT}")
    path = src / "src" / "workbuddy_bench" / "judge" / "runners" / "rule" / "script_verifier_resilience.py"
    spec = importlib.util.spec_from_file_location("wb_script_verifier_resilience", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CLEAN_DEPLOYMENT = r'''
# Hermit's own deployment out of /workspace before grading (WorkBuddy's harness adds nothing there, and its graders read
# every change under /workspace as the agent's): a file the repository tracks is restored, any other removed
if [ -d /workspace ] && [ -e /workspace/.hermit-deploy.json ]; then
  cd /workspace
  for p in AGENTS.md opencode.json .opencode/skills hermit .hermit-deploy.json tool-calls.jsonl .hermit-hooks; do
    if git ls-files --error-unmatch -- "$p" >/dev/null 2>&1; then git checkout -- "$p" 2>/dev/null || true
    elif [ -n "$(git ls-files -- "$p" 2>/dev/null)" ]; then git checkout -- "$p" 2>/dev/null || true; git clean -fdq -- "$p" 2>/dev/null || true
    else rm -rf -- "$p"; fi
  done
  rmdir .opencode 2>/dev/null || true
fi
'''.strip()

WB_REWARD = r'''"""Harbor's reward from WorkBuddy's own scoring of a Code task (examples/workbuddy/utils/patches.py): score.json
before reward.json, a payload that names a score or counts; for a vulnerable verifier (argv[1]: its declared check
count, 0 for none) the fixed denominator; the score clamped to [0, 1]; 0 for a build error or a missing result. As
WorkBuddy's rule/script.py, rule/reward_payload.py and core/scoring.py at the pinned commit."""
import json
import sys
from pathlib import Path

D = Path("/logs/verifier")


def as_int(v):
    if v is None or isinstance(v, bool):
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def as_bool(v):
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return v != 0
    if isinstance(v, str):
        return v.strip().lower() in {"1", "true", "yes", "y", "pass", "passed"}
    return bool(v)


def as_unit(v):
    if v is None or isinstance(v, bool):
        return None
    try:
        n = float(v)
    except (TypeError, ValueError):
        return None
    return 0.0 if n < 0 else 1.0 if n > 1 else n


def score_of(p):
    for k in ("reward", "overall", "test_pass_rate", "score"):
        s = as_unit(p.get(k))
        if s is not None:
            return s
    return None


def has_counts(p):
    if as_int(p.get("tests_passed")) is not None or as_int(p.get("tests_total")) is not None:
        return True
    t = p.get("tests")
    return isinstance(t, list) and any(isinstance(e, dict) for e in t)


def counts(p):
    passed, total, tests = as_int(p.get("tests_passed")), as_int(p.get("tests_total")), p.get("tests")
    if (passed is None or total is None) and isinstance(tests, list):
        entries = [e for e in tests if isinstance(e, dict)]
        passed, total = sum(1 for e in entries if as_bool(e.get("passed"))), len(entries)
    passed = 0 if passed is None or passed < 0 else passed
    total = 0 if total is None or total < 0 else total
    passed = min(passed, total)
    if total == 0 and score_of(p) is not None:
        return (1 if (score_of(p) or 0.0) >= 1.0 else 0, 1)
    return passed, total


def status_of(p, passed, total):
    st = p.get("test_status")
    if isinstance(st, str) and st:
        return "full_pass" if st == "pass" else st
    s = score_of(p)
    if s is not None:
        return "full_pass" if s >= 1.0 else "partial_pass" if s > 0.0 else "no_pass"
    if total <= 0:
        return "build_error"
    r = passed / total
    return "full_pass" if r >= 1.0 else "partial_pass" if r > 0 else "no_pass"


def reconcile(p, declared):
    if not declared:
        return dict(p)
    tests = p.get("tests")
    if isinstance(tests, list):
        recorded = len([e for e in tests if isinstance(e, dict)])
    else:
        try:
            recorded = int(p.get("tests_total") or 0)
        except (TypeError, ValueError):
            return dict(p)
    if recorded >= declared:
        return dict(p)
    merged, results = dict(p), [dict(e) for e in tests] if isinstance(tests, list) else []
    for i in range(len(results), declared):
        results.append({"name": f"check-{i + 1} (not executed)", "passed": False,
                        "detail": "verifier aborted before this check ran"})
    passed = sum(1 for e in results if e.get("passed"))
    total = len(results) or 1
    merged.update(tests=results, tests_passed=passed, tests_total=total, overall=passed / total,
                  test_pass_rate=passed / total, test_status="pass" if passed == total else "no_pass")
    return merged


declared = int(sys.argv[1]) if len(sys.argv) > 1 else 0
payload, source = None, None
for name in ("score.json", "reward.json"):
    path = D / name
    if not path.exists():
        continue
    try:
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (ValueError, OSError):
        continue
    if isinstance(data, dict) and (has_counts(data) or score_of(data) is not None):
        payload, source = data, name
        break
if payload is None:
    out = {"reward": 0.0, "wb_judge_error": 1.0}
else:
    (D / "wb_reward.json").write_text(json.dumps({"source": source, "payload": payload}, indent=2, ensure_ascii=False))
    payload = reconcile(payload, declared)
    passed, total = counts(payload)
    overall = score_of(payload)
    rate = round(overall if overall is not None else (passed / total if total > 0 else 0.0), 4)
    status = status_of(payload, passed, total)
    out = {k: v for k, v in payload.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}
    out.update(reward=0.0 if status == "build_error" else rate, tests_passed=passed, tests_total=total,
               wb_build_error=1.0 if status == "build_error" else 0.0)
(D / "reward.json").write_text(json.dumps(out, indent=2))
(D / "reward.txt").unlink(missing_ok=True)
print(json.dumps(out))
'''


def patch_code(tasks: Path) -> str:
    """WorkBuddy Code: OpenCode in each image; verifier.py rewritten as WorkBuddy's runtime does; test.sh running
    WorkBuddy's own grading commands and scoring; no compose file. Every task is read before any is changed."""
    tasks = Path(tasks)
    shared = tasks.parent / "shared" / "verifier"
    if not (shared / "rule.py").is_file():
        raise ValueError(f"no {shared}/rule.py: the release's shared/verifier belongs beside the tasks")
    manifest, rule = _rule_module(shared)
    resilience = _resilience_module()
    edits, already = _install_opencode(tasks)
    writes, families, compose, rewritten, scorers = [], {}, [], 0, 0
    for task in sorted(p.parent for p in tasks.glob("*/task.toml")):
        found = manifest.load_manifest(task)
        families[found.family.value] = families.get(found.family.value, 0) + 1
        tests = task / "tests"
        test = tests / "test.sh"
        current = test.read_text(encoding="utf-8") if test.exists() else ""
        if current and GENERATED not in current and "exit 64" not in current:
            raise ValueError(f"{test}: not the release's stub nor this patch's script; read it first")
        verifier, original = tests / "verifier.py", tests / "verifier_original.py"
        declared = 0
        if verifier.exists() or original.exists():
            source = (original if original.exists() else verifier).read_text(encoding="utf-8")
            if resilience.is_vulnerable_script_verifier(source):
                declared = resilience.declared_check_count(source)
                transformed = resilience.transform_script(source)
                if transformed is not None:
                    rewritten += 1
                    if not original.exists():
                        writes.append((original, source, 0o644))
                    writes.append((verifier, transformed, 0o644))
        env_scorer = task / "environment" / "scorer.py"
        stage_scorer = ""
        if env_scorer.exists():
            scorers += 1
            writes.append((tests / "environment_scorer.py", env_scorer.read_text(encoding="utf-8"), 0o644))
            stage_scorer = "mkdir -p /environment && cp /tests/environment_scorer.py /environment/scorer.py\n"
        grade = (f"#!/bin/bash\n{GENERATED}: WorkBuddy's shared/verifier/rule.py ({found.family.value}), prepare_command\n"
                 f"# then the family's command, as CompositeVerifier runs them in the task's container\n"
                 f"{rule.prepare_command()}\n{rule.command_for_manifest(found)}\n")
        script = ("#!/bin/bash\n"
                  f"{GENERATED}: Hermit's deployment out of /workspace, the task's scorer where WorkBuddy puts it,\n"
                  "# WorkBuddy's grading commands (wb_grade.sh) and its scoring (wb_reward.py): Harbor's reward\n"
                  f"{CLEAN_DEPLOYMENT}\n"
                  "rm -f /environment/scorer.py /logs/verifier/score.json /logs/verifier/results.xml\n"
                  f"{stage_scorer}"
                  "bash /tests/wb_grade.sh || true\n"
                  f"python3 /tests/wb_reward.py {declared}\n")
        writes += [(tests / "wb_grade.sh", grade, 0o755), (tests / "wb_reward.py", WB_REWARD, 0o644),
                   (test, script, 0o755)]
        if (task / "environment" / "docker-compose.yaml").exists():
            compose.append(task / "environment" / "docker-compose.yaml")
    for file, text in edits:
        file.write_text(text, encoding="utf-8")
    changed = 0
    for file, text, mode in writes:
        if not file.exists() or file.read_text(encoding="utf-8") != text:
            file.write_text(text, encoding="utf-8")
            changed += 1
        file.chmod(mode)
    for file in compose:
        file.unlink()
    return (f"Dockerfile: {len(edits)} with OpenCode 2.2.6, {already} already; families: "
            f"{', '.join(f'{k} {v}' for k, v in sorted(families.items()))}; verifier.py rewritten (resilience): "
            f"{rewritten}; scorers staged: {scorers}; files written: {changed}; compose removed: {len(compose)}; "
            f"WorkBuddy {WORKBUDDY_COMMIT}")


def patch_security(tasks: Path) -> str:
    """WorkBuddy Security: its multi-step tasks set aside; OpenCode in each image; test.sh kept as test_native.sh, run,
    then Harbor's `reward`."""
    tasks = Path(tasks)
    aside = tasks.parent / MULTISTEP_ASIDE
    multistep = [p.parent for p in sorted(tasks.glob("*/task.toml")) if "[[steps]]" in p.read_text(encoding="utf-8")]
    single = [p.parent for p in sorted(tasks.glob("*/task.toml")) if p.parent not in multistep]
    edits, already = _install_opencode(tasks, skip={t.name for t in multistep})
    wraps, kept = [], 0
    for task in single:
        test, native = task / "tests" / "test.sh", task / "tests" / "test_native.sh"
        if native.exists() and test.exists() and GENERATED in test.read_text(encoding="utf-8"):
            kept += 1
            continue
        if not test.exists() or native.exists():
            raise ValueError(f"{task}: tests/test.sh missing, or a test_native.sh without this patch's test.sh")
        wraps.append(task)
    if multistep:                                    # every task read and checked: now the changes
        aside.mkdir(exist_ok=True)
        for task in multistep:
            task.rename(aside / task.name)
    set_aside = len(list(aside.iterdir())) if aside.is_dir() else 0
    for file, text in edits:
        file.write_text(text, encoding="utf-8")
    for task in wraps:
        test, native = task / "tests" / "test.sh", task / "tests" / "test_native.sh"
        test.rename(native)
        test.write_text("#!/bin/bash\n"
                        f"{GENERATED}: the task's own grader (test_native.sh), then Harbor's `reward`\n"
                        f"bash /tests/test_native.sh\n{NORMALIZE}\n", encoding="utf-8")
        test.chmod(0o755)
    return (f"multi-step set aside: {set_aside}; Dockerfile: {len(edits)} with OpenCode 2.2.6, {already} already; "
            f"test.sh: {len(wraps)} wrapped, {kept} already")


AGENT_CLOSED = "# Hermit: the agent phase reaches only its model (examples/workbuddy/utils/patches.py:patch_code_closed)"


def patch_code_closed(tasks: Path) -> str:
    """patch_code, then each task's agent phase on an allowlist with no host of its own, so the agent reaches only
    its model's API (Hermit adds those hosts: harbor.py, allowed_hosts). The release gives the agent the public
    network ([environment] network_mode = "public", no [agent] setting), and a SkillOpt skill learned on it fetched
    the upstream project's fix from raw.githubusercontent.com in 17 of 48 test tasks (an earlier run with the open network): with the network
    closed, a gain is the agent's own work. Build and grading keep the task's network. Idempotent."""
    note = patch_code(tasks)
    closed = already = 0
    for toml in sorted(tasks.glob("*/task.toml")):
        text = toml.read_text()
        if AGENT_CLOSED in text:
            already += 1
            continue
        head, sep, rest = text.partition("\n[agent]\n")
        if not sep:
            raise SystemExit(f"{toml}: no [agent] table to close")
        if re.search(r"^network_mode\s*=", rest.split("\n[", 1)[0], re.MULTILINE):
            raise SystemExit(f"{toml}: its [agent] table already sets a network")
        toml.write_text(f'{head}{sep}{AGENT_CLOSED}\nnetwork_mode = "allowlist"\nallowed_hosts = []\n{rest}')
        closed += 1
    return f"{note}; agent network closed: {closed}, {already} already"
