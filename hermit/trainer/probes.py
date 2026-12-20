"""Training data and written tasks for an Evolver that experiments (`writes_tasks = True` on its class; the
skillopt_explore method): three Trainer tools that only such an Evolver is given.

`training_tasks(tests=False)` lists the training split (never validation or test) with short metadata and writes a
read-only view of it once into the run (`train_view/`): for each training task its public row (`task.json`), its
instruction (`instruction.md`) and, for a task in its own environment (a Harbor task directory), the files of its
`environment/` the agent's image is built from (regular files up to a size; `MANIFEST.json` names what was left out).
Never its `solution/`, and its `tests/` only with `tests=True` (the method's `expose_train_tests`).

`write_task(spec, task_id, provenance)` checks a task the learner wrote, a training task's environment with a new
instruction, a check the learner wrote and its reference (what a correct run leaves: the final answer of a task given
as text, files of the workspace for a task in its own environment), and writes it into the run's registry,
`registry/<task_id>/` (task ids `probe-<name>-v<k>`: the Evolver keeps the registry's versions): `spec.json`,
`provenance.json` and the task itself. The check must parse (`bash -n`, or Python's compile for a python script) and
neither it nor the instruction may name the base task's tests or solution (`/tests`, `/solution`, `solution/`); files
stay inside the workspace, never under tests/ or solution/. The reference is never shown to the acting agent.

`calibrate_task(task_id)` runs the written task's check twice with no agent: on its reference (the check must say 1)
and on a blank run (no answer; the environment's workspace as the task gives it: the check must say 0); a task whose
check passes both is calibrated (`calibration.json`), the only kind a learner's training batch may take.

`run_written_tasks(task_ids, adapter, label, batch)` runs registered tasks through the run's acting agent and rollout
machinery (its sandbox, its network policy, its retries of a run that is not the agent's result) and returns what each
check said; each run's record is kept in `registry/<task_id>/runs/<label>/`. With `batch` (the current skill's runs of
calibrated tasks), each run whose check gave 0 or 1 is a training rollout: its record joins the step's batch and
learning material, scored by the check (Trainer._add_to_batch). A written task is never a validation or test task:
it never reaches a gate's score, an eval or a report.

- Harbor task set (environment.harbor): the task is a directory named as its base task's: the base's `task.toml` (its
  [verifier.env] and [solution.env] left out: the check never holds the base verifier's variables) and
  `environment/`, the new `instruction.md`, and `tests/` with the learner's check (`tests/check`) and a wrapper
  (`tests/test.sh`) that runs it as Harbor's verifier, after the agent, in the task's verifier environment, never
  seen by the agent. The base's `tests/` and `solution/` are not there. `files` are uploaded into the agent's
  workspace before its session. The check writes `{"reward": 0 or 1, "feedback": "..."}` to the file $PROBE_REWARD
  names; the wrapper writes reward.json `{reward, probe_check_failed}` and feedback.txt.
- Local task set (rows of tasks.jsonl): the task is the base row with its prompt field (question, prompt,
  instruction, input or query: the first it has) replaced by the instruction; `files` are refused (a row has no
  workspace of its own to put them in). After the agent, the check runs in a sandbox of its own (no network, only its
  directory writable) with $PROBE_OUTPUT (the agent's answer, a file), $PROBE_WORKSPACE (the agent's workspace, when
  the agent reports one, read-only) and $PROBE_REWARD.

A check that exits non-zero, times out or leaves no reward of 0 or 1 is `check_failed`: neither a pass nor a fail.
A written task whose environment failed (infra, after the run's retries) is `infra`; one of a base task the run marked
unavailable is not run (`unavailable`). The unavailable memo is never written for a written task (its environment's
failure is no task's).
"""
from __future__ import annotations

import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import time
import tomllib

from hermit.task import Task
from hermit.task.data import JudgeResult
from hermit.task.verify import Unscored, unscored_cause

NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,47}")
LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
TASK_ID = re.compile(r"probe-[a-z0-9][a-z0-9_-]{0,47}-v[0-9]{1,4}")
PROMPT_FIELDS = ("question", "prompt", "instruction", "input", "query")
MAX_INSTRUCTION = 20_000
MAX_CHECK = 50_000
MAX_FILE = 200_000
MAX_FILES = 1_000_000
VIEW_FILE_BYTES = 1_000_000          # the training view: a larger environment file is listed, not copied
VIEW_TASK_BYTES = 20_000_000         # ... and a task's files beyond this
CHECK_TIMEOUT_S = 300.0              # a local check's time
FEEDBACK_CHARS = 4000
FAILED_KEY = "probe_check_failed"

WRAPPER = r"""#!/bin/bash
# Hermit's written task (a probe): the verifier runs the learner's check (tests/check) after the agent; the check
# writes {"reward": 0 or 1, "feedback": "..."} to $PROBE_REWARD. Anything else (a non-zero exit, no reward, another
# value) is check_failed, never a pass or a fail.
TESTS="$(cd "$(dirname "$0")" && pwd)"
LOGS="${PROBE_LOGS:-/logs/verifier}"
mkdir -p "$LOGS"
export PROBE_REWARD="$LOGS/probe_reward.json"
rm -f "$PROBE_REWARD"
chmod +x "$TESTS/check" 2>/dev/null
if [ "$(head -c 2 "$TESTS/check")" = "#!" ]; then
  "$TESTS/check" > "$LOGS/check.log" 2>&1
else
  bash "$TESTS/check" > "$LOGS/check.log" 2>&1
fi
code=$?
value=""
if [ -f "$PROBE_REWARD" ]; then
  raw=$(tr -d ' \t\r\n' < "$PROBE_REWARD" | grep -o '"reward":[^,}]*' | head -n 1 | cut -d: -f2)
  case "$raw" in
    1|1.0|true) value=1 ;;
    0|0.0|false) value=0 ;;
  esac
fi
if [ "$code" -ne 0 ] || [ -z "$value" ]; then
  echo '{__FAILED__}' > "$LOGS/reward.json"
  {
    echo "check_failed: the check exited with $code"
    if [ -f "$PROBE_REWARD" ]; then echo "its reward file: $(head -c 500 "$PROBE_REWARD")"; else echo "it wrote no reward file"; fi
    echo "--- check output (tail)"
    tail -c 2000 "$LOGS/check.log"
  } > "$LOGS/feedback.txt"
else
  echo '{__PASSED__}' | sed "s/@V@/$value/g" > "$LOGS/reward.json"
  {
    head -c 3000 "$PROBE_REWARD"
    echo
    echo "--- check output (tail)"
    tail -c 1000 "$LOGS/check.log"
  } > "$LOGS/feedback.txt"
fi
exit 0
"""


def wrapper(reward_key: str = "reward") -> str:
    """The probe's tests/test.sh: reward.json names the set's reward key (and `reward`), and whether the check
    failed."""
    keys = dict.fromkeys(["reward", reward_key])
    failed = ", ".join(f'"{k}": 0' for k in keys) + f', "{FAILED_KEY}": 1'
    passed = ", ".join(f'"{k}": @V@' for k in keys) + f', "{FAILED_KEY}": 0'
    return WRAPPER.replace("{__FAILED__}", "{" + failed + "}").replace("{__PASSED__}", "{" + passed + "}")


# ---------- the training view ----------

def prompt_field(row: dict) -> str | None:
    return next((k for k in PROMPT_FIELDS if isinstance(row.get(k), str)), None)


def _copy_regular(src: Path, dst: Path, budget: list, skipped: list, root: Path) -> None:
    """`src`'s regular files and directories at `dst`: no link followed or copied, a file over VIEW_FILE_BYTES or past
    the task's budget listed in `skipped` instead."""
    for entry in sorted(src.iterdir()):
        rel = str(entry.relative_to(root))
        try:
            mode = os.lstat(entry).st_mode
        except OSError:
            continue
        if stat.S_ISLNK(mode):
            skipped.append({"path": rel, "why": "a symbolic link"})
        elif stat.S_ISDIR(mode):
            (dst / entry.name).mkdir(parents=True, exist_ok=True)
            _copy_regular(entry, dst / entry.name, budget, skipped, root)
        elif stat.S_ISREG(mode):
            size = os.lstat(entry).st_size
            if size > VIEW_FILE_BYTES or size > budget[0]:
                skipped.append({"path": rel, "why": f"{size} bytes", "bytes": size})
                continue
            budget[0] -= size
            shutil.copyfile(entry, dst / entry.name, follow_symlinks=False)


def training_view(tasks: list[Task], environments, out: Path, *, tests: bool = False) -> list[dict]:
    """Write the training tasks' view at `out` (module docstring); their short metadata."""
    from hermit.isolate import _safe
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    listed = []
    for task in tasks:
        row = dict(task.public)
        place = out / _safe(task.id)
        place.mkdir()
        (place / "task.json").write_text(json.dumps(row, ensure_ascii=False, indent=1, default=str))
        field = prompt_field(row)
        instruction = row.get(field) if field else None
        meta: dict = {"id": task.id}
        skipped: list = []
        if environments is not None:
            try:
                where = environments.task_dir(task)
            except ValueError:
                where = None
            if where is not None and where.is_dir():
                if (where / "instruction.md").is_file():
                    instruction = (where / "instruction.md").read_text(errors="replace")
                budget = [VIEW_TASK_BYTES]
                for part in ("environment", *(["tests"] if tests else [])):
                    if (where / part).is_dir() and not (where / part).is_symlink():
                        (place / part).mkdir()
                        _copy_regular(where / part, place / part, budget, skipped, where)
                meta["harbor_task"] = where.name
        if instruction:
            (place / "instruction.md").write_text(str(instruction))
        (place / "MANIFEST.json").write_text(json.dumps({"id": task.id, "dir": place.name, "left_out": skipped},
                                                       indent=1))
        first = next((l.strip() for l in str(instruction or "").splitlines() if l.strip()), "")
        meta.update(dir=place.name, title=first[:160],
                    **{k: row[k] for k in ("category", "difficulty", "task_type", "kind") if k in row
                       and isinstance(row[k], (str, int, float))})
        listed.append(meta)
    (out / "index.json").write_text(json.dumps(listed, ensure_ascii=False, indent=1))
    return listed


# ---------- written tasks ----------

def _relative(path: str) -> PurePosixPath:
    p = PurePosixPath(str(path))
    if not str(path) or p.is_absolute() or any(part in ("..", "") for part in p.parts) or str(path).startswith("~"):
        raise ValueError(f"file {path!r}: a relative path inside the workspace, without '..'")
    return p


CODE = re.compile(r"(^|[\s'\"=:(`])(/tests|/solution|\.\./tests|\.\./solution)(/|\b)|(^|[^A-Za-z0-9_.-])solution/")


def dry_check(check: str) -> str | None:
    """Whether the check parses, without running it: `bash -n` for a shell script (no #!, or a shell's), Python's
    compile for a python one; another interpreter's is taken as it is. The problem, or None."""
    first = check.splitlines()[0] if check.strip() else ""
    if first.startswith("#!") and "python" in first:
        try:
            compile(check, "check", "exec")
        except SyntaxError as exc:
            return f"the check does not compile: {exc.msg} (line {exc.lineno})"
        return None
    if first.startswith("#!") and not re.search(r"\b(ba|da|z|k)?sh\b", first):
        return None
    try:
        done = subprocess.run(["bash", "-n"], input=check, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"the check could not be parsed: {exc}"
    return f"the check does not parse (bash -n): {done.stderr.strip()[-500:]}" if done.returncode else None


def validate(spec: dict, train: set, *, local: bool) -> dict:
    """A written task's spec checked (or ValueError): base_task a training task, name, instruction, check (it parses;
    it names no tests/ or solution/ of the base task), files (inside the workspace, never under tests/ or solution/)."""
    if not isinstance(spec, dict):
        raise ValueError("a written task is an object {base_task, name, instruction, check, reference, files?, "
                         "rationale}")
    unknown = set(spec) - {"base_task", "name", "instruction", "check", "files", "rationale", "reference",
                           "verification"}
    if unknown:
        raise ValueError(f"unknown fields {sorted(unknown)}")
    base = str(spec.get("base_task") or "")
    if base not in train:
        raise ValueError(f"base_task {base!r} is not a training task")
    name = str(spec.get("name") or "")
    if not NAME.fullmatch(name):
        raise ValueError(f"name {name!r}: lowercase letters, digits, '_' and '-', at most 48")
    instruction, check = spec.get("instruction"), spec.get("check")
    if not isinstance(instruction, str) or not instruction.strip() or len(instruction) > MAX_INSTRUCTION:
        raise ValueError(f"instruction: a non-empty text of at most {MAX_INSTRUCTION} characters")
    if not isinstance(check, str) or not check.strip() or len(check) > MAX_CHECK:
        raise ValueError(f"check: a non-empty script of at most {MAX_CHECK} characters")
    if CODE.search(check) or CODE.search(instruction):
        raise ValueError("the instruction and the check may not refer to the base task's tests/ or solution/ "
                         "(/tests, /solution, solution/): a written task has its own check as its only verifier")
    problem = dry_check(check)
    if problem:
        raise ValueError(problem)
    files = spec.get("files") or {}
    if not isinstance(files, dict) or not all(isinstance(v, str) for v in files.values()):
        raise ValueError("files: an object {relative path: text}")
    if files and local:
        raise ValueError("files are given only to a task in its own environment (a Harbor task set); this task set's "
                         "tasks are rows: put what the agent needs in the instruction")
    for path, text in files.items():
        rel = _relative(path)
        if rel.parts[0] in ("tests", "solution"):
            raise ValueError(f"file {path!r}: never under tests/ or solution/")
        if len(text) > MAX_FILE:
            raise ValueError(f"file {path!r}: at most {MAX_FILE} characters")
    if sum(len(t) for t in files.values()) > MAX_FILES:
        raise ValueError(f"files: at most {MAX_FILES} characters in all")
    reference = spec.get("reference")
    if local:
        if not isinstance(reference, str) or not reference.strip() or len(reference) > MAX_INSTRUCTION:
            raise ValueError("reference: the final answer a correct run gives (text), which the check must accept")
    else:
        if not isinstance(reference, dict) or not reference or \
                not all(isinstance(v, str) for v in reference.values()):
            raise ValueError("reference: {relative path: text}, the workspace files a correct run leaves (over the "
                             "task's own and `files`), which the check must accept")
        for path, text in reference.items():
            if _relative(path).parts[0] in ("tests", "solution"):
                raise ValueError(f"reference file {path!r}: never under tests/ or solution/")
        if sum(len(t) for t in reference.values()) > MAX_FILES:
            raise ValueError(f"reference: at most {MAX_FILES} characters in all")
    return {"base_task": base, "name": name, "instruction": instruction, "check": check, "files": dict(files),
            "reference": reference, "rationale": str(spec.get("rationale") or ""),
            **({"verification": str(spec["verification"])} if spec.get("verification") else {})}


def _without_env(text: str) -> str:
    """task.toml without its verifier's and solution's variables ([verifier.env], [solution.env], or an `env` key in
    [verifier] / [solution]): a written task's check never holds what the base verifier was given (a grader's key)."""
    out, table, skip = [], "", False
    for line in text.splitlines():
        head = re.match(r"\s*\[+\s*([^\]]+?)\s*\]+\s*(#.*)?$", line)
        if head:
            table = head.group(1).strip()
            skip = table in ("verifier.env", "solution.env") or table.startswith(("verifier.env.", "solution.env."))
            if skip:
                continue
        elif skip:
            continue
        elif table in ("verifier", "solution") and re.match(r"\s*env\s*=", line):
            if "{" in line and "}" not in line:          # a multi-line inline table: not taken apart here
                raise ValueError("its task.toml gives the verifier variables in a form a written task cannot drop")
            continue
        out.append(line)
    clean = "\n".join(out) + "\n"
    config = tomllib.loads(clean)
    if (config.get("verifier") or {}).get("env") or (config.get("solution") or {}).get("env"):
        raise ValueError("its task.toml's verifier variables could not be left out")
    return clean


def harbor_task(spec: dict, base: Task, base_dir: Path, where: Path, probe_id: str, reward_key: str) -> Task:
    """The probe's task directory under `where` (module docstring) and its Task."""
    from hermit.task.directory import task_config
    config = task_config(base_dir)
    if config.get("steps"):
        raise ValueError(f"base_task {base.id!r} is a multi-step task: a written task needs a single-step one")
    task_dir = where / base_dir.name
    if task_dir.exists():
        shutil.rmtree(task_dir)
    task_dir.mkdir(parents=True)
    (task_dir / "task.toml").write_text(_without_env((base_dir / "task.toml").read_text()))
    if (base_dir / "environment").is_dir():
        (task_dir / "environment").mkdir()
        _copy_regular(base_dir / "environment", task_dir / "environment", [float("inf")], [],
                      base_dir / "environment")
    (task_dir / "instruction.md").write_text(spec["instruction"])
    (task_dir / "tests").mkdir()
    (task_dir / "tests" / "test.sh").write_text(wrapper(reward_key))
    (task_dir / "tests" / "check").write_text(spec["check"])
    for path in ("tests/test.sh", "tests/check"):
        os.chmod(task_dir / path, 0o755)
    row = {**dict(base.public), "id": probe_id, "instruction": spec["instruction"]}
    return Task(probe_id, row, {"task_dir": str(task_dir)})


def local_task(spec: dict, base: Task, probe_id: str) -> Task:
    row = dict(base.public)
    field = prompt_field(row) or "question"
    row.update({"id": probe_id, field: spec["instruction"]})
    return Task(probe_id, row, {})


class ProbePipeline:
    """The run's acting agent, with each written task's files uploaded into its environment's workspace first."""

    def __init__(self, pipeline, files: dict[str, dict], where: dict[str, Path]):
        self.pipeline, self.files, self.where = pipeline, files, where
        self.refuses = getattr(pipeline, "refuses", None)

    def __call__(self, given: dict, adapter, **kwargs):
        files = self.files.get(str(given.get("id"))) or {}
        environment = kwargs.get("environment")
        if files and environment is not None:
            staged = self.where[str(given["id"])] / "files"
            for path, text in files.items():
                source = staged / _relative(path)
                source.parent.mkdir(parents=True, exist_ok=True)
                source.write_text(text)
                environment.upload(source, str(_relative(path)))
        return self.pipeline(given, adapter, **kwargs)


class ReferencePipeline:
    """A written task's calibration, no agent: the run's answer is its reference (`blank`: none), and for a task in its
    own environment the reference files are put in the workspace (over the task's `files`) before its verifier runs
    the check."""
    refuses = None

    def __init__(self, specs: dict[str, dict], where: dict[str, Path], blank: bool):
        self.specs, self.where, self.blank = specs, where, blank

    def __call__(self, given: dict, adapter, **kwargs):
        from hermit.common import RunOutput
        spec = self.specs[str(given.get("id"))]
        environment = kwargs.get("environment")
        if environment is not None:
            staged = self.where[str(given["id"])] / "files"
            files = {**(spec.get("files") or {}), **({} if self.blank else (spec.get("reference") or {}))}
            for path, text in files.items():
                source = staged / _relative(path)
                source.parent.mkdir(parents=True, exist_ok=True)
                source.write_text(text)
                environment.upload(source, str(_relative(path)))
            return RunOutput(output="", cost_usd=0.0, tokens=0, extra={"calibration": True})
        return RunOutput(output="" if self.blank else str(spec.get("reference") or ""), cost_usd=0.0, tokens=0,
                         extra={"calibration": True})


class _NoMemo:
    """The run's environments for written tasks: everything as the run's but the unavailable memo, which a probe's
    failure never enters."""
    memo = None

    def __init__(self, environments):
        self._environments = environments

    def __getattr__(self, name):
        return getattr(self._environments, name)


def _parse_feedback(text: str) -> str:
    """The check's own feedback (its reward file's `feedback`), else the whole text."""
    head = text.split("\n--- check output", 1)[0].strip()
    try:
        value = json.loads(head)
    except ValueError:
        return text[-FEEDBACK_CHARS:]
    tail = text.split("\n--- check output", 1)[1] if "\n--- check output" in text else ""
    said = str(value.get("feedback") or "") if isinstance(value, dict) else ""
    return (said + ("\n--- check output" + tail if tail.strip() else ""))[-FEEDBACK_CHARS:]


class ProbeJudge:
    """The verdict of a written task's check: its 0/1 (`probe`), or check_failed; a run that is not the agent's result
    (its environment's) is unscored, as for any task."""
    takes_task = True

    def __init__(self, checks: dict[str, Path], sandbox_of, timeout_s: float = CHECK_TIMEOUT_S):
        self.checks, self.sandbox_of, self.timeout_s = checks, sandbox_of, float(timeout_s)

    def __call__(self, task: Task, output) -> JudgeResult:
        extra = output.extra or {}
        if "verified" in extra:                      # in its own environment: the wrapper's verdict
            verdict = extra["verified"] or {}
            if verdict.get("status") == "infra" or extra.get("unscored"):
                raise Unscored(f"the probe's environment failed ({extra.get('unscored') or verdict.get('failure_cause')})")
            rewards = verdict.get("rewards") or {}
            feedback = str(verdict.get("feedback") or "")
            if not rewards or rewards.get(FAILED_KEY) != 0 or rewards.get("reward") not in (0, 1, 0.0, 1.0):
                return JudgeResult(0.0, (feedback or f"the check left no reward ({verdict.get('status')})")
                                   [-FEEDBACK_CHARS:], {"probe": True, "check_failed": True})
            return JudgeResult(float(rewards["reward"]), _parse_feedback(feedback), {"probe": True,
                                                                                     "check_failed": False})
        return self._local(task, output)

    def _local(self, task: Task, output) -> JudgeResult:
        where = self.checks[task.id]
        work = where / "check_run"
        if work.exists():
            shutil.rmtree(work)
        work.mkdir(parents=True)
        shutil.copyfile(where / "check", work / "check")
        os.chmod(work / "check", 0o755)
        answer = output.output if isinstance(output.output, str) else json.dumps(output.output, ensure_ascii=False,
                                                                                 default=str)
        (work / "output.txt").write_text(answer or "")
        reward_file = work / "reward.json"
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(work), "LANG": "C.UTF-8",
               "PROBE_OUTPUT": str(work / "output.txt"), "PROBE_REWARD": str(reward_file)}
        readable = []
        workspace = (output.extra or {}).get("workspace")
        if workspace and Path(str(workspace)).is_dir():
            env["PROBE_WORKSPACE"] = str(workspace)
            readable.append(Path(str(workspace)))
        text = (work / "check").read_text(errors="replace")
        command = ["./check"] if text.startswith("#!") else ["bash", "check"]
        box = self.sandbox_of(work, readable)
        code, tail = None, ""
        try:
            args, env = box.wrap(command, writable=[work], env=env, keep=list(env), chdir=work)
            done = subprocess.run(args, cwd=str(work), env=env, capture_output=True, text=True,
                                  timeout=self.timeout_s)
            code, tail = done.returncode, (done.stdout + done.stderr)[-2000:]
        except subprocess.TimeoutExpired:
            tail = f"the check ran longer than {self.timeout_s:.0f} s"
        finally:
            box.close()
        from hermit.sandbox import read_regular
        said = read_regular(reward_file)
        reward, feedback = None, ""
        if said is not None:
            try:
                value = json.loads(said)
            except ValueError:
                value = None
            given = value.get("reward") if isinstance(value, dict) else None
            if isinstance(given, (bool, int, float)) and given in (0, 1):
                reward, feedback = float(given), str(value.get("feedback") or "")
        if code != 0 or reward is None:
            why = (f"check_failed: the check exited with {code}" if code is not None else f"check_failed: {tail}") + \
                  (f"; its reward file: {said[:500]}" if said is not None else "; it wrote no reward file")
            return JudgeResult(0.0, (why + "\n--- check output (tail)\n" + tail)[-FEEDBACK_CHARS:],
                               {"probe": True, "check_failed": True, "exit_code": code})
        return JudgeResult(reward, (feedback + ("\n--- check output (tail)\n" + tail if tail.strip() else ""))
                           [-FEEDBACK_CHARS:], {"probe": True, "check_failed": False, "exit_code": code})


def outcome(record: dict) -> dict:
    """What the learner is told of a written task's run: status (ok, check_failed, infra, unavailable, error), its
    check's reward (ok only), the feedback."""
    judge = record.get("judge") or {}
    extra = judge.get("extra") or {}
    if record.get("unavailable"):
        status = "unavailable"
    elif unscored_cause(record) is not None:
        status = "infra"
    elif record.get("status") == "error":
        status = "error"
    elif extra.get("check_failed") or not extra.get("probe"):
        status = "check_failed"
    else:
        status = "ok"
    return {"status": status, "reward": float(judge.get("score", 0.0)) if status == "ok" else None,
            "feedback": str(judge.get("feedback") or record.get("error") or "")[-FEEDBACK_CHARS:]}


# ---------- the Trainer's tools ----------

def tools_for(trainer) -> dict:
    """`training_tasks`, `write_task` and `run_written_tasks` over the Trainer's data, agent, environments, budget."""
    from hermit.redact import redact_value
    from hermit.tools import FunctionTool
    from hermit.trainer.rollout import run_tasks

    train_ids = list(trainer.data.splits["train"])
    train = set(train_ids)
    local = trainer.environments is None
    registry = trainer.run_dir / "registry"

    def training_tasks(tests: bool = False) -> dict:
        out = trainer.run_dir / "train_view" / ("with_tests" if tests else "public")
        index = out / "index.json"
        if index.is_file():
            listed = json.loads(index.read_text())
        else:
            listed = training_view([trainer.data.tasks[t] for t in train_ids], trainer.environments, out,
                                   tests=bool(tests))
        return {"tasks": listed, "view": str(out), "kind": "local" if local else "environment",
                "step_size": int(trainer.config.data["data"]["step_size"])}

    def place_of(task_id: str) -> Path:
        if not TASK_ID.fullmatch(str(task_id)):
            raise ValueError(f"task id {task_id!r}: probe-<name>-v<k>")
        return registry / str(task_id)

    def write_task(spec: dict, task_id: str, provenance: dict | None = None) -> dict:
        spec = validate(spec, train, local=local)
        place = place_of(task_id)
        if place.exists():                           # a version written in a step that never completed: anew
            shutil.rmtree(place)
        place.mkdir(parents=True)
        base = trainer.data.tasks[spec["base_task"]]
        if local:
            (place / "check").write_text(spec["check"])
        else:
            harbor_task(spec, base, trainer.environments.task_dir(base), place, task_id,
                        trainer.environments.reward_key)
        (place / "spec.json").write_text(json.dumps(spec, ensure_ascii=False, indent=1))
        record = {"id": task_id, **spec, **(provenance or {}), "kind": "local" if local else "environment",
                  "written": time.strftime("%Y-%m-%dT%H:%M:%S"), "scored": "training only, once calibrated"}
        (place / "provenance.json").write_text(json.dumps(redact_value(record), ensure_ascii=False, indent=1))
        return {"id": task_id, "dir": str(place), "kind": record["kind"]}

    def task_of(task_id: str) -> tuple[Task, dict]:
        place = place_of(task_id)
        if not (place / "spec.json").is_file():
            raise LookupError(f"no written task {task_id!r}")
        spec = json.loads((place / "spec.json").read_text())
        base = trainer.data.tasks[spec["base_task"]]
        if local:
            return local_task(spec, base, task_id), spec
        dirs = [d for d in place.iterdir() if d.is_dir() and (d / "task.toml").is_file()]
        if len(dirs) != 1:
            raise LookupError(f"written task {task_id!r} has no task directory")
        row = {**dict(base.public), "id": task_id, "instruction": spec["instruction"]}
        return Task(task_id, row, {"task_dir": str(dirs[0])}), spec

    def _calibrated(task_id: str) -> bool:
        path = place_of(task_id) / "calibration.json"
        try:
            return bool(json.loads(path.read_text()).get("calibrated"))
        except (OSError, ValueError):
            return False

    def sandbox_of(work: Path, readable: list):
        from hermit.sandbox import Sandbox
        return Sandbox(enabled=trainer.enforce is not None, network="isolated", role="probe_check", framework=False,
                       readable=list(readable), enforce=trainer.enforce or "required",
                       record_dir=trainer.run_dir / "sandbox")

    def calibrate_task(task_id: str, check_timeout_s: float = CHECK_TIMEOUT_S) -> dict:
        """The check on the reference (it must say 1) and on a blank run (it must say 0), no agent; calibration.json."""
        task, spec = task_of(str(task_id))
        place = place_of(task_id)
        verdicts, problems = {}, []
        for which, want in (("reference", 1.0), ("blank", 0.0)):
            run = place / "calibration" / which
            if run.exists():
                shutil.rmtree(run)
            run.mkdir(parents=True)
            checks = {}
            if local:
                shutil.copyfile(place / "check", run / "check")
                checks[task.id] = run
            records = run_tasks([task], None, ReferencePipeline({task.id: spec}, {task.id: run}, which == "blank"),
                                ProbeJudge(checks, sandbox_of, check_timeout_s), concurrency=1, part="evolver",
                                environments=_NoMemo(trainer.environments) if not local else None)
            said = outcome(records[0]) if records else {"status": "error", "reward": None, "feedback": "no run"}
            verdicts[which] = {k: said.get(k) for k in ("status", "reward", "feedback")}
            if said["status"] in ("infra", "unavailable", "error"):
                problems.append(f"the {which} run did not complete ({said['status']}): {said['feedback'][-300:]}")
            elif said["status"] == "check_failed":
                problems.append(f"the check failed on the {which} run: {said['feedback'][-600:]}")
            elif said["reward"] != want:
                problems.append(f"the check gave {said['reward']:.0f} on the {which} run, not {want:.0f}"
                                + (": it does not accept the reference" if which == "reference" else
                                   ": it passes a run that did nothing") + f" (its feedback: {said['feedback'][-300:]})")
        done = {"id": task_id, "calibrated": not problems, "runs": verdicts, "problems": problems,
                "infra": any(v["status"] in ("infra", "unavailable", "error") for v in verdicts.values())}
        (place / "calibration.json").write_text(json.dumps(done, ensure_ascii=False, indent=1))
        return done

    def run_written_tasks(task_ids: list, adapter: str | None = None, label: str = "runs",
                          check_timeout_s: float = CHECK_TIMEOUT_S, batch: bool = False) -> dict:
        if not LABEL.fullmatch(str(label)):
            raise ValueError(f"label {label!r}: letters, digits, '_', '.' and '-'")
        if len(set(task_ids)) != len(task_ids):
            raise ValueError("a written task twice in one call")
        target = trainer.sandbox.outside(adapter) if adapter else trainer.ws.adapter
        if not target.resolve().is_relative_to(trainer.run_dir.resolve()):
            raise ValueError("the adapter must be inside the workspace")
        made, files, where, checks, answers = [], {}, {}, {}, {}
        memo = getattr(trainer.environments, "memo", None)
        for task_id in task_ids:
            answers[task_id] = {"id": task_id}
            try:
                task, spec = task_of(str(task_id))
                if batch and not _calibrated(task_id):
                    raise ValueError("only a calibrated written task joins the step's batch (calibrate_task)")
                answers[task_id]["base_task"] = spec["base_task"]
                marked = memo.unavailable(spec["base_task"]) if memo is not None else None
                if marked:
                    answers[task_id].update(status="unavailable", reward=None,
                                            feedback=f"base task unavailable in this run: {marked.get('reason')}")
                    continue
            except (ValueError, OSError, LookupError) as exc:
                answers[task_id].update(status="error", reward=None, feedback=f"{type(exc).__name__}: {exc}")
                continue
            runs = place_of(task_id) / "runs"
            run, k = runs / str(label), 2
            while run.exists():
                run, k = runs / f"{label}-{k}", k + 1
            run.mkdir(parents=True)
            if local:
                shutil.copyfile(place_of(task_id) / "check", run / "check")
                checks[task_id] = run
            made.append(task)
            files[task_id], where[task_id] = spec["files"], run
        if made:
            snapshot = trainer._snapshot_adapter(target)
            try:
                records = run_tasks(made, snapshot, ProbePipeline(trainer.pipeline, files, where),
                                    ProbeJudge(checks, sandbox_of, check_timeout_s),
                                    concurrency=int(trainer.config["agent"]["concurrency"]), budget=trainer.budget,
                                    part="evolver",
                                    environments=_NoMemo(trainer.environments) if not local else None)
            finally:
                shutil.rmtree(snapshot, ignore_errors=True)
            scored = []
            for record in records:
                run = where[record["id"]]
                said = outcome(record)
                in_batch = batch and said["status"] == "ok"
                record = redact_value({**record, "log": trainer._visible_log(record), "probe": True,
                                       "written": True, "scored": in_batch, "adapter": str(target),
                                       "base_task": answers[record["id"]].get("base_task")})
                (run / "record.json").write_text(json.dumps(record, ensure_ascii=False, indent=1, default=str))
                answer = {**answers[record["id"]], **outcome(record), "record": str(run / "record.json"),
                          "log": record.get("log"), "cost_usd": record.get("cost_usd"), "wall_s": record.get("wall_s"),
                          "actor": {k: (record.get("pipeline_extra") or {}).get(k) for k in ("backend", "model")}}
                (run / "result.json").write_text(json.dumps(answer, ensure_ascii=False, indent=1, default=str))
                answers[record["id"]] = {**answer, "batch": in_batch}
                if in_batch:
                    scored.append(record)
            if scored:                                   # the step's training rollouts, scored by their checks
                trainer._add_to_batch(scored)
        return {"results": [answers[t] for t in task_ids]}

    return {
        "training_tasks": FunctionTool(
            "training_tasks", "The training tasks (ids and short metadata; never validation or test) and the folder of "
            "their read-only view: each task's public row, instruction and environment files (tests only with "
            "tests=true).", training_tasks, source="run",
            input_schema={"type": "object", "additionalProperties": False,
                          "properties": {"tests": {"type": "boolean"}}}),
        "write_task": FunctionTool(
            "write_task", "Write a task (a training task's environment, a new instruction, files, a check that is its "
            "only verifier) into the run's registry/<task_id>/, checked first (the check parses; nothing of the base "
            "task's tests or solution).", write_task, source="run",
            input_schema={"type": "object", "required": ["spec", "task_id"], "additionalProperties": False,
                          "properties": {"spec": {"type": "object"}, "task_id": {"type": "string"},
                                         "provenance": {"type": "object"}}}),
        "calibrate_task": FunctionTool(
            "calibrate_task", "Calibrate a written task, no agent: its check must accept its reference (1) and reject "
            "a blank run (0).", calibrate_task, source="run",
            input_schema={"type": "object", "required": ["task_id"], "additionalProperties": False,
                          "properties": {"task_id": {"type": "string"}, "check_timeout_s": {"type": "number"}}}),
        "run_written_tasks": FunctionTool(
            "run_written_tasks", "Run written tasks of the registry through the run's agent; each check's 0/1 or "
            "check_failed. With batch (calibrated tasks, the step's adapter), each checked run joins the step's batch "
            "as a training rollout. Its cost counts toward the run's budget.", run_written_tasks, source="run",
            input_schema={"type": "object", "required": ["task_ids"], "additionalProperties": False,
                          "properties": {"task_ids": {"type": "array", "items": {"type": "string"}},
                                         "adapter": {"type": "string"}, "label": {"type": "string"},
                                         "check_timeout_s": {"type": "number"}, "batch": {"type": "boolean"}}}),
    }
