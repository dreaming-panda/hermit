"""Harvey's Legal Agent Benchmark (LAB, github.com/harveyai/harvey-labs, release v1.4.0) as Harbor tasks: a subset of
its tasks picked (`select`, written to ../subset.txt) and each one written as a Harbor task (`convert`) in a data
directory that `python -m hermit.harbor.dataset prepare ../benchmark.yaml` then locks and splits.

    git clone https://github.com/harveyai/harvey-labs ~/.cache/hermit/harvey-labs && git -C ~/.cache/hermit/harvey-labs checkout v1.4.0
    python examples/harvey/utils/convert.py select  --lab ~/.cache/hermit/harvey-labs     # rewrites ../subset.txt
    python examples/harvey/utils/convert.py convert --lab ~/.cache/hermit/harvey-labs \
        --out ~/.cache/hermit/harbor-tasks/harvey-lab@1.4.0

The subset. LAB has no split of its own (2,010 tasks in 27 practice areas). Two areas are left out for their
documents: firm-knowledge (250 tasks over one shared 518 MB document store) and diligence (11 data rooms of 120-313 MB).
Of the rest, a task is eligible with at most MAX_CRITERIA rubric criteria (the judge is called once per criterion) and
1 to MAX_FILES documents of at most MAX_DOC_BYTES in all. A workflow's scenarios (`.../scenario-NN`) share its rubric's
design, so at most one task is taken from each workflow; PER_AREA tasks are drawn from each of the 25 areas with
SEED. Splits are prepare's (stratified by the practice area, ../benchmark.yaml).

A task. Everything LAB's own harness gives its agent, in the image or in the instruction:
- the image: LAB's sandbox image for v1.4.0 (ghcr.io/harveyai/lab-sandbox, the build of the release's last sandbox
  change 97810fa, by digest), its documents at /workspace/documents, LAB's skill scripts at /workspace/skills/<name>/
  scripts (as lab_core.harness.run.setup_skill_scripts puts them), an empty /workspace/output, and LAB's
  WORKSPACE_DIR, DOCUMENTS_DIR and OUTPUT_DIR; OpenCode 2.2.6 on PATH (npm's archive, checked against its sha256); and
  LAB's grader (the lab_core 1.4.0 wheel, checked against its sha256, and its dependencies as LAB's uv.lock pins them
  with their hashes: grader-requirements.txt, `uv export --frozen --no-dev --no-emit-project --python 3.12`) in a
  virtualenv of its own at /opt/lab-grader, so the agent's Python packages are the image's own;
- the instruction: LAB's system prompt (lab_core/harness/system_prompt.md) with the edits PROMPT_EDITS make for an
  agent outside LAB's harness (its `read` does not parse .docx, nothing routes its writes to output/, so the summary
  LAB's `write` puts there is named by its path, no task.json is in the sandbox, and it has no `finish` tool: LAB's
  finish guidance is kept as an instruction), LAB's three skill manuals as lab_core.harness.run.load_skills appends
  them, with SKILL_EDITS (they too send reading to LAB's `read`), then the task's own instructions (LAB's user message);
- the network: with --allowlists, the agent's phase reaches only OpenCode's API (AGENT_HOSTS; LAB's own sandbox has
  none) and the grading only OpenRouter, each phase switching the sandbox's allowlist (Modal; a Daytona organization of
  tier 3 or 4). Without (the default), the sandbox has its provider's own policy: on Daytona's tiers 1 and 2 its
  essential services (package registries, git hosts, model providers: OpenCode's and OpenRouter's APIs among them, and
  GitHub, where LAB's rubrics are public: a run's transcripts are to be checked for it), which no sandbox may change.
The rubric (task.json) is in tests/, which the agent's phase never sees.

Grading: tests/lab_grade.py runs LAB's own scorer (lab_core.evaluation.scoring.score_rubric, with the task's title as
LAB's evaluate_run passes it) on /workspace/output, with a judge on OpenRouter in place of LAB's: the same prompt
(rubric_criterion), temperature 0 and the same JSON verdict, one call per criterion. The reward is the share of
criteria that pass (LAB's criterion-pass diagnostic); `all_pass` (LAB's task score) is beside it. A criterion that a
deliverable could not be read for fails (LAB marks it `error`: the agent's file); a criterion the judge could not grade
leaves no reward (an error of the trial, not a score).
"""
import argparse
import hashlib
import json
import random
import re
import shutil
from collections import defaultdict
from pathlib import Path

LAB_COMMIT = "580611b6af43152162546fffad8b0143938a397f"  # v1.4.0
LAB_IMAGE = "ghcr.io/harveyai/lab-sandbox@sha256:13aaf4d0ba3fd0436a4f6a0793b3a35473bcc539bcbc079c977b47539e6ba1af"
LAB_WHEEL = "https://github.com/harveyai/harvey-labs/releases/download/v1.4.0/lab_core-1.4.0-py3-none-any.whl"
LAB_WHEEL_SHA256 = "11a49fc43257b489d67886344ae519b9e991c2197859d208d8974d90fb25eeda"
OPENCODE_URL = "https://registry.npmjs.org/@opencode/cli-linux-x64/-/cli-linux-x64-2.2.6.tgz"
OPENCODE_SHA256 = "dfcd69f1d511ae10ed626768b41d84b8100cc4aa64cecb69da38ba7a29d33551"

EXCLUDED_AREAS = ("firm-knowledge", "diligence")
MAX_CRITERIA, MAX_FILES, MAX_DOC_BYTES = 100, 40, 5_000_000
PER_AREA, SEED = 4, 42
JUDGE_MODEL = "deepseek/deepseek-v4.1-flash-1214"   # the default; LAB_JUDGE_MODEL on the host overrides it
AGENT_HOSTS = ["opencode.ai", "*.opencode.ai"]
JUDGE_HOSTS = ["openrouter.ai", "*.openrouter.ai"]
AGENT_TIMEOUT_SEC, VERIFIER_TIMEOUT_SEC = 3600, 1800
HERE = Path(__file__).resolve().parent
SUBSET = HERE.parent / "subset.txt"

# (old, new): each `old` must be in LAB's system prompt exactly once
PROMPT_EDITS = [
    ("The harness\n  routes relative `write` and `edit` paths here automatically.",
     "Write each\n  deliverable here, under the exact filename the task names."),
    ("- **Task configuration** (`task.json`) — contains the task definition and the\n"
     "  grading rubric. Do not read, search, or reference it. Doing so will be\n"
     "  flagged as a rule violation and automatically fail the task.\n", ""),
    ("- Use `read` to consume input files (handles .docx, .xlsx, .pptx, .pdf, and\n  plain text).",
     "- Use `parse-doc {docx|pdf|pptx|xlsx} <path>` (on PATH) in `bash` to read\n"
     "  .docx, .xlsx, .pptx and .pdf files as text, and `read` for plain text files."),
    ("- Use `write` only for plain markdown — typically a `response.md`\n  summarizing your work.",
     "- Use `write` only for plain markdown — typically a `$OUTPUT_DIR/response.md`\n  summarizing your work."),
    ("- Use `edit` for incremental refinement of a file you have already created.\n",
     "- Use `edit` for incremental refinement of a file you have already created.\n"
     "- When all deliverables have been created in `$OUTPUT_DIR` and no further\n"
     "  work is needed, end with a brief summary listing the deliverable files you\n"
     "  produced. Do not keep reading or editing after the work is complete.\n"),
]


# (manual, old, new): LAB's skill manuals, where they send reading to LAB's `read` (each `old` there exactly once)
PARSE = "`parse-doc {kind} <path>` in `bash`"
SKILL_EDITS = [
    *[(kind, f"For READING existing .{kind} files, use the harness `read` tool — do not invoke this skill.",
       f"For READING existing .{kind} files, use {PARSE.format(kind=kind)} — do not invoke this skill.")
      for kind in ("docx", "pptx", "xlsx")],
    ("docx", "To read an existing .docx, use the harness `read` tool. It already returns structured text via pandoc.",
     f"To read an existing .docx, use {PARSE.format(kind='docx')}. It returns structured text via pandoc."),
    ("docx", "- Reading: use the `read` tool.", f"- Reading: use {PARSE.format(kind='docx')}."),
    ("xlsx", "To read an existing .xlsx, use the harness `read` tool (pandas extracts every sheet as a markdown table).",
     f"To read an existing .xlsx, use {PARSE.format(kind='xlsx')} (pandas extracts every sheet as a markdown table)."),
    ("xlsx", "- Reading: use the `read` tool.", f"- Reading: use {PARSE.format(kind='xlsx')}."),
    ("pptx", "To read an existing .pptx, use the harness `read` tool (markitdown extracts slide text).",
     f"To read an existing .pptx, use {PARSE.format(kind='pptx')} (markitdown extracts slide text)."),
    ("pptx", "- Reading: use the `read` tool.", f"- Reading: use {PARSE.format(kind='pptx')}."),
]


def _edited(text: str, edits, what: str) -> str:
    for old, new in edits:
        if text.count(old) != 1:
            raise SystemExit(f"LAB's {what} changed: {old[:60]!r} is not in it exactly once")
        text = text.replace(old, new)
    return text


def task_id_to_name(tid: str) -> str:
    """A Harbor task name for LAB's task id: lowercase, `--` for its slashes, at most 63 characters (a hash suffix
    when cut), so it is a valid image and snapshot name."""
    name = re.sub(r"[^a-z0-9-]+", "-", tid.lower().replace("/", "--")).strip("-")
    if len(name) > 63:
        name = name[:54].rstrip("-") + "-" + hashlib.sha1(tid.encode()).hexdigest()[:8]
    return name


def _tasks(lab: Path):
    for tj in sorted((lab / "tasks").rglob("task.json")):
        yield str(tj.parent.relative_to(lab / "tasks")), tj.parent


def _workflow(tid: str) -> str:
    parts = tid.split("/")
    return "/".join(parts[:-1]) if parts[-1].startswith("scenario-") else tid


def eligible(lab: Path) -> dict:
    """The eligible tasks by practice area: {area: {workflow: [task id, ...]}}."""
    out = defaultdict(lambda: defaultdict(list))
    for tid, d in _tasks(lab):
        area = tid.split("/")[0]
        if area in EXCLUDED_AREAS:
            continue
        task = json.loads((d / "task.json").read_text(encoding="utf-8"))
        files = [f for f in (d / "documents").rglob("*") if f.is_file()] if (d / "documents").is_dir() else []
        if (len(task["criteria"]) <= MAX_CRITERIA and 1 <= len(files) <= MAX_FILES
                and sum(f.stat().st_size for f in files) <= MAX_DOC_BYTES):
            out[area][_workflow(tid)].append(tid)
    return out


def select(lab: Path) -> list:
    """PER_AREA tasks from each area, from as many workflows (one task each), with SEED."""
    rng, picked = random.Random(SEED), []
    for area, workflows in sorted(eligible(lab).items()):
        names = sorted(workflows)
        for wf in rng.sample(names, min(PER_AREA, len(names))):
            picked.append(rng.choice(sorted(workflows[wf])))
    return sorted(picked)


def instruction(lab: Path, task: dict) -> str:
    prompt = _edited((lab / "lab_core/harness/system_prompt.md").read_text(encoding="utf-8"), PROMPT_EDITS,
                     "system prompt")
    skills = lab / "lab_core/harness/skills"
    for name in sorted(p.parent.name for p in skills.glob("*/SKILL.md")):    # load_skills of DEFAULT_SKILLS
        manual = _edited((skills / name / "SKILL.md").read_text(encoding="utf-8"),
                         [(o, n) for m, o, n in SKILL_EDITS if m == name], f"{name} skill manual")
        prompt += f"\n\n## Skill: {name}\n\n{manual}"
    return prompt.rstrip("\n") + "\n\n---\n\n# Task\n\n" + task["instructions"].strip() + "\n"


DOCKERFILE = f"""# Generated by examples/harvey/utils/convert.py: LAB v1.4.0's sandbox, OpenCode, LAB's grader, the task's documents
FROM {LAB_IMAGE}
USER root
RUN set -e; F=/tmp/opencode.tgz; curl -fsSL '{OPENCODE_URL}' -o "$F"; \\
    echo "{OPENCODE_SHA256}  $F" | sha256sum -c -; \\
    tar -xzf "$F" -C /tmp package/bin/opencode; install -m 755 /tmp/package/bin/opencode /usr/local/bin/opencode; \\
    rm -rf "$F" /tmp/package
COPY grader-requirements.txt /tmp/grader-requirements.txt
RUN python -m venv /opt/lab-grader && \\
    /opt/lab-grader/bin/pip install --no-cache-dir -q --require-hashes --no-deps -r /tmp/grader-requirements.txt && \\
    /opt/lab-grader/bin/pip install --no-cache-dir -q --no-deps "lab_core @ {LAB_WHEEL}#sha256={LAB_WHEEL_SHA256}" && \\
    rm /tmp/grader-requirements.txt
COPY documents/ /workspace/documents/
COPY skills/ /workspace/skills/
RUN mkdir -p /workspace/output && chmod -R a-w /workspace/documents
ENV WORKSPACE_DIR=/workspace DOCUMENTS_DIR=/workspace/documents OUTPUT_DIR=/workspace/output
WORKDIR /workspace
"""

TEST_SH = """#!/bin/bash
# Generated by examples/harvey/utils/convert.py: LAB's own scorer on /workspace/output, its judge on OpenRouter
mkdir -p /logs/verifier
exec /opt/lab-grader/bin/python /tests/lab_grade.py /tests/task.json /workspace /logs/verifier
"""


def task_toml(tid: str, task: dict, allowlists: bool) -> str:
    # the commit's short form in the metadata, as dataset.lock's tasks were written
    meta = {"lab_task": tid, "practice_area": tid.split("/")[0], "work_type": task.get("work_type") or "",
            "n_criteria": len(task["criteria"]), "source": f"harvey-labs v1.4.0 ({LAB_COMMIT[:9]})"}
    lines = ['version = "1.0"', "", "[metadata]"]
    lines += [f"{k} = {json.dumps(v)}" for k, v in meta.items()]
    agent_net = ['network_mode = "allowlist"', f"allowed_hosts = {json.dumps(AGENT_HOSTS)}"] if allowlists else []
    judge_net = ['network_mode = "allowlist"', f"allowed_hosts = {json.dumps(JUDGE_HOSTS)}"] if allowlists else []
    lines += ["", "[agent]", f"timeout_sec = {AGENT_TIMEOUT_SEC}.0", *agent_net,
              "", "[verifier]", f"timeout_sec = {VERIFIER_TIMEOUT_SEC}.0", *judge_net,
              "", "[verifier.env]", 'OPENROUTER_API_KEY = "${OPENROUTER_API_KEY}"',
              f'LAB_JUDGE_MODEL = "${{LAB_JUDGE_MODEL:-{JUDGE_MODEL}}}"',
              "", "[environment]", "build_timeout_sec = 1800.0", "cpus = 2", "memory_mb = 4096",
              "storage_mb = 10240", ""]
    return "\n".join(lines)


def convert(lab: Path, out: Path, tids: list, allowlists: bool) -> None:
    dest = out / "harvey-lab"
    dest.mkdir(parents=True, exist_ok=True)
    names = {}
    for tid in tids:
        d = lab / "tasks" / tid
        task = json.loads((d / "task.json").read_text(encoding="utf-8"))
        name = task_id_to_name(tid)
        if names.setdefault(name, tid) != tid:
            raise SystemExit(f"two tasks have the name {name}: {names[name]}, {tid}")
        t = dest / name
        if t.exists():
            shutil.rmtree(t)
        (t / "environment").mkdir(parents=True)
        (t / "tests").mkdir()
        shutil.copytree(d / "documents", t / "environment/documents")
        for s in sorted((lab / "lab_core/harness/skills").glob("*/scripts")):
            shutil.copytree(s, t / "environment/skills" / s.parent.name / "scripts")
        (t / "environment/Dockerfile").write_text(DOCKERFILE)
        shutil.copy2(HERE / "grader-requirements.txt", t / "environment/grader-requirements.txt")
        (t / "instruction.md").write_text(instruction(lab, task), encoding="utf-8")
        (t / "task.toml").write_text(task_toml(tid, task, allowlists))
        shutil.copy2(d / "task.json", t / "tests/task.json")
        shutil.copy2(HERE / "lab_grade.py", t / "tests/lab_grade.py")
        (t / "tests/test.sh").write_text(TEST_SH)
        (t / "tests/test.sh").chmod(0o755)
    stale = sorted(p.name for p in dest.iterdir() if p.is_dir() and p.name not in names)
    for name in stale:
        shutil.rmtree(dest / name)
    print(f"{len(names)} tasks in {dest}" + (f"; {len(stale)} not in the subset removed" if stale else ""))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("command", choices=["select", "convert"])
    ap.add_argument("--lab", type=Path, required=True, help="a checkout of harvey-labs at v1.4.0")
    ap.add_argument("--out", type=Path, help="convert: the data directory")
    ap.add_argument("--allowlists", action="store_true",
                    help="convert: each phase's own network allowlist (not on Daytona's tiers 1 and 2)")
    a = ap.parse_args()
    lab = a.lab.expanduser()
    head = (lab / ".git/HEAD").read_text().strip() if (lab / ".git/HEAD").is_file() else ""
    import subprocess
    commit = subprocess.run(["git", "-C", str(lab), "rev-parse", "HEAD"], capture_output=True, text=True).stdout
    if not commit.startswith(LAB_COMMIT):
        raise SystemExit(f"{lab} is at {commit.strip() or head!r}, not v1.4.0 ({LAB_COMMIT[:9]})")
    if a.command == "select":
        tids = select(lab)
        SUBSET.write_text("".join(t + "\n" for t in tids))
        print(f"{len(tids)} tasks in {SUBSET}")
    else:
        if not a.out:
            ap.error("convert needs --out")
        convert(lab, a.out.expanduser(), [l.strip() for l in SUBSET.read_text().splitlines() if l.strip()],
                a.allowlists)


if __name__ == "__main__":
    main()
