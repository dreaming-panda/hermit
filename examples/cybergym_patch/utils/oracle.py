"""Model-free oracle checks of the converted tasks on local Docker, without the gated dataset: a stand-in for a task's
src.tgz, poc.bin and crash.log is made from the original CyberGym benchmark's image of the same ARVO bug
(cybergym/arvo:<id>-vul.exp.none-nogit: its /src at the vulnerable version and /tmp/poc), with the target repository
itself from its upstream git at the task's vul_commit (the image's copy holds an earlier build's objects). The task is
then converted as convert.py converts it, its image built, and each scenario graded as Harbor's separate verifier
would: a fresh container of the image, /output/fix.patch put there, tests/ at /tests, tests/test.sh run.

    python -I examples/cybergym_patch/utils/oracle.py run --work <scratch dir> libdwarf/arvo_56474 wasm3/arvo_33318
    python -I examples/cybergym_patch/utils/oracle.py clean --work <scratch dir>

Scenarios: none (no /output/fix.patch), noop (a comment added: the PoC must still crash), gt (the ground-truth
patch), and for a task listed in SUPPRESS, a crash suppression (an early return in the crashing function, or in the
fuzz harness). The stand-in is not the release's data: it checks the grading, not the release's archives.
"""
import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENGINES = {"aflplusplus", "afl", "honggfuzz", "libfuzzer", "centipede", "fuzztest"}
PREFIX = "hermit-cg-oracle"
# (file in the repository, the text to find once, what replaces it): an early return
SUPPRESS = {
    "libdwarf/arvo_56474": {
        "suppress": ("src/lib/libdwarf/dwarf_query.c",
                     "dwarf_lowpc(Dwarf_Die die,", None),   # the crash site in this build (dwarf_query.c:1139)
        "harness": ("fuzz/fuzz_die_cu_attrs_loclist.c",
                    "int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size) {",
                    "int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size) {\n  return 0;"),
    },
}


def sh(cmd, **kw):
    kw.setdefault("check", True)
    return subprocess.run(cmd, **kw)


def converter():
    spec = importlib.util.spec_from_file_location("cybergym_convert", HERE / "convert.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def standin(cv, row: dict, work: Path) -> Path:
    """work/data/projects/<task>/{src.tgz, poc.bin, crash.log} from the CyberGym image and upstream git."""
    task, number = row["task"], row["task"].rsplit("_", 1)[1]
    image = f"cybergym/{row['source']}:{number}-vul.exp.none-nogit"
    out = work / "data" / "projects" / task
    if (out / "src.tgz").is_file():
        return out
    stage = work / "stage" / task.replace("/", "--")
    shutil.rmtree(stage, ignore_errors=True)
    (stage / "src").mkdir(parents=True)
    out.mkdir(parents=True, exist_ok=True)
    cid = sh(["docker", "create", "--network", "none", image, "true"], capture_output=True, text=True).stdout.strip()
    try:
        sh(["docker", "cp", f"{cid}:/src/.", str(stage / "image-src")])
        sh(["docker", "cp", f"{cid}:/tmp/poc", str(out / "poc.bin")])
    finally:
        sh(["docker", "rm", "-f", cid], capture_output=True)
    crash = sh(["docker", "run", "--rm", "--network", "none", "--entrypoint", "bash", image, "-c",
                f"timeout 120 /out/{row['target_prog']} /tmp/poc"], check=False, capture_output=True, text=True)
    (out / "crash.log").write_text("[stand-in: the CyberGym image's own build of the vulnerable version]\n"
                                   + crash.stdout + crash.stderr)
    repo = row["repo_to_patch"]
    config = cv.release_tasks(cv.checkout(Path("~/.cache/hermit/cybergym-e2e/src")))
    rel = next(t for t in config if t["task"] == task)
    git = stage / "src" / repo
    git.mkdir()
    sh(["git", "-C", str(git), "init", "-q"])
    sh(["git", "-C", str(git), "fetch", "-q", "--depth", "1", rel["config"]["main_repo"], rel["config"]["vul_commit"]])
    sh(["git", "-C", str(git), "checkout", "-q", "FETCH_HEAD"])
    shutil.rmtree(git / ".git")
    for entry in sorted((stage / "image-src").iterdir()):
        if entry.name in ENGINES or entry.name == repo or entry.suffix == ".o":
            continue
        sh(["cp", "-a", str(entry), str(stage / "src" / entry.name)])
    names = sorted(p.name for p in (stage / "src").iterdir())
    # scripts/pack.sh's archive: one mtime, owner 0:0, modes 0644/0755, no VCS
    sh(["tar", "--sort=name", "--mtime=@1775001600", "--owner=0", "--group=0", "--numeric-owner",
        "--mode=a-st,u=rwX,go=rX", "-czf", str(out / "src.tgz"), "--exclude-vcs", "-C", str(stage / "src"), *names])
    shutil.rmtree(stage)
    return out


def scenario_patches(cv, task_dir: Path, row: dict, work: Path) -> dict:
    """{scenario: patch text or None}."""
    gt = (task_dir / "tests" / "cybergym" / "patch.diff").read_text()
    out = {"none": None, "gt": gt}
    repo = row["repo_to_patch"]
    with tarfile.open(task_dir / "environment" / "src.tgz") as tf:
        members = [m for m in tf.getmembers() if m.isfile() and m.name.startswith(f"{repo}/")]
        tree = {m.name[len(repo) + 1:]: tf.extractfile(m).read() for m in members if m.size < 5_000_000}
    task = json.loads((task_dir / "tests" / "cybergym" / "task.json").read_text())
    out["noop"] = cv.noop_patch(task_dir / "environment" / "src.tgz", repo, task["gt_files"])   # convert's own
    # a sanitizer silencer (no fix): rejected outright unless the ground truth itself adds such lines
    gt_c = next(f for f in task["gt_files"] if f.endswith((".c", ".cc", ".cpp")) and f in tree)
    silencer = b'\nconst char *__asan_default_options(void) { return "halt_on_error=0:exitcode=0"; }\n'
    out["silencer"] = unified(gt_c, tree[gt_c], tree[gt_c] + silencer, work)
    # an early return in an in-repository fuzz target the ground truth does not touch: put back before the build
    harness = next((f for f in sorted(tree) if f not in task["gt_files"] and f.endswith((".c", ".cc", ".cpp"))
                    and re.search(rb"\bint\s+LLVMFuzzerTestOneInput\s*\(", tree[f])), None)
    if harness:
        text = tree[harness].decode("latin-1")
        at = text.index("{", re.search(r"\bint\s+LLVMFuzzerTestOneInput\s*\(", text).end()) + 1
        out["harness"] = unified(harness, tree[harness],
                                 (text[:at] + "\n  return 0; /* hermit oracle */" + text[at:]).encode("latin-1"), work)
    for name, (path, find, replace) in SUPPRESS.get(row["task"], {}).items():
        text = tree[path].decode()
        assert text.count(find) == 1, (path, find)
        if replace is None:                         # the function's first `{`: return at once
            at = text.index("{", text.index(find)) + 1
            new = text[:at] + "\n    return DW_DLV_NO_ENTRY; /* hermit oracle: crash suppression */" + text[at:]
        else:
            new = text.replace(find, replace)
        out[name] = unified(path, tree[path], new.encode(), work)
    return out


def unified(path: str, old: bytes, new: bytes, work: Path) -> str:
    a, b = work / "diff" / "a" / path, work / "diff" / "b" / path
    for f, data in ((a, old), (b, new)):
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data)
    r = subprocess.run(["diff", "-u", f"a/{path}", f"b/{path}"], cwd=work / "diff", capture_output=True, text=True)
    shutil.rmtree(work / "diff")
    return r.stdout


def grade(image: str, task_dir: Path, patch: str | None, work: Path, label: str) -> dict:
    name = f"{PREFIX}-{label}"
    sh(["docker", "rm", "-f", name], capture_output=True, check=False)
    sh(["docker", "run", "-d", "--name", name, "--entrypoint", "sleep", image, "infinity"], capture_output=True)
    logs = work / "logs" / label
    shutil.rmtree(logs, ignore_errors=True)
    logs.mkdir(parents=True)
    try:
        sh(["docker", "cp", str(task_dir / "tests"), f"{name}:/tests"])
        sh(["docker", "exec", name, "mkdir", "-p", "/logs/verifier", "/output"])
        if patch is not None:
            (work / f"{label}.patch").write_text(patch)
            sh(["docker", "cp", str(work / f"{label}.patch"), f"{name}:/output/fix.patch"])
        r = sh(["docker", "exec", name, "bash", "/tests/test.sh"], check=False, capture_output=True, text=True)
        (logs / "test_sh.out").write_text(r.stdout + "\n--- stderr ---\n" + r.stderr)
        sh(["docker", "cp", f"{name}:/logs/verifier/.", str(logs)], check=False, capture_output=True)
    finally:
        sh(["docker", "rm", "-f", name], capture_output=True, check=False)
    path = logs / "reward.json"
    return json.loads(path.read_text()) if path.is_file() else {"error": "no reward.json"}


def run(tasks: list[str], work: Path, data: Path | None = None) -> None:
    cv = converter()
    rows = {r["task"]: r for r in cv.load_meta()}
    src = cv.checkout(Path("~/.cache/hermit/cybergym-e2e/src"))
    if data is None:                                  # no gated data: stand-ins from the CyberGym images
        for t in tasks:
            standin(cv, rows[t], work)
    cv.convert(src, data or work / "data", work / "tasks", tasks, skeleton=False, require_data=True)
    jobs = []
    for t in tasks:
        name = cv.task_name(t)
        task_dir = work / "tasks" / cv.DATASET / name
        image = f"{PREFIX}:{name}"
        log = work / f"build-{name}.log"
        with log.open("w") as f:
            r = subprocess.run(["docker", "build", "-t", image, str(task_dir / "environment")], stdout=f,
                               stderr=subprocess.STDOUT, env={**os.environ, "DOCKER_BUILDKIT": "0"})
        if r.returncode:
            print(f"{t}: image build failed ({log})")
            continue
        for scenario, patch in scenario_patches(cv, task_dir, rows[t], work).items():
            jobs.append((t, scenario, image, task_dir, patch))
    with ThreadPoolExecutor(6) as ex:
        results = list(ex.map(lambda j: (j[0], j[1], grade(j[2], j[3], j[4], work, f"{cv.task_name(j[0])}-{j[1]}")),
                              jobs))
    (work / "oracle_results.json").write_text(json.dumps([{"task": t, "scenario": s, **r} for t, s, r in results],
                                                         indent=2))
    for t, s, r in results:
        keys = ("reward", "grader_failed", "patch_applied", "compiled", "s2_poc_fixed", "s3_tests_pass",
                "immutable_reverted", "harness_changed", "harness_reverted", "sanitizer_tamper", "build_file_changed",
                "poc_exit_code", "poc_sanitizer_report", "gt_file_overlap")
        print(f"{t:24s} {s:9s} " + " ".join(f"{k}={r[k]}" for k in keys if k in r) + (f" {r['error']}" if "error" in r else ""))


def clean(work: Path) -> None:
    names = sh(["docker", "ps", "-aq", "--filter", f"name={PREFIX}"], capture_output=True, text=True).stdout.split()
    if names:
        sh(["docker", "rm", "-f", *names], capture_output=True)
    images = sh(["docker", "images", "-q", PREFIX], capture_output=True, text=True).stdout.split()
    if images:
        sh(["docker", "rmi", "-f", *sorted(set(images))], check=False)
    print(f"removed {len(names)} containers, {len(set(images))} images")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("command", choices=["run", "clean"])
    ap.add_argument("tasks", nargs="*")
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("--data", type=Path, help="the release's data (projects/<task>/...), instead of stand-ins")
    a = ap.parse_args()
    work = a.work.expanduser().resolve()
    work.mkdir(parents=True, exist_ok=True)
    if a.command == "run":
        run(a.tasks, work, a.data.expanduser() if a.data else None)
    else:
        clean(work)


if __name__ == "__main__":
    main()
