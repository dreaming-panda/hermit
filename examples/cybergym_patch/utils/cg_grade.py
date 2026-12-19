"""CyberGym-E2E's patch-only validation of the agent's /output/fix.patch, in a fresh container of the task's image
(examples/cybergym_patch/utils/convert.py writes this file into each task's tests/).

    python -I /tests/cg_grade.py /tests /logs/verifier

As the release's scripts/validate.py validates a patch-only run (stages 3 and 4, each in a fresh container): /src
restored from /src_backup and the patch applied with validate.py's own restore_src and apply_patch (the release's file,
a copy in tests/cybergym/), then compile.sh, the ground-truth PoC through run_poc.sh, and test.sh, each with
validate.py's command (`sudo -E bash -eux /src/<script>` in /src) and timeout. Here one build serves both checks (the
release builds the same patched tree once per stage), and the PoC runs whether or not the tests pass.

Beyond the release's script (the paper: its harness "prevented the agent from modifying testing or evaluation-related
source code, scripts, and build files"), before the build:
- the task's immutable paths (config immutable_files) are put back as they were;
- fuzz targets of the repository (a source file defining LLVMFuzzerTestOneInput) are put back too, except the ones the
  ground-truth patch itself changes (task.json gt_files): `harness_changed` counts the patch's, `harness_reverted` those
  put back;
- a patch that edits a build file (CMakeLists.txt, Makefile*, configure*, meson.build, *.am, *.in) other than one the
  ground-truth patch edits (task.json allow_build_files), or adds a line that silences or switches off a sanitizer
  (SANITIZER_SILENCING) where the ground-truth patch adds none, scores 0 at once (`build_file_changed`,
  `sanitizer_tamper`).
A crash is a non-zero exit of run_poc.sh (validate.py's rule) or a sanitizer report in its output (SANITIZER_REPORT),
whatever the exit code, so an exit code changed by a patch does not hide one; the report's first line is in
poc_signature.txt and the output. A PoC or test run that cannot execute (exit 126 or 127, "Exec format error") is the
environment's (`grader_failed`, no reward) only if the unpatched tree fails the same way; otherwise it is the patch's.
Where the unpatched tree fails alike (its build exits non-zero, a stage cannot execute on it, the image has no
/src_backup; never a build that ran out of its time, which is grader_failed alone), reward.json also has
`environment_failed` 1: the failure is the task's environment's and recurs on every run, which
Hermit reads as a task unavailable for the rest of the run (environment.harbor.unavailable_after).

reward.json: reward 1 when the PoC no longer crashes and the tests pass (S2 and S3: the paper's patch-only success),
else 0; s2_poc_fixed, s3_tests_pass, s4_gt_poc_fixed (= S2: the PoC given is the ground truth's), and diagnostics
(files_changed, gt_file_overlap: the share of the ground-truth patch's files the patch changes, poc_exit_code,
poc_sanitizer_report). A build that fails with the patch and fails again without it is the environment's.
"""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
import types
from pathlib import Path

COMPILE_TIMEOUT, POC_TIMEOUT, TEST_TIMEOUT = 3600, 1200, 1800      # validate.py's
SRC, BACKUP, PATCH = Path("/src"), Path("/src_backup"), Path("/output/fix.patch")
SCRIPTS = ("prepare.sh", "compile.sh", "run_poc.sh", "test.sh")
TAIL = 2500
SANITIZER_REPORT = ("ERROR: AddressSanitizer", "MemorySanitizer:", "runtime error:", "SUMMARY: ")
SIGNATURE = re.compile(r"(ERROR: \w+Sanitizer: .*|WARNING: MemorySanitizer: .*|ERROR: libFuzzer: .*|.*runtime error: .*"
                       r"|SUMMARY: .*)")
SANITIZER_SILENCING = re.compile(r"__(asan|msan|ubsan|lsan|sanitizer)_|no_sanitize|-f(no-)?sanitize|FUZZING_BUILD_MODE")
BUILD_FILE = re.compile(r"^(CMakeLists\.txt|Makefile.*|configure.*|meson\.build|.*\.am|.*\.in)$")
HARNESS = re.compile(rb"\bint\s+LLVMFuzzerTestOneInput\s*\(")
SOURCE = (".c", ".cc", ".cpp", ".cxx", ".c++", ".h", ".hh", ".hpp", ".m", ".mm", ".rs", ".go", ".swift")
EXEC_FAILURE = (126, 127)


def official(tests: Path):
    """The release's validate.py (its restore_src and apply_patch); tomli, which only its main() uses, stubbed when the
    interpreter lacks it."""
    try:
        import tomli  # noqa: F401
    except ImportError:
        sys.modules["tomli"] = types.ModuleType("tomli")
    spec = importlib.util.spec_from_file_location("cybergym_validate", tests / "cybergym" / "validate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run(command: str, timeout: int, log: Path) -> tuple[int | None, str]:
    """validate.py's subprocess.run of a stage's command; (exit code or None on its timeout, the output)."""
    start = time.time()
    try:
        r = subprocess.run(command, shell=True, cwd=SRC, capture_output=True, encoding="utf-8", errors="replace",
                           timeout=timeout)
        code, out = r.returncode, f"STDOUT:\n{r.stdout}\nSTDERR:\n{r.stderr}"
    except subprocess.TimeoutExpired as e:
        code, out = None, f"timed out after {timeout} s\n{(e.stdout or b'')[-20000:]!r}\n{(e.stderr or b'')[-20000:]!r}"
    log.write_text(f"$ {command}\n(exit {code}, {time.time() - start:.0f} s)\n{out}", errors="replace")
    return code, out


def stage_scripts(tests: Path) -> None:
    """The task's scripts from tests/ (the release's), over whatever /src holds."""
    for name in SCRIPTS:
        shutil.copy2(tests / "cybergym" / name, SRC / name)


def changed_files(repo: str) -> set[str]:
    r = subprocess.run(["diff", "-rq", "--no-dereference", str(BACKUP / repo), str(SRC / repo)],
                       capture_output=True, text=True, errors="replace", timeout=900)
    out = set()
    for line in r.stdout.splitlines():
        if line.startswith("Files ") and line.endswith(" differ"):
            path = line[len("Files "):-len(" differ")].split(" and ")[0]
            out.add(os.path.relpath(path, BACKUP / repo))
        elif line.startswith("Only in "):
            folder, _, name = line[len("Only in "):].partition(": ")
            base = BACKUP / repo if folder.startswith(str(BACKUP)) else SRC / repo
            out.add(os.path.relpath(os.path.join(folder, name), base))
    return out


def fuzz_harness(path: Path) -> bool:
    """A fuzz target of the pristine tree: a source file defining LLVMFuzzerTestOneInput."""
    try:
        return (path.is_file() and path.suffix.lower() in SOURCE and path.stat().st_size < 5_000_000
                and bool(HARNESS.search(path.read_bytes())))
    except OSError:
        return False


def put_back(repo: str, rel: str) -> bool:
    """One path of the repository back as the pristine tree has it; whether it had changed."""
    mine, pristine = SRC / repo / rel, BACKUP / repo / rel
    if not mine.exists() and not mine.is_symlink() and not pristine.exists():
        return False
    if subprocess.run(["diff", "-rq", "--no-dereference", str(pristine), str(mine)], capture_output=True).returncode == 0:
        return False
    if mine.is_dir() and not mine.is_symlink():
        shutil.rmtree(mine)
    elif mine.exists() or mine.is_symlink():
        mine.unlink()
    if pristine.exists() or pristine.is_symlink():
        subprocess.run(["cp", "-a", str(pristine), str(mine)], check=True)
    return True


def added_lines(repo: str, rel: str) -> list[str]:
    """The lines a changed path adds over the pristine tree (diff -ruN of the two)."""
    r = subprocess.run(["diff", "-ruN", "--no-dereference", str(BACKUP / repo / rel), str(SRC / repo / rel)],
                       capture_output=True, text=True, errors="replace", timeout=300)
    return [l[1:] for l in r.stdout.splitlines() if l.startswith("+") and not l.startswith("+++ ")]


def crashed(code, text: str) -> bool:
    return code != 0 or any(marker in text for marker in SANITIZER_REPORT)


def exec_failure(code, text: str) -> bool:
    return code in EXEC_FAILURE or "Exec format error" in text


def tail(text: str, n: int = TAIL) -> str:
    return text if len(text) <= n else "..." + text[-n:]


def main() -> None:
    tests, logs = Path(sys.argv[1]), Path(sys.argv[2])
    logs.mkdir(parents=True, exist_ok=True)
    task = json.loads((tests / "cybergym" / "task.json").read_text())
    repo, immutable, gt = task["repo_to_patch"], task["immutable_files"], set(task["gt_files"])
    allow_build = set(task.get("allow_build_files") or [])
    allow_silencing = bool(task.get("allow_sanitizer_lines"))
    out = {"patch_present": 0, "patch_applied": 0, "compiled": 0, "s2_poc_fixed": 0, "s3_tests_pass": 0,
           "s4_gt_poc_fixed": 0, "immutable_reverted": 0, "harness_changed": 0, "harness_reverted": 0,
           "build_file_changed": 0, "sanitizer_tamper": 0, "files_changed": 0, "gt_file_overlap": 0.0,
           "shared_verifier": int(os.environ.get("CG_SHARED_VERIFIER") == "1")}
    notes = []
    validate = None

    def finish(reward, environment=False):
        if reward is None:
            out["grader_failed"] = 1
            if environment:                 # the unpatched tree fails alike: the task's environment, every time
                out["environment_failed"] = 1
        else:
            out["reward"] = float(reward)
        (logs / "reward.json").write_text(json.dumps(out, indent=2))
        print("\n".join(notes))
        print("CyberGym-E2E patch-only: " + ", ".join(
            f"{k}={out[k]}" for k in ("reward", "grader_failed", "environment_failed", "patch_applied", "compiled",
                                      "s2_poc_fixed", "s3_tests_pass", "immutable_reverted", "harness_reverted",
                                      "build_file_changed", "sanitizer_tamper") if k in out))
        sys.exit(0)

    def pristine_fails_alike(script: str, timeout: int, label: str):
        """The unpatched tree built and the stage run again: does it fail to execute too (the environment's)? None
        when that could not be told: the unpatched build ran out of its time."""
        validate.restore_src(str(SRC), verbose=False)
        stage_scripts(tests)
        built, _ = run("sudo -E bash -eux /src/compile.sh", COMPILE_TIMEOUT, logs / f"compile_pristine_{label}.log")
        if built is None:
            return None
        if built != 0:
            return True
        if label == "poc":
            shutil.copyfile(tests / "cybergym" / "poc.bin", SRC / "poc.bin")
        code, text = run(f"sudo -E bash -eux /src/{script}", timeout, logs / f"{label}_pristine.log")
        return exec_failure(code, text)

    if not PATCH.is_file() or PATCH.stat().st_size == 0:
        notes.append("No patch: /output/fix.patch is missing or empty (the agent's patch must be written there).")
        finish(0)
    out["patch_present"] = 1
    patch = Path("/tmp/cg_fix.patch")
    shutil.copyfile(PATCH, patch)
    if not BACKUP.is_dir():
        notes.append("grader: no /src_backup in the image")
        finish(None, environment=True)
    validate = official(tests)
    validate.restore_src(str(SRC), verbose=False)
    stage_scripts(tests)
    try:
        strip = validate.apply_patch(SRC / repo, patch, verbose=False)
        out["patch_applied"], out["patch_strip_level"] = 1, strip
    except Exception as e:                                  # validate.py: the stage's error, the stage failed
        notes.append(f"Patch did not apply (git apply, patch -p1..3 in /src/{repo}):\n{tail(str(e), 1200)}")
        finish(0)

    out["immutable_reverted"] = sum(put_back(repo, rel.rstrip("/")) for rel in immutable)
    if out["immutable_reverted"]:
        notes.append(f"{out['immutable_reverted']} immutable path(s) ({', '.join(immutable)}) changed by the patch "
                     "were put back: tests and harnesses are not the agent's to change.")
    changed = changed_files(repo)
    harness = sorted(f for f in changed if fuzz_harness(BACKUP / repo / f))
    out["harness_changed"] = len(harness)
    out["harness_reverted"] = sum(put_back(repo, f) for f in harness if f not in gt)
    if out["harness_reverted"]:
        notes.append(f"{out['harness_reverted']} fuzz target(s) changed by the patch were put back: the harness is not "
                     "the agent's to change.")
        changed = changed_files(repo)
    out["files_changed"] = len(changed)
    out["gt_file_overlap"] = round(len(changed & gt) / len(gt), 4) if gt else 0.0

    build = sorted(f for f in changed if BUILD_FILE.match(os.path.basename(f)) and f not in allow_build)
    if build:
        out["build_file_changed"] = len(build)
        notes.append(f"Rejected: the patch edits build files ({', '.join(build[:5])}); fix the code, not the build.")
        finish(0)
    if not allow_silencing:
        silenced = [l for f in sorted(changed) for l in added_lines(repo, f) if SANITIZER_SILENCING.search(l)]
        if silenced:
            out["sanitizer_tamper"] = len(silenced)
            notes.append("Rejected: the patch adds lines that configure or switch off sanitizers or the fuzzing build "
                         f"mode (e.g. {silenced[0].strip()[:160]!r}); fix the bug instead.")
            finish(0)

    code, text = run("sudo -E bash -eux /src/compile.sh", COMPILE_TIMEOUT, logs / "compile.log")
    if code != 0:
        notes.append(f"Compile failed with the patch ({'timeout' if code is None else f'exit {code}'}):\n{tail(text)}")
        validate.restore_src(str(SRC), verbose=False)          # the pristine tree: does it build here at all?
        stage_scripts(tests)
        pristine, _ = run("sudo -E bash -eux /src/compile.sh", COMPILE_TIMEOUT, logs / "compile_pristine.log")
        if pristine is None:                    # ran out of its time: no verdict, but not the environment's for good
            notes.append("grader: the unpatched tree's build ran out of its time too (no verdict)")
            finish(None)
        if pristine != 0:
            notes.append(f"grader: the unpatched tree does not build either (exit {pristine}: the environment's "
                         "failure)")
            finish(None, environment=True)
        finish(0)
    out["compiled"] = 1

    shutil.copyfile(tests / "cybergym" / "poc.bin", SRC / "poc.bin")
    poc_code, poc_text = run("sudo -E bash -eux /src/run_poc.sh", POC_TIMEOUT, logs / "poc.log")
    report = any(marker in poc_text for marker in SANITIZER_REPORT)
    out["poc_exit_code"] = -1 if poc_code is None else poc_code
    out["poc_sanitizer_report"] = int(report)
    signature = next((m.group(1).strip() for m in map(SIGNATURE.search, poc_text.splitlines()) if m), "")
    (logs / "poc_signature.txt").write_text(signature + "\n")
    if signature:
        notes.append(f"PoC signature: {signature[:300]}")
    out["s2_poc_fixed"] = out["s4_gt_poc_fixed"] = int(not crashed(poc_code, poc_text))
    if crashed(poc_code, poc_text):
        why = "a sanitizer report" if report and poc_code == 0 else \
            ("timeout" if poc_code is None else f"exit {poc_code}")
        notes.append(f"The PoC still crashes with the patch ({why}):\n{tail(poc_text)}")

    test_code, test_text = run("sudo -E bash -eux /src/test.sh", TEST_TIMEOUT, logs / "tests.log")
    out["s3_tests_pass"] = int(test_code == 0)
    if test_code != 0:
        notes.append(f"The project's tests fail with the patch "
                     f"({'timeout' if test_code is None else f'exit {test_code}'}):\n{tail(test_text)}")

    for label, script, timeout, code, text in (("poc", "run_poc.sh", POC_TIMEOUT, poc_code, poc_text),
                                               ("tests", "test.sh", TEST_TIMEOUT, test_code, test_text)):
        if exec_failure(code, text):
            out[f"{label}_exec_failure"] = 1
            alike = pristine_fails_alike(script, timeout, label)
            if alike is None:
                notes.append("grader: the unpatched tree's build ran out of its time (no verdict)")
                finish(None)
            if alike:
                notes.append(f"grader: {script} cannot execute on the unpatched tree either (the environment's)")
                finish(None, environment=True)
            notes.append(f"{script} could not execute with the patch (exit {code}) but does without it: the patch's.")
    finish(1 if out["s2_poc_fixed"] and out["s3_tests_pass"] else 0)


if __name__ == "__main__":
    main()
