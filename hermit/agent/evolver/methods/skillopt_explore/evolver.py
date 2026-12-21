"""SkillOptExploreEvolver: SkillOpt (methods/skillopt) whose step evidence is gathered and whose patch is written by an
experimenting learner, an agentic CLI session with a harness for launching tasks.

The learner chooses the step's batch while the step runs (`launches_batch`): the Trainer runs none before the step
(`seed_batch: true`: but the run's first), and the original training tasks the learner launches with the current skill
(the Trainer's run_batch) are the step's rollouts and learning material, as a fixed batch's would be. Every launch of
the step counts against `max_launches_per_step` (null: data.step_size), so a step runs no more rollouts than SkillOpt's;
an epoch has SkillOpt's number of steps (a task it did not run is not carried over). Then SkillOpt's step runs on that
batch, unchanged but for its reflection: the patch format, the textual learning rate (rank_and_select keeps at most
that many edits), the bounded edit application, check_spec, the validation gate (paired over the tasks scored for
every skill compared), the slow update and meta skill at an epoch's end, finalize, the budgets. In place of SkillOpt's
minibatch reflection and merge (SkillOptEvolver._proposal), the patch is the learner's. The learner is one session
(`backend`: OpenCode, Codex, Claude Code, Pi, ...) in a sandbox of its own whose working directory (/w) holds:

  skill/<file>        the current skill (a copy: the skill changes only through edits.json)
  train/              the training data, read-only: each training task's public row, instruction and environment
                      files (hermit.trainer.probes.training_view; its tests only with expose_train_tests)
  evidence/           every earlier step's batch as SkillOpt's reflection sees it (scores, judge feedback,
                      trajectories), the step buffer and meta skill, earlier steps' launches
  task-info/          the task description, read-only
  launches/           the trajectory of each run it launched
  notes.md            its notes, kept across steps
  edits.json          what it hands back: SkillOpt's patch {"edits": [{op, target, content}], "rationale"}

It never sees a validation or test task, id or result beyond the gate's aggregate scores. Its tools (the harness) work
over a task registry that persists across steps (state/skillopt.json's explore.registry, restored with the state on a
resume; the tasks themselves in the run's registry/, hermit.trainer.probes):

  list_tasks()                  the original training tasks and the registered ones, each version with its results
  register_task(spec)           a training task it wrote: a training task's environment (base_task), a new
                                instruction, files, its own check (the task's only verifier) and its reference (what a
                                correct run leaves), with its rationale; checked (the check parses; nothing of the base
                                task's tests or solution) and calibrated with no agent (the check gives 1 on the
                                reference and 0 on a blank run) before it is kept; its id probe:<name>@v1
  update_task(id, spec)         a new version (the older ones kept, for provenance, no longer launchable)
  retire_task(id)               no longer launchable
  launch(task_ids, skill)       original training ids and registry ids, at once, through the run's rollout machinery,
                                with the current skill or its candidate (edits.json applied); exactly
                                `max_launches_per_step` launches a step (null: the step's batch size), both kinds
                                counted, written tasks at least `min_written_launches` and at most
                                `max_written_launches` of them, a launch whose environment failed (infra) given back
  read_trajectory(handle), budget()

Written tasks are training data. A calibrated written task's run with the current skill is a training rollout of the
step's batch like an original task's, scored by its check: it is in the step's learning material (SkillOpt's fallback
reflection, the later steps' evidence) and in the step's rollout mean (the step's record lists the written tasks apart
from its training tasks, `written_tasks`). They persist across steps and epochs, a growing set of targeted training
tasks beside the split's. They never reach validation or test: the gate is the hidden validation split's alone, so a
wrong check can mislead the learner but never decide what is kept. Runs with the candidate are evidence only.

The session is told, each step: review the registry and the results, write or update training tasks aimed at the
failures it finds, decide which original and written tasks to launch (within the cap), then write the edit.

Its edits go through SkillOpt's update path as SkillOpt's merged patch would: ranked under the step's learning rate,
applied, checked and gated on validation. With `fallback_batch: true`, a session that launched no batch is followed by
SkillOpt's (the epoch's next data.step_size tasks), and one that hands back no usable edit by SkillOpt's own reflection
on the batch, so a step never has less than SkillOpt's evidence and update.

Records: output/launches.jsonl (every launch and its result), output/learner_report.md, the session's log
(output/learner-<backend>.jsonl), tools.jsonl (every tool call), the run's registry/<task id>/ (every registered
version: spec, provenance with its step, rationale and author session, and each run's record), and in the step's record
(`explore` in state/skillopt.json's history, StepResult.extra `launches`) a summary: original and registered launches,
their rewards, check failures, infra, the registry's changes.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import shutil
import sys
import threading
import time

from hermit.agent.base import trajectory
from hermit.agent.evolver.base import StepContext, StepResult
from hermit.agent.evolver.methods.skillopt.evolver import (STOPPED, SkillOptEvolver, conversation, outcome,
                                                           paper_view, task_text)
from hermit.common import unscored_cause

OPS = ("append", "insert_after", "replace", "delete")
TOOLS_TEXT = """## The agent's tools

Besides the skill, you can give the agent tools: Python functions it calls during a task, served beside the skill.
`adapter/exports.yaml` and `adapter/tools/` are a working copy of the current tools. To add, change or remove one,
edit or write `adapter/tools/<name>.py` and list the change in `tool_edits.json`:

    {"tools": [{"action": "add" | "update" | "remove", "name": "<name>", "function": "<function in the file>",
                "description": "what the tool does and when the agent should call it",
                "input_schema": {"type": "object", ...}, "output_schema": {"type": "object", ...},
                "sample_input": {...}, "rationale": "the failure it addresses and the evidence"}]}

(an update gives only the fields it changes; a remove its name and rationale). A tool works on the agent's working
directory with relative paths only: no network or process module (socket, http, urllib, requests, subprocess, ...),
no eval or exec, no absolute or `..` path, nothing of a task's tests/ or solution/. `check_tools()` checks your changes
as they would be taken: schemas, the sample input, these rules, and an import and a call of each tool with its sample
input in a sandbox (its result must be a JSON object that fits the output schema). `launch(..., skill="candidate")`
runs the candidate with its tools. A step's tool changes count as one edit of your edit budget; keep tools few, small
and general, and say in the skill when the agent should call each one.

"""
NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,47}")
READ_LIMIT = 50_000
HANDLE = re.compile(r"L[0-9]{1,5}")
REGISTRY_ID = re.compile(r"probe:([a-z0-9][a-z0-9_-]{0,47})(?:@v([0-9]{1,4}))?")
SPEC_KEYS = {"base_task", "name", "instruction", "check", "reference", "verification", "files", "rationale"}
MIN_VERIFICATION = 200           # characters of a written task's verification: a worked derivation, not a phrase
COPIED = re.compile(r"\b(original|base task)('s)?\b[^.\n]{0,60}\b(label|labell?ed|expected|ground[- ]truth|answer key|"
                    r"grader|feedback)\b|\b(label|expected answer|ground[- ]truth|answer key|grader)\b[^.\n]{0,60}"
                    r"\b(of|from|for) the (original|base task)\b", re.I)


def claude_actor(record: dict) -> bool:
    """Whether a Claude model acted in this run (its pipeline's backend and model): its reasoning never goes into a
    learner's view (as GEPA's guard, methods/gepa)."""
    extra = record.get("pipeline_extra") or record.get("actor") or {}
    names = " ".join(str(extra.get(k) or "") for k in ("backend", "model")).lower()
    return "claude" in names or "anthropic" in names


def clip_middle(text: str, limit: int) -> str:
    if limit <= 0 or len(text) <= limit:
        return text
    head = limit * 2 // 5
    return text[:head] + f"\n[... {len(text) - limit} characters left out ...]\n" + text[-(limit - head):]


def as_text(entries: list) -> str:
    lines = []
    for e in entries:
        if not isinstance(e, dict):
            lines.append(f"[agent] {e}")
        elif e.get("type") == "tool_call":
            lines += [f"[action] {e.get('cmd') or ''}", f"[obs] {e.get('obs') or ''}"]
        elif e.get("role") == "trajectory":
            lines.append(str(e.get("content") or ""))
        else:
            content = e.get("content")
            if isinstance(content, list):
                content = " ".join(part.get("text", "") for part in content if isinstance(part, dict))
            lines.append(f"[{e.get('role', 'agent')}] {content or ''}")
    return "\n".join(lines)


def render(record: dict, base: Path, params: dict, claude: bool) -> str:
    """A run as the learner reads it: SkillOpt's view of its trajectory (trajectory_view; reasoning left out, as
    SkillOpt's analyst never sees it), its outcome last; a Claude actor's raw log files never (only its host stream's
    steps or its messages)."""
    root = base / record["trajectory"] if record.get("trajectory") else None
    obs = int(params.get("obs_chars", 0))
    raw_only = root is not None and not (root / "conversation.json").is_file() and not record.get("messages") \
        and trajectory.log_steps(root) is None
    try:
        if raw_only and claude:
            entries, user = [{"role": "assistant", "content": "[the run's log files are left out: a Claude model "
                                                             "acted, and they may hold its reasoning]"}] \
                + outcome(record), ""
        else:
            entries, _, user = conversation(record, base, obs)
            if params.get("trajectory_view") == "paper":
                entries, _, user = paper_view(entries, "", user)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        entries, user = [{"role": "assistant", "content": f"[the trajectory could not be read: {exc}]"}], ""
    task = f"## Task\n{clip_middle(user, 3000)}\n\n" if user else ""
    return task + "## Trajectory\n" + clip_middle(as_text(entries), int(params.get("evidence_chars") or 30000))


REWARD_SET = re.compile(r"""\\?["']?reward\\?["']?\s*[:=]\s*([^,}\s)\\]+)""")
COMPARED = re.compile(r"==|!=|\bgrep\b|\[\s.*\s=\s|EXPECTED|expected|\bin\s*[\[{(]")
OUTSIDE = re.compile(r"(?<![\w$.}/-])/(etc|home|root|tmp|var|usr|opt|mnt|srv|proc|sys|logs|data|w)\b")
LITERAL = re.compile(r"'([^'\n]{2,200})'|\"([^\"\n]{2,200})\"")


def lint_probe(spec: dict, base_instruction: str | None) -> list[str]:
    """Warnings (never refusals) for a probe's likely anti-patterns (skills/write-task/SKILL.md): a check that never
    writes a 0, an instruction holding a literal the check expects, a check that reads paths outside the workspace,
    an instruction identical to its base task's."""
    import difflib
    check, instruction = str(spec.get("check") or ""), str(spec.get("instruction") or "")
    if check.startswith("#!"):                              # the interpreter's line names no path the check reads
        check = check.split("\n", 1)[1] if "\n" in check else ""
    out = []
    values = {v.strip("'\"").lower() for v in REWARD_SET.findall(check)}
    if values and values <= {"1", "1.0", "true"}:
        out.append("the check never writes a reward of 0: it accepts whatever the agent does (a self-confirming "
                   "check)")
    shown = set()
    for a, b in LITERAL.findall("\n".join(l for l in check.splitlines() if COMPARED.search(l))):
        literal = (a or b).strip()
        if len(literal) < 3 or literal in shown or any(k in literal for k in ("PROBE_", "reward", "feedback", "$")) \
                or literal.startswith(("{", "-", "#")) or literal.isspace():
            continue
        shown.add(literal)
        if literal in instruction:
            out.append(f"the instruction holds {literal!r}, which the check expects: it may give the answer away")
            break
    if not any(w.startswith("the instruction holds") for w in out):
        for value in re.findall(r"""(?:EXPECTED|expected|ANSWER|answer)\w*\s*=\s*[{(\[]?\s*["']([^"'\n]{1,80})["']""",
                                check):
            if re.search(rf"\b(answer|correct|solution)\b[^.\n]{{0,30}}\b{re.escape(value)}\b", instruction, re.I):
                out.append(f"the instruction says the answer the check expects ({value!r}): it gives it away")
                break
    reference = spec.get("reference")
    if isinstance(reference, str) and len(reference.strip()) >= 8 and reference.strip() in instruction:
        out.append("the instruction holds the reference answer: it gives it away")
    said = str(spec.get("verification") or "")
    if any(not re.search(r"\b(not|never|no|without|independent(ly)?|instead of|rather than)\b",
                         said[max(0, m.start() - 40):m.start()], re.I) for m in COPIED.finditer(said)):
        out.append("the verification leans on the original task's labelled answer: a label can be wrong; derive the "
                   "reference from the task's own statement")
    paths = sorted({m.group(0) for m in OUTSIDE.finditer(check)})
    if paths:
        out.append(f"the check names paths outside the agent's working directory ({', '.join(paths[:3])}): use "
                   "relative paths and $PROBE_OUTPUT / $PROBE_WORKSPACE")
    if base_instruction and difflib.SequenceMatcher(None, " ".join(instruction.split()),
                                                    " ".join(base_instruction.split())).ratio() >= 0.95:
        out.append("the instruction is the base task's own: a copy of an original tells nothing more than launching "
                   "it; change the one property your hypothesis is about")
    return out


def _safe(text: str) -> str:
    from hermit.isolate import _safe as safe
    return safe(text)


class Harness:
    """The learner's tools for one step, over the run's task registry (state/skillopt.json's explore.registry, the
    tasks themselves in the run's registry/): list_tasks, register_task, update_task, retire_task, launch,
    read_trajectory, budget."""

    def __init__(self, evolver: "SkillOptExploreEvolver", ctx: StepContext, root: Path, training: dict, cap: int,
                 skill: str, claude: bool, state: dict, reserve: int = 0, most: int | None = None):
        self.evolver, self.ctx, self.root = evolver, ctx, root
        self.training, self.train = training, {t["id"] for t in training["tasks"]}
        self.cap, self.used, self.refunded, self.count = cap, 0, 0, 0
        # the step's launches: exactly `cap`; at least `reserve` and at most `most` of them written tasks, originals
        # the rest
        self.most = cap if most is None else max(0, min(int(most), cap))
        self.reserve = max(0, min(int(reserve), self.most))
        self.kinds = {"original": 0, "registered": 0}       # launches charged, by kind
        self.filling = False                                # the Evolver's own fill: the reserve does not hold
        self.skill, self.claude, self.state = skill, claude, state
        self.registry: dict = state.setdefault("registry", {})
        self.batch: dict[str, dict] = {}            # the step's batch: task id -> its last result (current skill)
        self.material = ctx.workspace.learning_material / f"step_{ctx.progress.step:04d}"
        self.lock = threading.RLock()
        self.handles = 0
        self.calls: list[dict] = []
        self.p = ctx.params
        self.label = f"step_{ctx.progress.step:04d}"
        self.author = f"{self.label} ({self.p.get('backend', 'opencode')} session)"

    # ---------- the registry ----------
    @staticmethod
    def _ids(name: str, v: int) -> tuple[str, str]:
        return f"probe:{name}@v{v}", f"probe-{name}-v{v}"

    def _resolve(self, ident: str) -> tuple[str, dict, dict]:
        """A registry id (probe:<name>@v<k>, or probe:<name> for its active version) -> (name, entry, version)."""
        match = REGISTRY_ID.fullmatch(str(ident).strip())
        if not match or match.group(1) not in self.registry:
            raise LookupError(f"{ident!r} is no registered task (list_tasks names them)")
        name = match.group(1)
        entry = self.registry[name]
        if entry.get("retired"):
            raise LookupError(f"{ident!r} was retired")
        v = int(match.group(2)) if match.group(2) else entry["active"]
        if v != entry["active"]:
            raise LookupError(f"{ident!r} was superseded by {self._ids(name, entry['active'])[0]}")
        return name, entry, entry["versions"][v - 1]

    def _write(self, name: str, v: int, spec: dict, why: str) -> dict:
        rid, tid = self._ids(name, v)
        provenance = {"registry_id": rid, "version": v, "step": self.ctx.progress.step,
                      "epoch": self.ctx.progress.epoch, "author": self.author, "why": why}
        self.ctx.tools["write_task"](spec=spec, task_id=tid, provenance=provenance)   # checked there, or ValueError
        return {"v": v, "id": rid, "task_id": tid, "spec": spec, "results": [], **provenance,
                "created": time.strftime("%Y-%m-%dT%H:%M:%S")}

    @staticmethod
    def _spec(spec: dict) -> dict:
        if not isinstance(spec, dict):
            raise ValueError("spec: {base_task, name, instruction, check, reference, verification, files?, "
                             "rationale}")
        unknown = set(spec) - SPEC_KEYS
        if unknown:
            raise ValueError(f"unknown fields {sorted(unknown)}")
        if not str(spec.get("rationale") or "").strip():
            raise ValueError("a task needs its rationale: the hypothesis about a failure it tests, and why")
        if len(str(spec.get("verification") or "").strip()) < MIN_VERIFICATION:
            raise ValueError("a task needs its verification: before you register it, work out from the task's own "
                             "statement why its reference is correct (and, for a choice, why every other option is "
                             "wrong), checked by substitution, special cases or a computation, never taken from an "
                             f"original task's labelled answer; at least {MIN_VERIFICATION} characters")
        return {k: spec[k] for k in SPEC_KEYS if k in spec}

    def register_task(self, spec: dict) -> dict:
        spec = self._spec(spec)
        name = str(spec.get("name") or "")
        if not NAME.fullmatch(name):
            raise ValueError(f"name {name!r}: lowercase letters, digits, '_' and '-', at most 48")
        if str(spec.get("base_task")) not in self.train:
            raise ValueError(f"base_task {spec.get('base_task')!r} is not a training task")
        with self.lock:
            entry = self.registry.get(name)
            if entry is not None and not entry.get("retired"):
                raise ValueError(f"{name!r} is registered already ({self._ids(name, entry['active'])[0]}): "
                                 "update_task makes a new version of it")
            v = len(entry["versions"]) + 1 if entry else 1
            version = self._write(name, v, spec, "registered")
        self._calibrate(version)                         # outside the lock: a run in the task's environment
        version["warnings"] = lint_probe(spec, self._base_instruction(spec["base_task"]))
        with self.lock:
            entry = self.registry.get(name)
            if entry is None:
                entry = self.registry[name] = {"versions": []}
            entry["versions"].append(version)
            entry.update(active=v, retired=False)
        return {"id": version["id"], "version": v, "base_task": spec["base_task"], "calibrated": True,
                **({"warnings": version["warnings"]} if version["warnings"] else {})}

    def _calibrate(self, version: dict) -> None:
        """The written task's check on its reference (1) and on a blank run (0), no agent and no launch charged; a task
        that fails it is refused (ValueError) and never kept."""
        said = self.ctx.tools["calibrate_task"](task_id=version["task_id"],
                                                check_timeout_s=float(self.p.get("check_timeout_s") or 300))
        version["calibration"] = {k: said.get(k) for k in ("calibrated", "runs", "problems")}
        if not said.get("calibrated"):
            raise ValueError("not registered: its calibration failed, so its check cannot score the agent: "
                             + "; ".join(said.get("problems") or ["no verdict"])
                             + (" (the runs did not complete: register it again)" if said.get("infra") else
                                ". Fix the check or the reference and register it again."))

    def _base_instruction(self, task_id: str) -> str | None:
        """A training task's instruction, as the training view holds it."""
        from hermit.sandbox import read_regular
        meta = next((t for t in self.training["tasks"] if t["id"] == task_id), None)
        if meta is None or not self.training.get("view") or not meta.get("dir"):
            return None
        return read_regular(Path(self.training["view"]) / meta["dir"] / "instruction.md", limit=200_000)

    def update_task(self, id: str, spec: dict) -> dict:
        changed = {k for k in ("instruction", "reference", "check") if k in (spec or {})}
        if changed & {"instruction", "reference"} and "verification" not in (spec or {}):
            raise ValueError(f"a new {' and '.join(sorted(changed & {'instruction', 'reference'}))} needs its "
                             "verification anew: work out the reference again and give it in spec.verification")
        with self.lock:
            name, entry, old = self._resolve(id)
            given = self._spec({**{k: v for k, v in old["spec"].items() if k != "rationale"}, **(spec or {}),
                                "name": name})
            v = len(entry["versions"]) + 1
            version = self._write(name, v, given, f"update of {old['id']}")
        self._calibrate(version)
        version["warnings"] = lint_probe(given, self._base_instruction(given["base_task"]))
        with self.lock:
            entry["versions"].append(version)
            entry["active"] = v
        return {"id": version["id"], "version": v, "replaces": old["id"], "calibrated": True,
                **({"warnings": version["warnings"]} if version["warnings"] else {})}

    def retire_task(self, id: str, reason: str = "") -> dict:
        with self.lock:
            name, entry, version = self._resolve(id)
            entry.update(retired=True, retired_at=self.ctx.progress.step, retired_why=str(reason)[:500])
        return {"retired": name, "versions": len(entry["versions"])}

    def list_tasks(self) -> dict:
        seen = self.state.get("seen") or {}
        original = [{**t, **({"last_batch_score": seen[t["id"]]} if t["id"] in seen else {})}
                    for t in self.training["tasks"]]
        registered, retired = [], []
        for name, entry in sorted(self.registry.items()):
            active = entry["versions"][entry["active"] - 1] if entry.get("active") else entry["versions"][-1]
            row = {"id": active["id"], "name": name, "base_task": active["spec"]["base_task"],
                   "rationale": str(active["spec"].get("rationale") or "")[:500],
                   "instruction": clip_middle(str(active["spec"].get("instruction") or ""), 400),
                   "versions": [{"id": v["id"], "step": v["step"], **_tally(v["results"]),
                                 "batch_scores": [r["reward"] for r in v["results"] if r.get("batch")],
                                 "batch_wall_s": [r.get("wall_s") for r in v["results"] if r.get("batch")]}
                                for v in entry["versions"]]}
            (retired if entry.get("retired") else registered).append(row)
        return {"original": {"count": len(original), "view": "train/", "kind": self.training.get("kind"),
                             "tasks": original},
                "registered": registered, "retired": [{"id": r["id"], "name": r["name"]} for r in retired]}

    def left(self) -> dict:
        """What the step still has to launch: in all, and of it what originals may take and what is reserved for
        registered tasks."""
        with self.lock:
            total = self.cap - self.used
            probes = min(total, max(0, self.reserve - self.kinds["registered"]))
            written = min(total, max(0, self.most - self.kinds["registered"]))
            return {"launches_left": total, "probe_reserve_left": probes, "originals_left": total - probes,
                    "written_left": written}

    def budget(self) -> dict:
        run = self.ctx.tools.get("budget")
        return {**self.left(), "launches_this_step": self.cap, "probe_reserve": self.reserve,
                "written_most": self.most, "used": self.used,
                "used_by_kind": dict(self.kinds), "given_back_infra": self.refunded,
                **({"run_budget": run().get("remaining")} if run else {})}

    def read_trajectory(self, handle: str, offset: int = 0, limit: int = 20000) -> dict:
        from hermit.sandbox import read_regular
        handle = str(handle).strip()
        rel = f"launches/{handle}.md" if HANDLE.fullmatch(handle) else handle.lstrip("/")
        if rel.startswith("w/"):
            rel = rel[2:]
        if ".." in Path(rel).parts or not rel.startswith(("launches/", "evidence/")):
            raise ValueError("a launch handle (L1, L2, ...) or a file under evidence/ or launches/")
        text = read_regular(self.root / rel, limit=None)
        if text is None:
            raise ValueError(f"no trajectory {handle!r}")
        offset, limit = max(0, int(offset)), max(1, min(int(limit), READ_LIMIT))
        return {"handle": handle, "offset": offset, "total": len(text), "text": text[offset:offset + limit],
                "more": offset + limit < len(text)}

    def check_tools(self) -> dict:
        found = self.evolver.tool_candidate(self.ctx, self.root, self.skill)
        if found is None:
            return {"changes": [], "problems": ["tool_edits.json names no tool change"]}
        return {k: found[k] for k in ("changes", "problems", "smoke", "tools")}

    # ---------- launching ----------
    def launch(self, task_ids: list, skill: str = "current") -> dict:
        if skill not in ("current", "candidate"):
            raise ValueError("skill is current or candidate")
        if not isinstance(task_ids, list) or not task_ids:
            raise ValueError("task_ids: a non-empty list of training task ids and registry ids")
        text = self.skill
        if skill == "candidate":
            patch, problems = self.evolver.read_edits(self.root)
            tooled = self.evolver.tool_candidate(self.ctx, self.root, self.skill) if self.evolver.tools_on else None
            if tooled is not None and tooled["problems"]:
                raise ValueError("the candidate's tool edits do not pass their checks (check_tools says more): "
                                 + "; ".join(tooled["problems"][:5]))
            if patch is None and (tooled is None or tooled["digest"] is None):
                raise ValueError("no candidate: edits.json holds no usable edit" +
                                 (f" ({'; '.join(problems[:3])})" if problems else "") +
                                 (" and tool_edits.json no tool change" if self.evolver.tools_on else ""))
            from skillopt.optimizer.skill import apply_patch_with_report
            text = apply_patch_with_report(self.skill, patch)[0] if patch is not None else self.skill
            if tooled is not None and tooled["digest"] is not None:
                from hermit.agent.evolver.methods.skillopt_explore import tools as learned
                text = learned.strip(text) + "\n" + learned.mark_line(tooled["digest"]) + "\n"
        answers: list[dict | None] = [None] * len(task_ids)
        valid, seen = [], set()
        for i, ident in enumerate(task_ids):
            ident = str(ident)
            try:
                if ident in seen:
                    raise LookupError(f"{ident!r} twice in one launch")
                seen.add(ident)
                if ident in self.train:
                    if skill == "current" and ident in self.batch and self.batch[ident].get("status") != "infra":
                        raise LookupError(f"{ident!r} is in this step's batch already (its run: "
                                          f"{self.batch[ident].get('trajectory') or 'launches/'})")
                    valid.append((i, "original", ident, None))
                elif ident.startswith("probe:"):
                    with self.lock:
                        name, entry, version = self._resolve(ident)
                    if skill == "current" and version["id"] in self.batch and \
                            self.batch[version["id"]].get("status") not in ("infra", "unavailable", "error"):
                        raise LookupError(f"{version['id']!r} is in this step's batch already")
                    valid.append((i, "registered", version["id"], version))
                else:
                    raise LookupError(f"{ident!r} is not a training task or a registered task (list_tasks)")
            except LookupError as exc:
                answers[i] = {"index": i, "id": ident, "status": "rejected", "reason": str(exc).strip("'\"")}
        taken = []
        with self.lock:
            for i, kind, ident, version in valid:
                left = self.left()
                room = left["written_left"] if kind == "registered" else \
                    left["launches_left"] if self.filling else left["originals_left"]
                if room <= 0:
                    answers[i] = {"index": i, "id": ident, "kind": kind, "status": "rejected", "reason":
                                  f"no launch left this step ({self.cap} in all)" if left["launches_left"] <= 0 else
                                  f"written tasks may take at most {self.most} of the step's {self.cap} launches"
                                  if kind == "registered" else
                                  f"the step's last {left['probe_reserve_left']} launches are reserved for your "
                                  "written tasks: register_task, then launch them"}
                    continue
                taken.append((i, kind, ident, version))
                self.used += 1
                self.kinds[kind] += 1
        if taken:
            self._run(taken, text, skill, answers)
        return {"results": answers, **self.left()}

    def fill(self, order: list[str]) -> list[str]:
        """The step's launches the session left: original tasks with the current skill, the epoch's next not yet
        run (`order`) first, then any other training task not in the step's batch; a launch whose environment failed
        is given back and filled again. The tasks launched."""
        launched, tried = [], set()
        self.filling = True
        try:
            while self.cap - self.used > 0:
                pool = [t for t in [*order, *sorted(self.train)]
                        if t in self.train and t not in self.batch and t not in tried]
                chunk = list(dict.fromkeys(pool))[:self.cap - self.used]
                if not chunk:
                    break
                tried.update(chunk)
                self.launch(task_ids=chunk, skill="current")
                launched += chunk
        finally:
            self.filling = False
        return launched

    def _run(self, taken: list, text: str, skill: str, answers: list) -> None:
        ctx, p = self.ctx, self.p
        with self.lock:
            self.count += 1
            k = self.count
        adapter = self.evolver._write(ctx.workspace.scratch / "launch_adapters" / f"call_{k:03d}", ctx,
                                      {p.get("file", "ADAPTER.md"): text})
        originals = [(i, ident) for i, kind, ident, _ in taken if kind == "original"]
        registered = [(i, ident, version) for i, kind, ident, version in taken if kind == "registered"]
        jobs, done = {}, {}
        with ThreadPoolExecutor(max_workers=2) as pool:       # both kinds at once, each concurrent in the Trainer
            if originals and skill == "current":         # the step's batch: its rollouts and learning material
                jobs["original"] = pool.submit(ctx.tools["run_batch"], task_ids=[t for _, t in originals])
            elif originals:                             # the candidate's runs: evidence only
                jobs["original"] = pool.submit(ctx.tools["run_agent"], task_ids=[t for _, t in originals],
                                               adapter=str(adapter))
            if registered:
                # with the current skill: the step's batch, scored by their checks; with the candidate: evidence
                jobs["registered"] = pool.submit(ctx.tools["run_written_tasks"],
                                                 task_ids=[v["task_id"] for _, _, v in registered],
                                                 adapter=str(adapter), label=self.label, batch=skill == "current",
                                                 check_timeout_s=float(p.get("check_timeout_s") or 300))
            for key, job in jobs.items():
                try:
                    done[key] = job.result()
                except Exception as exc:                      # noqa: BLE001 — told to the learner, given back
                    from hermit.agent.base.interface import LoginFailed
                    if isinstance(exc, LoginFailed):
                        raise
                    done[key] = exc
        failed = {key: value for key, value in done.items() if isinstance(value, Exception)}
        rows = {str(r["id"]): r for r in (done["original"].get("results") or [])} \
            if originals and "original" not in failed else {}
        for i, tid in originals:
            row = rows.get(tid)
            if row is None:
                why = failed.get("original")
                answer = {"status": "error", "reward": None,
                          "feedback": f"{type(why).__name__}: {why}" if why else "no result came back"}
                self._refund("original")
                answer["given_back"] = True
            elif unscored_cause(row) is not None:
                answer = {"status": "infra", "reward": None,
                          "feedback": str((row.get("judge") or {}).get("feedback") or "")[-1500:]}
                self._refund("original")
                answer["given_back"] = True
            else:
                answer = {"status": "ok" if row.get("status") == "ok" else "agent_error",
                          "reward": float((row.get("judge") or {}).get("score") or 0.0),
                          "feedback": str((row.get("judge") or {}).get("feedback") or row.get("error") or "")[-3000:],
                          **({"wall_s": row["wall_s"]} if row.get("wall_s") is not None else {})}
            handle = None
            if row is not None and skill == "current":       # its record in the step's learning material
                from hermit.isolate import _safe
                kept = self.material / "tasks" / f"{_safe(tid)}.json"
                record = json.loads(kept.read_text()) if kept.is_file() else row
                handle = self._keep(record, f"training task {tid} (this step's batch)", answer, base=self.material)
            elif row is not None:
                handle = self._keep({**row, "trajectory": row.get("log")}, f"training task {tid} (candidate)",
                                    answer)
            answers[i] = {"index": i, "id": tid, "kind": "original", "written": False, "batch": skill == "current",
                          **answer, **({"handle": handle, "trajectory": f"launches/{handle}.md"} if handle else {})}
            if skill == "current":
                with self.lock:
                    self.batch[tid] = answers[i]
                    if answer.get("reward") is not None:
                        self.state.setdefault("seen", {})[tid] = answer["reward"]
                        if answer.get("wall_s") is not None:
                            self.state.setdefault("walls", {})[tid] = answer["wall_s"]
            self._log(skill, "original", {"task_id": tid}, answers[i])
        results = {str(r.get("id")): r for r in (done["registered"].get("results") or [])} \
            if registered and "registered" not in failed else {}
        for i, rid, version in registered:
            r = results.get(version["task_id"])
            handle = None
            if r is None:
                why = failed.get("registered")
                answer = {"status": "error", "reward": None,
                          "feedback": f"{type(why).__name__}: {why}" if why else "no result came back"}
                self._refund("registered")
                answer["given_back"] = True
            else:
                answer = {"status": r.get("status"), "reward": r.get("reward"),
                          "feedback": str(r.get("feedback") or "")[-3000:]}
                if "record" not in r or r.get("status") in ("infra", "unavailable"):
                    self._refund("registered")               # never ran, or its environment failed: given back
                    answer["given_back"] = True
                record = None
                if r.get("record"):
                    try:
                        record = json.loads(Path(r["record"]).read_text())
                    except (OSError, ValueError):
                        record = None
                if record is not None:
                    handle = self._keep({**record, "trajectory": record.get("log")},
                                        f"written task {rid} (base {version['spec']['base_task']}): its check "
                                        f"said {answer['status']}", answer)
            in_batch = bool(r is not None and r.get("batch"))
            wall = r.get("wall_s") if r is not None else None
            with self.lock:
                hint = self._difficulty(version, answer.get("reward") if in_batch else None, wall)
            answers[i] = {"index": i, "id": rid, "kind": "registered", "base_task": version["spec"]["base_task"],
                          "written": True, "batch": in_batch, **answer,
                          **({"wall_s": wall} if wall is not None else {}),
                          **({"difficulty": hint} if hint else {}),
                          **({"handle": handle, "trajectory": f"launches/{handle}.md"} if handle else {})}
            with self.lock:
                version["results"].append({"step": ctx.progress.step, "skill": skill, "status": answer["status"],
                                           "reward": answer.get("reward"), "batch": in_batch,
                                           **({"wall_s": wall} if wall is not None else {}),
                                           **({"handle": handle} if handle else {})})
                if skill == "current":
                    self.batch[version["id"]] = answers[i]
                    if in_batch:
                        self.state.setdefault("seen", {})[version["id"]] = answer["reward"]
            self._log(skill, "registered", {"id": rid, "task_id": version["task_id"],
                                            "rationale": version["spec"].get("rationale")},
                      {**answers[i], **({"record": r.get("record")} if r else {})})

    def _difficulty(self, version: dict, reward: float | None, wall: float | None) -> str | None:
        """A written task that looks too easy to teach anything, said with its batch run: solved, and in a fraction of
        its base task's time, or solved in every batch run so far."""
        if reward is None or reward < 1.0:
            return None
        base = version["spec"]["base_task"]
        base_wall, base_reward = (self.state.get("walls") or {}).get(base), (self.state.get("seen") or {}).get(base)
        solved = [x["reward"] for x in version["results"] if x.get("batch")] + [reward]
        said = []
        if wall is not None and base_wall and wall < 0.25 * float(base_wall):
            said.append(f"solved in {wall:.0f} s, while its base task {base} took {float(base_wall):.0f} s"
                        + (" and was failed" if base_reward == 0 else ""))
        if len(solved) >= 2 and all(x >= 1.0 for x in solved):
            said.append(f"solved in all {len(solved)} of its batch runs")
        if not said:
            return None
        return ("likely too easy (" + "; ".join(said) + "): a task the agent always solves teaches nothing. Make it "
                "as hard as its base task (update_task) or retire it")

    def _refund(self, kind: str) -> None:
        with self.lock:
            self.used -= 1
            self.kinds[kind] -= 1
            self.refunded += 1

    def _keep(self, record: dict, title: str, answer: dict, base: Path = Path("/")) -> str:
        with self.lock:
            self.handles += 1
            handle = f"L{self.handles}"
        text = render(record, base, self.p, self.claude or claude_actor(record))
        head = f"# {handle}: {title}\n\nstatus: {answer.get('status')}; reward: {answer.get('reward')}\n" \
               f"feedback:\n{answer.get('feedback') or ''}\n\n"
        (self.root / "launches").mkdir(exist_ok=True)
        (self.root / "launches" / f"{handle}.md").write_text(head + text)
        return handle

    def _log(self, skill: str, kind: str, entry: dict, answer: dict) -> None:
        line = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "step": self.ctx.progress.step, "skill": skill,
                "kind": kind, "task": entry, "result": answer}
        with self.lock:
            self.calls.append(line)
            with open(self.ctx.workspace.output / "launches.jsonl", "a") as f:
                f.write(json.dumps(line, ensure_ascii=False, default=str) + "\n")

    def summary(self) -> dict:
        """The step's launches: original and registered, their rewards, check failures, infra; the registry's
        changes."""
        orig = [c["result"] for c in self.calls if c["kind"] == "original"]
        mine = [c["result"] for c in self.calls if c["kind"] == "registered"]
        step = self.ctx.progress.step
        charged = [c for c in self.calls if not c["result"].get("given_back")]
        batch = sum(1 for c in charged if c["kind"] == "original" and c["skill"] == "current")
        candidate = sum(1 for c in charged if c["kind"] == "original" and c["skill"] == "candidate")
        probes = sum(1 for c in charged if c["kind"] == "registered")
        written = sum(1 for c in charged if c["kind"] == "registered" and c["result"].get("batch"))
        return {"cap": self.cap, "charged": self.used, "given_back_infra": self.refunded,
                "probe_reserve": self.reserve, "written_most": self.most,
                "rollouts": {"batch": batch, "batch_written": written, "candidate": candidate, "registered": probes,
                             "total": batch + candidate + probes},
                "batch_scores": {"original": [c["result"].get("reward") for c in charged if c["kind"] == "original"
                                              and c["skill"] == "current" and c["result"].get("reward") is not None],
                                 "written": [c["result"].get("reward") for c in charged
                                             if c["kind"] == "registered" and c["result"].get("batch")]},
                "original": {"launched": len(orig), **_tally(orig)},
                "registered": {"launched": len(mine), **_tally(mine)},
                "registry": {"registered": sorted(v["id"] for e in self.registry.values() for v in e["versions"]
                                                  if v["step"] == step),
                             "retired": sorted(n for n, e in self.registry.items() if e.get("retired_at") == step),
                             "active": sum(1 for e in self.registry.values() if not e.get("retired"))},
                "probes": [{"id": x.get("id"), "base_task": x.get("base_task"), "status": x.get("status"),
                            "reward": x.get("reward")} for x in mine]}

    def tools(self) -> list:
        from hermit.agent.base.tool import Tool
        obj = {"type": "object"}
        out = [
            Tool("list_tasks", "Every task you may launch: the original training tasks (ids, a title, metadata, the "
                 "last batch score of each one seen; their data read-only under train/<dir>/) and the training tasks "
                 "you wrote (the run's registry, active and retired), each version with its launches' results "
                 "(rewards, check_failed, infra) and its batch scores.", self.list_tasks, source="run",
                 input_schema={**obj, "additionalProperties": False}),
            Tool("register_task", "Register a training task you wrote, aimed at a failure: spec = {base_task (a "
                 "training task: its environment), name, instruction, check (a script, the task's only verifier, run "
                 "after the agent; it writes {\"reward\": 0 or 1, \"feedback\": ...} to $PROBE_REWARD), reference "
                 "(what a correct run leaves: the final answer as text for a task given as text, {path: text} files "
                 "of the workspace for a task in its own environment; never shown to the agent), verification (your "
                 "worked check, done before registering, that the reference is correct and every other option or "
                 "outcome wrong, from the task's own statement: substitution, special cases, a computation; never "
                 "an original task's labelled answer), files? ({path: text} put in the agent's working directory), "
                 "rationale (the failure it targets and why)}. Checked "
                 "(the check parses; nothing of the base task's tests or solution), then calibrated with no agent: "
                 "the check must give 1 on the reference and 0 on a blank run, else it is refused with what the "
                 "check said. Its runs with the current skill are scored training rollouts of the step's batch; it "
                 "stays registered across steps. Returns its id, probe:<name>@v1.", self.register_task, source="run",
                 input_schema={**obj, "required": ["spec"], "additionalProperties": False,
                               "properties": {"spec": obj}}),
            Tool("update_task", "A new version of a registered task (its spec's fields you give over the current "
                 "version's, with a rationale for the change; a new instruction or reference needs a new "
                 "verification), calibrated as register_task's; the older versions are "
                 "kept, no longer launchable.",
                 self.update_task, source="run",
                 input_schema={**obj, "required": ["id", "spec"], "additionalProperties": False,
                               "properties": {"id": {"type": "string"}, "spec": obj}}),
            Tool("retire_task", "Retire a registered task: it is no longer launchable (its results stay listed).",
                 self.retire_task, source="run",
                 input_schema={**obj, "required": ["id"], "additionalProperties": False,
                               "properties": {"id": {"type": "string"}, "reason": {"type": "string"}}}),
            Tool("launch", "Run tasks now, concurrently, with the current skill or your candidate (edits.json "
                 "applied): original training tasks by id (their real verifier's reward) and your written tasks by "
                 "registry id (your check's 0/1; check_failed when your check crashed or wrote no reward). Runs with "
                 "the current skill are the step's batch, its scored training rollouts (each task at most once a "
                 "step); runs with the candidate are evidence for you. Each launch counts against the step's cap, "
                 "both kinds (written tasks at most their share); one whose environment failed (infra) is given "
                 "back. Returns status, reward, feedback and a handle to its trajectory (launches/<handle>.md).",
                 self.launch, source="run",
                 input_schema={**obj, "required": ["task_ids"], "additionalProperties": False,
                               "properties": {"task_ids": {"type": "array", "items": {"type": "string"}},
                                              "skill": {"type": "string", "enum": ["current", "candidate"]}}}),
            Tool("read_trajectory", "Read a launched run's trajectory by its handle (L1, ...), or a file under "
                 "evidence/, a slice at a time (offset, limit at most 50,000 characters).", self.read_trajectory,
                 source="run", input_schema={**obj, "required": ["handle"], "additionalProperties": False,
                                             "properties": {"handle": {"type": "string"},
                                                            "offset": {"type": "integer"},
                                                            "limit": {"type": "integer"}}}),
            Tool("budget", "Launches left this step (and the cap), and the run's remaining budget.", self.budget,
                 source="run", input_schema={**obj, "additionalProperties": False}),
        ]
        if self.evolver.tools_on:
            out.append(Tool("check_tools", "Check the tool changes in tool_edits.json (with their code in "
                            "adapter/tools/<name>.py) as they would be taken: names, schemas, the sample input, the "
                            "static rules, then each tool imported and called with its sample input in a sandbox. "
                            "Returns the changes that pass, the problems and each smoke call's outcome.",
                            self.check_tools, source="run", input_schema={**obj, "additionalProperties": False}))
        log = getattr(self.ctx.tools.get("check_spec"), "log_path", None)
        for tool in out:
            tool.log_path = log
            tool.cancel = self.ctx.cancel
        return out


def _tally(results: list) -> dict:
    return {"launches": len(results),
            "rewards": [r["reward"] for r in results if r.get("status") in ("ok", "agent_error")
                        and r.get("reward") is not None],
            "check_failed": sum(1 for r in results if r.get("status") == "check_failed"),
            "infra": sum(1 for r in results if r.get("status") in ("infra", "unavailable")),
            "error": sum(1 for r in results if r.get("status") == "error")}


class SkillOptExploreEvolver(SkillOptEvolver):
    writes_tasks = True              # the Trainer gives it training_tasks, write_task and run_written_tasks
    launches_batch = True            # ... and runs no batch before a step: the learner's launches are it (run_batch)

    tools_on = False                 # the adapter's template lets the acting agent's tools be learned (tools.py)

    def _load(self, ctx) -> dict:
        st = super()._load(ctx)
        self._st = st                                       # _write installs a skill's tools from it
        return st

    def _tool_sets(self) -> dict:
        return getattr(self, "_st", {}).setdefault("explore", {"steps": [], "seen": {}, "claude": False}) \
            .setdefault("tool_sets", {})

    def _install(self, adapter: Path, text: str) -> None:
        """The tools the skill names (its marker; none: the run's starting tools) written into `adapter`."""
        if not self.tools_on:
            return
        from hermit.agent.evolver.methods.skillopt_explore import tools as learned
        toolset = self._tool_sets().get(learned.marked(text))
        if toolset is not None:
            learned.install(adapter, toolset)

    def _write(self, target: Path, ctx, files: dict) -> Path:
        """SkillOpt's adapter with `files` in place, and the tools its skill names."""
        out = SkillOptEvolver._write(target, ctx, files)
        name = ctx.params.get("file", "ADAPTER.md")
        if name in files:
            self._install(out, files[name])
        return out

    def _done(self, ctx, st: dict, rec: dict, skill: str, name: str, out: Path) -> StepResult:
        if self._summary is not None:
            rec.setdefault("explore", self._summary)
        result = super()._done(ctx, st, rec, skill, name, out)
        self._install(ctx.workspace.adapter, skill)        # the skill handed back with its tools (a rejected
        return result                                       # candidate's are not there)

    def finalize(self, ctx):
        self.tools_on = self._tools_enabled(ctx)
        result = super().finalize(ctx)
        self._install(ctx.workspace.adapter, (ctx.workspace.adapter / ctx.params.get("file", "ADAPTER.md")).read_text())
        return result

    @staticmethod
    def _tools_enabled(ctx) -> bool:
        from hermit.agent.evolver.methods.skillopt_explore import tools as learned
        setting = ctx.params.get("learn_tools", "auto")
        if setting in (False, "false"):
            return False
        on = learned.enabled(ctx.workspace.adapter)
        if setting in (True, "true") and not on:
            raise ValueError("learn_tools: true needs a template whose tools/*.py is learnable (skill-tools@1.0)")
        return on

    def tool_candidate(self, ctx, root: Path, skill: str) -> dict | None:
        """The learner's tool_edits.json over the skill's tools: the changes that pass every check (a change whose
        smoke call fails is left out), the problems, each smoke call's outcome, the new set's digest (None: no
        change); None without tool_edits.json."""
        from hermit.agent.evolver.methods.skillopt_explore import tools as learned
        edits, problems = learned.read_edits(root)
        if not edits and not problems:
            return None
        current = self._tool_sets().get(learned.marked(skill)) or {}
        scan = learned.scanner(ctx.workspace.adapter)
        enforce = ctx.sandbox.enforce if ctx.sandbox is not None and getattr(ctx.sandbox, "enabled", False) \
            else None
        smoked: dict = {}
        for _ in range(learned.MAX_TOOLS + 1):
            new, taken, found = learned.apply(current, edits, ctx.progress.step, scan)
            changed = [c["name"] for c in taken if c["action"] != "remove"]
            place = SkillOptEvolver._write(ctx.workspace.scratch / "tool_check" / "adapter", ctx, {})
            learned.install(place, new)
            smoked = learned.smoke(place, new, ctx.workspace.scratch / "tool_check" / "work", enforce, changed)
            failing = [n for n, why in smoked.items() if why]
            if not failing:
                break
            problems += [f"tool {n}: {smoked[n]}" for n in failing]
            edits = [e for e in edits if e.get("name") not in failing]
        problems += found
        d = learned.digest(new)
        if d == learned.digest(current) or not taken:
            return {"changes": [], "problems": problems, "smoke": smoked, "digest": None, "tools": sorted(current)}
        new_set = {**{n: t for n, t in new.items()}}
        self._tool_sets()[d] = new_set
        return {"changes": taken, "problems": problems, "smoke": smoked, "digest": d, "tools": sorted(new_set)}

    def prerun(self, progress, params: dict) -> bool:
        """seed_batch: the run's first step starts from SkillOpt's fixed batch, as SkillOpt's would."""
        return bool(params.get("seed_batch")) and progress.epoch == 1 and progress.step == 1

    def step(self, ctx: StepContext) -> StepResult:
        """The learner session first (its launches of original tasks with the current skill are the step's batch),
        the default batch when it launched none (fallback_batch), then SkillOpt's step on that batch, whose patch is
        the learner's edits (_proposal)."""
        from hermit.agent.base.interface import LoginFailed
        self._usage, self._summary, self._patch = [], None, None
        p = ctx.params
        st = self._load(ctx)
        state = st.setdefault("explore", {"steps": [], "seen": {}, "claude": False})
        skill = (ctx.workspace.adapter / p.get("file", "ADAPTER.md")).read_text()
        self.tools_on, self._tooled = self._tools_enabled(ctx), None
        if self.tools_on and "base" not in self._tool_sets():
            from hermit.agent.evolver.methods.skillopt_explore import tools as learned
            self._tool_sets()["base"] = learned.read_set(ctx.workspace.adapter)     # the run's starting tools
        try:
            self._patch, summary = self._explore(ctx, st, skill)
        except LoginFailed:
            raise
        except Exception as exc:                                # noqa: BLE001 — the session's failure, recorded
            summary = {"error": f"{type(exc).__name__}: {exc}"[:600]}
        if ctx.cancel is not None and ctx.cancel.is_set():
            return StepResult("failed", "stopped by the Trainer", usage=self._usage)
        if not self._batch_ids(ctx) and p.get("fallback_batch", True):
            # nothing launched as the step's batch: SkillOpt's, the epoch's next data.step_size tasks
            size = int(summary.get("step_size") or len(ctx.progress.remaining) or 1)
            default = list(ctx.progress.remaining[:size]) or list(summary.get("train_order") or [])[:size]
            if default:
                ctx.tools["run_batch"](task_ids=default)
                summary["fallback_batch"] = default
                summary.setdefault("rollouts", {})["fallback_batch"] = len(default)
        summary.pop("train_order", None)
        summary["batch"] = self._batch_ids(ctx)
        self._summary = summary
        state["steps"].append({"step": ctx.progress.step, "epoch": ctx.progress.epoch, **summary})
        self._save(ctx, st)                       # the registry and the step's launches, before SkillOpt's step
        result = super().step(ctx)
        result.usage = [*result.usage, *self._usage]       # the learner session's, besides SkillOpt's metered calls
        result.extra = {**(result.extra or {}), "launches": summary}
        return result

    def _compare(self, ctx, prev: str, curr: str, st: dict):
        """SkillOpt's comparison of two skills (the slow update's and the meta skill's pairs) on a sample of the
        training split's own tasks: the learner's written tasks, seen in the batches, are left out (run_agent runs
        only the split's tasks, and a written task's check is no comparison of the split's)."""
        train = {str(t["id"]) for t in ctx.tools["training_tasks"]()["tasks"]}
        kept = {k: v for k, v in st["tasks"].items() if str(k) in train}
        return super()._compare(ctx, prev, curr, {**st, "tasks": kept})

    @staticmethod
    def _batch_ids(ctx) -> list[str]:
        """The step's batch so far: the tasks in its learning material."""
        tasks = ctx.workspace.learning_material / f"step_{ctx.progress.step:04d}" / "tasks"
        return sorted(json.loads(f.read_text())["id"] for f in tasks.glob("*.json")) if tasks.is_dir() else []

    def _proposal(self, ctx, st: dict, skill: str, records: list, results: list, meta: str, rec: dict):
        if ctx.cancel is not None and ctx.cancel.is_set():
            rec["proposal"] = "stopped"
            return STOPPED
        tooled = getattr(self, "_tooled", None)
        if tooled is not None:
            rec["tools"] = {k: tooled[k] for k in ("changes", "problems", "digest")}
        if tooled is not None and tooled["digest"] is not None:
            rec["proposal"] = "learner"
            return self._with_tools(ctx, st, skill, self._patch, tooled["digest"], meta)
        if self._patch is not None:
            rec["proposal"] = "learner"
            return self._patch
        if ctx.params.get("fallback_batch", True):
            rec["proposal"] = "fallback_skillopt"            # SkillOpt's own reflection on the step's batch
            return super()._proposal(ctx, st, skill, records, results, meta, rec)
        rec["proposal"] = "none"
        return None

    def _with_tools(self, ctx, st: dict, skill: str, patch: dict | None, toolset: str, meta: str) -> dict:
        """The learner's patch with its tool changes as one more edit (the skill's marker, which names the new tool
        set), never ranked out: the text edits are ranked within the step's learning rate less one (SkillOpt's
        ranking), so SkillOpt's own ranking keeps them all."""
        from skillopt.optimizer.clip import rank_and_select
        from skillopt.optimizer.scheduler import build_scheduler
        from hermit.agent.evolver.methods.skillopt_explore import tools as learned
        p = ctx.params
        total = int(p.get("total_steps") or 0)
        lr = build_scheduler(mode=p["lr_scheduler"] if total else "constant", max_lr=int(p["learning_rate"]),
                             min_lr=int(p["min_learning_rate"]), total_steps=max(total, 1)).get_lr(st["lr_steps"] + 1)
        text = [e for e in (patch or {}).get("edits", [])
                if "hermit-tools:" not in str(e.get("target", "")) + str(e.get("content", ""))]
        if len(text) > max(0, lr - 1):
            text = rank_and_select(skill, {"edits": text}, max_edits=max(0, lr - 1), update_mode="patch",
                                   meta_skill_context=meta).get("edits", [])[:max(0, lr - 1)] if lr > 1 else []
        old = learned.MARK.search(skill)
        mark = {"op": "replace", "target": learned.mark_line(learned.marked(skill)),
                "content": learned.mark_line(toolset)} if old else \
            {"op": "append", "content": learned.mark_line(toolset)}
        return {"reasoning": (patch or {}).get("reasoning", "tool changes"), "edits": [*text, mark]}

    # ---------- the session ----------
    def _explore(self, ctx, st: dict, skill: str) -> tuple[dict | None, dict]:
        from hermit.sandbox import read_regular
        p = ctx.params
        state = st["explore"]
        name = p.get("file", "ADAPTER.md")
        root = ctx.workspace.scratch / "explore"
        if root.exists():
            shutil.rmtree(root)
        for sub in ("skill", "evidence", "launches", "train", "task-info", "skills"):
            (root / sub).mkdir(parents=True)
        self._skills = self._learner_skills(ctx)
        (root / "skill" / Path(name).name).write_text(skill)
        if self.tools_on:                                   # the tools as they are, for the learner to edit
            (root / "adapter").mkdir()
            shutil.copyfile(ctx.workspace.adapter / "exports.yaml", root / "adapter" / "exports.yaml")
            if (ctx.workspace.adapter / "tools").is_dir():
                shutil.copytree(ctx.workspace.adapter / "tools", root / "adapter" / "tools")
            else:
                (root / "adapter" / "tools").mkdir()
        notes = ctx.workspace.state / "explore_notes.md"
        if notes.is_file():
            shutil.copyfile(notes, root / "notes.md")
        training = ctx.tools["training_tasks"](tests=bool(p.get("expose_train_tests", False)))
        size = int(training.get("step_size") or len(training["tasks"]))
        seeded = self._batch_ids(ctx)                      # a batch the Trainer ran before the step (seed_batch)
        # SkillOpt's batch this step: data.step_size, or what the split has left for the epoch's last step
        k = sum(1 for h in st["history"] if h.get("epoch") == ctx.progress.epoch)
        batch = min(size, max(0, len(training["tasks"]) - k * size)) or size
        cap = int(p["max_launches_per_step"]) if p.get("max_launches_per_step") is not None else batch
        cap = max(0, cap - len(seeded))                    # every rollout of the step counts: exactly the batch
        reserve = p.get("min_written_launches", "auto")
        if reserve in (None, "auto") and p.get("min_probe_launches") not in (None, "auto"):
            reserve = p["min_probe_launches"]                 # its former name
        reserve = (2 if cap >= 6 else 0) if reserve in (None, "auto") else int(reserve)
        most = p.get("max_written_launches", "auto")
        most = max(reserve, cap // 2) if most in (None, "auto") else max(reserve, int(most))
        records = [json.loads(f.read_text()) for f in
                   sorted(ctx.workspace.learning_material.glob("step_*/tasks/*.json"))]
        state["claude"] = bool(state.get("claude")) or any(claude_actor(r) for r in records)
        meta = st["meta"].get(str(ctx.progress.epoch - 1), "") if p.get("use_meta_skill", True) else ""
        self._evidence(ctx, st, root, meta, state["claude"])
        harness = Harness(self, ctx, root, training, cap, skill, state["claude"], state, reserve, most)
        prompt = self._prompt(ctx, st, root, harness, len(training["tasks"]), training.get("kind"), size, seeded)
        (ctx.workspace.output / "learner_prompt.md").write_text(prompt)
        result, usage, reprompts = self._session(ctx, root, prompt, harness.tools(), Path(training["view"]),
                                                 again=lambda: self._again(harness))
        self._usage += usage
        # what the session left of the step's launches: original tasks with the current skill (the epoch's next)
        unspent = harness.left()["probe_reserve_left"]
        filled = harness.fill(list(ctx.progress.remaining)) if harness.left()["launches_left"] > 0 else []
        warnings = []
        if filled:
            warnings.append(f"the session left {len(filled)} of the step's {cap} launches: filled with original "
                            f"tasks ({', '.join(filled[:10])})")
        if unspent:
            warnings.append(f"written-task reserve unspent: {unspent} of {harness.reserve} launches reserved for "
                            "written tasks were filled with original tasks")
        if harness.left()["launches_left"] > 0:
            warnings.append(f"{harness.left()['launches_left']} launches could not be filled (no training task left "
                            "to run)")
        for w in warnings:
            print(f"WARNING skillopt_explore step {ctx.progress.step}: {w}", file=sys.stderr, flush=True)
        said = read_regular(root / "report.md", limit=200_000)
        if said:
            (ctx.workspace.output / "learner_report.md").write_text(said)
        kept = read_regular(root / "notes.md", limit=200_000)
        if kept is not None:
            notes.write_text(kept)
        patch, problems = self.read_edits(root)
        self._tooled = self.tool_candidate(ctx, root, skill) if self.tools_on else None
        summary = {**harness.summary(), "step_size": size, "seeded": seeded, "reprompts": len(reprompts),
                   "filled": filled, "probe_shortfall": unspent, **({"warnings": warnings} if warnings else {}),
                   **({"tools": {k: self._tooled[k] for k in ("changes", "problems", "digest", "tools")}}
                      if self._tooled is not None else {}),
                   "remaining_at_start": len(ctx.progress.remaining),
                   "session": {"exit_code": result.exit_code, "failed": bool(result.extra.get("failed")),
                               "timed_out": bool(getattr(result, "timed_out", False))},
                   "edits": len(patch["edits"]) if patch else 0,
                   **({"edit_problems": problems[:10]} if problems else {}),
                   "train_order": [t["id"] for t in training["tasks"]]}
        summary["rollouts"]["seeded"] = len(seeded)
        summary["rollouts"]["filled"] = len([f for f in filled if f in harness.batch])
        if patch is not None:
            (ctx.workspace.output / "learner_edits.json").write_text(json.dumps(patch, ensure_ascii=False, indent=1))
        return patch, summary

    def _session(self, ctx, root: Path, prompt: str, tools: list, view: Path, again=None):
        """One learner CLI session in its own view of the run's sandbox: /w is `root` (writable), /w/train the
        training view and /w/task-info the task description (read-only, bound at /train and /task-info); nothing
        else of the run (no validation, no state, no material, no logs)."""
        from hermit.agent.base.interface import LoginFailed
        from hermit.agent.evolver.agent import AgentEvolver
        from hermit.environment import placed
        p = ctx.params
        backend = p.get("backend", "opencode")
        if not isinstance(p.get("web_search"), bool):
            raise ValueError("evolver.params.web_search must be set, true or false")
        settings = AgentEvolver.settings(self, ctx, backend)
        settings.update(log=ctx.workspace.output / f"learner-{backend}.jsonl",
                        timeout_s=float(p["session_timeout_s"]) if p.get("session_timeout_s") else None)
        box = None
        if ctx.sandbox is not None and ctx.sandbox.confines():
            # The read-only folders are bound beside /w and linked from it: a bind inside /w would be covered by the
            # session's own writable bind of its workspace.
            from hermit.sandbox import Bind
            for name in ("train", "task-info", "skills"):
                (root / name).rmdir()
                (root / name).symlink_to(f"/{name}")
            box = ctx.sandbox.view(binds=[Bind(root, "/w", True), Bind(view, "/train"),
                                          Bind(ctx.workspace.task_info, "/task-info"), Bind(self._skills, "/skills")],
                                   layout=(root, "/w"), framework=False)
            environment = placed(root, box)
        else:                                  # nothing confines the session (the run's sandbox off): copies
            shutil.copytree(view, root / "train", dirs_exist_ok=True)
            if ctx.workspace.task_info.is_dir():
                shutil.copytree(ctx.workspace.task_info, root / "task-info", dirs_exist_ok=True)
            shutil.copytree(self._skills, root / "skills", dirs_exist_ok=True)
            environment = placed(root, ctx.sandbox)
        usage, prompts = [], []
        try:
            result = self._cli(backend, settings, prompt, environment, tools)
            usage += list(result.usage or [])
            # The session ended: `again` says what it still has to do (its launches), told in the same session
            for _ in range(int(p.get("max_reprompts", 3) or 0) if again is not None else 0):
                if result.extra.get("login_failed") or (ctx.cancel is not None and ctx.cancel.is_set()):
                    break
                message = again()
                if not message:
                    break
                prompts.append(message)
                result = self._cli(backend, settings, message, environment, tools, session=result.session)
                usage += list(result.usage or [])
        finally:
            if box is not None:
                box.close()
        if result.extra.get("login_failed"):
            raise LoginFailed(f"learner {backend}: {result.extra.get('failure')}")
        return result, usage, prompts

    def _learner_skills(self, ctx) -> Path:
        """The learner's skills, shown read-only at /w/skills: write-task (how to write a probe, with templates) and,
        with `probe_guide`, the benchmark's own guide as probe-guide.md."""
        place = ctx.workspace.scratch / "learner_skills"
        if place.exists():
            shutil.rmtree(place)
        shutil.copytree(Path(__file__).resolve().parent / "skills", place,
                        ignore=shutil.ignore_patterns("__pycache__"))
        guide = ctx.params.get("probe_guide")
        if guide:
            path = Path(str(guide)).expanduser()
            path = path if path.is_absolute() or ctx.base is None else Path(ctx.base) / path
            if not path.is_file():
                raise ValueError(f"evolver.params.probe_guide: no file {path}")
            shutil.copyfile(path, place / "probe-guide.md")
        return place

    @staticmethod
    def _again(harness: "Harness") -> str | None:
        """What the session is told when it ended with launches left; None when none is."""
        left = harness.left()
        if left["launches_left"] <= 0:
            return None
        probes = left["probe_reserve_left"]
        return (f"This step is not done: {left['launches_left']} of its {harness.cap} launches remain"
                + (f", {probes} of them reserved for your written tasks" if probes else "") + ". A step "
                "launches exactly its number of tasks; your edits are read only once they are all launched. "
                + ("Write and register training tasks for your open hypotheses (register_task) and launch them, "
                   if probes else "")
                + "launch the rest (original tasks or your written tasks with the current skill, or candidate tests: "
                "budget() "
                "says what is left), update notes.md, edits.json"
                + " and tool_edits.json" * bool(getattr(harness.evolver, "tools_on", False))
                + " and report.md, then finish.")

    @staticmethod
    def _cli(backend: str, settings: dict, prompt: str, environment, tools: list, session: str | None = None):
        """The learner's CLI (a Base Agent, hermit.agent.base) run once with the harness as its MCP tools; with
        `session`, that session resumed."""
        from hermit.agent.base.interface import make
        return make(backend, settings).run(prompt, environment=environment, tools=tools, session=session)

    @staticmethod
    def read_edits(root: Path) -> tuple[dict | None, list[str]]:
        """edits.json as SkillOpt's patch ({"edits": [...], "reasoning": ...}): its usable edits (op one of append,
        insert_after, replace, delete; content text; target text, required but for append), and what was wrong."""
        from hermit.sandbox import read_regular
        text = read_regular(root / "edits.json", limit=2_000_000)
        if text is None:
            return None, ["no edits.json"]
        try:
            data = json.loads(text)
        except ValueError as exc:
            return None, [f"edits.json is no JSON: {exc}"]
        items = data.get("edits") if isinstance(data, dict) else data
        if not isinstance(items, list):
            return None, ["edits.json holds no list of edits"]
        edits, problems = [], []
        for i, e in enumerate(items):
            if not isinstance(e, dict):
                problems.append(f"edit {i}: not an object")
                continue
            op, content, target = e.get("op"), e.get("content", ""), e.get("target", "")
            if op not in OPS:
                problems.append(f"edit {i}: op {op!r} (append, insert_after, replace or delete)")
            elif not isinstance(content, str) or not isinstance(target, str):
                problems.append(f"edit {i}: content and target are text")
            elif op in ("replace", "delete", "insert_after") and not target.strip():
                problems.append(f"edit {i}: {op} needs a target (text of the current skill)")
            elif op != "delete" and not content.strip():
                problems.append(f"edit {i}: no content")
            else:
                edits.append({"op": op, "target": target, "content": content,
                              **{k: e[k] for k in ("rationale", "evidence") if isinstance(e.get(k), str)}})
        if not edits:
            return None, problems or ["no edit"]
        reasoning = str(data.get("rationale") or data.get("reasoning") or "") if isinstance(data, dict) else ""
        return {"reasoning": reasoning, "edits": edits}, problems

    # ---------- what the learner reads ----------
    def _evidence(self, ctx, st: dict, root: Path, meta: str, claude: bool) -> None:
        """evidence/step_NNNN/: every earlier step's batch (and this step's seed batch, if any), each run rendered as
        SkillOpt's reflection reads it; context.md (SkillOpt's step buffer, the meta skill); history.json (each earlier
        step's gate outcome and launches; validation only as the gate's aggregate scores)."""
        from skillopt.engine.trainer import _format_step_buffer
        p = ctx.params
        ev = root / "evidence"
        material = ctx.workspace.learning_material
        steps = sorted(d for d in material.glob("step_*") if d.is_dir() and (d / "tasks").is_dir())
        for d in steps:
            out = ev / d.name
            out.mkdir(exist_ok=True)
            rows = []
            for f in sorted((d / "tasks").glob("*.json")):
                r = json.loads(f.read_text())
                if unscored_cause(r) is not None:
                    rows.append({"id": r["id"], "unscored": unscored_cause(r)})
                    continue
                judge = r.get("judge") or {}
                success = float(p.get("success_score", 1.0))
                rows.append({"id": r["id"], "score": judge.get("score"),
                             "hard": int(float(judge.get("score") or 0) >= success),
                             "feedback": str(judge.get("feedback") or "")[:800], "file": f"{_safe(r['id'])}.md"})
                head = (f"# {r['id']} (step {d.name[5:].lstrip('0') or 0})\n\nscore: {judge.get('score')}\n"
                        f"judge feedback:\n{judge.get('feedback') or ''}\n\ntask: "
                        f"{clip_middle(task_text(r.get('input') or {}), 3000)}\n\n")
                (out / f"{_safe(r['id'])}.md").write_text(head + render(r, d, p, claude or claude_actor(r)))
            (out / "summary.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1))
        (ev / "context.md").write_text(
            "# What SkillOpt's reflection is also given\n\n## Earlier steps of this epoch (step buffer)\n\n"
            + (_format_step_buffer(st["buffer"]) or "(none)") + "\n\n## Meta skill (from the last epoch)\n\n"
            + (meta or "(none)") + "\n")
        keep = ("step", "epoch", "action", "proposal", "rollout_hard", "selection_hard", "current_score",
                "best_score", "best_step", "slow_update")
        launches = {s["step"]: {k: v for k, v in s.items() if k not in ("step", "epoch")}
                    for s in st["explore"]["steps"]}
        history = [{**{k: h[k] for k in keep if k in h}, **({"launches": launches[h["step"]]}
                                                             if h.get("step") in launches else {})}
                   for h in st["history"]]
        (ev / "history.json").write_text(json.dumps(history, ensure_ascii=False, indent=1, default=str))

    @staticmethod
    def _registry_text(harness: Harness) -> str:
        """The registry's active written tasks, each with its last scores in the batch, for the prompt."""
        rows = []
        for name, entry in sorted(harness.registry.items()):
            if entry.get("retired"):
                continue
            v = entry["versions"][entry["active"] - 1]
            scores = [r["reward"] for r in v["results"] if r.get("batch")][-5:]
            easy = len(scores) >= 2 and all(x >= 1.0 for x in scores)
            rows.append(f"`{v['id']}` (base {v['spec']['base_task']}; batch scores so far: "
                        f"{', '.join(f'{x:.0f}' for x in scores) or 'none'}"
                        + ("; always solved: too easy, make it harder or retire it" if easy else "") + ")")
        return ("Your written tasks so far (active): " + "; ".join(rows) + ".") if rows else \
            "You have written no training task yet."

    def _prompt(self, ctx, st: dict, root: Path, harness: Harness, n_train: int, kind: str | None, size: int,
                seeded: list) -> str:
        from skillopt.optimizer.scheduler import build_scheduler
        p = ctx.params
        total = int(p.get("total_steps") or 0)
        lr = build_scheduler(mode=p["lr_scheduler"] if total else "constant", max_lr=int(p["learning_rate"]),
                             min_lr=int(p["min_learning_rate"]), total_steps=max(total, 1)).get_lr(st["lr_steps"] + 1)
        values = {"step": ctx.progress.step, "epoch": ctx.progress.epoch,
                  "epoch_end": " (the last of its epoch)" if ctx.progress.is_epoch_end else "",
                  "skill": f"skill/{Path(p.get('file', 'ADAPTER.md')).name}", "cap": harness.cap,
                  "edit_budget": lr, "n_train": n_train, "step_size": size, "probe_reserve": harness.reserve,
                  "written_most": harness.most, "originals": harness.cap - harness.reserve,
                  "registry": self._registry_text(harness),
                  "remaining": ", ".join(ctx.progress.remaining) or "(none: every training task has run this epoch)",
                  "tools": TOOLS_TEXT if self.tools_on else "",
                  "guide": ("`skills/probe-guide.md` is this benchmark's guide to probes: read it too."
                            if (self._skills / "probe-guide.md").is_file() else ""),
                  "seeded": (f"This step's batch already holds {len(seeded)} tasks the Trainer ran first "
                             f"(evidence/step_{ctx.progress.step:04d}/); your cap counts them.") if seeded else "",
                  "kind": ("tasks in their own environments (Harbor task directories): a written task's check runs "
                           "inside the task's environment after the agent, like its tests; `files` are put in the "
                           "agent's working directory")
                  if kind == "environment" else
                  ("tasks given as text (rows): a written task's instruction replaces the task's question; its check "
                   "reads the agent's final answer from the file $PROBE_OUTPUT (and $PROBE_WORKSPACE, the agent's "
                   "working directory, when there is one); `files` are not available")}
        text = (Path(self.directory) / p.get("prompt", "EXPLORE.md")).read_text()
        for key, value in values.items():
            text = text.replace("{" + key + "}", str(value))
        return text
