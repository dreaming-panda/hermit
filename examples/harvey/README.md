# Harvey's Legal Agent Benchmark (LAB v1.4.0) in Daytona CPU sandboxes

[LAB](https://github.com/harveyai/harvey-labs) (Harvey's Legal Agent Benchmark, release v1.4.0) asks an agent for
legal work products (memos, redlines and markups, term sheets, schedules, as .docx and .xlsx) from a matter's
documents. Each task is graded against its own rubric: pass/fail criteria (a median of 56) on the facts, figures,
dates, clauses and issues the work product must get right, one LLM-judge call each. Here each task is a Harbor task in
a Daytona sandbox, graded by LAB's own scorer with an open-weight judge on OpenRouter in place of LAB's.

**Known limitations.** The grader runs in the agent's container (below), and on Daytona Tier 1-2 the agent can reach
GitHub, where LAB's rubrics are public (see Network). Until both are closed, results need a transcript audit: for
requests to LAB's repository or its rubrics, and for changes to the grader's files.

**Upstream licence.** LAB is MIT-licensed (Copyright (c) 2026 Harvey AI); the tasks' documents, rubrics, prompts and
skill scripts are LAB's.

| | |
|---|---|
| Tasks | 100 of LAB's 2,010 (`subset.txt`): 4 from each of 25 practice areas, at most one a workflow |
| Split | 20 / 10 / 70 (2:1:7, seed 42, stratified by practice area); smoke: a .docx memo (30 criteria), an .xlsx schedule (61) |
| Reward | the share of the task's criteria that pass (LAB's criterion-pass rate); LAB's all-pass score (`all_pass`) beside it |
| Judge | `deepseek/deepseek-v4.1-flash-1214` on OpenRouter (`LAB_JUDGE_MODEL` on the host changes it); LAB's own are Claude Sonnet 4.6 and GPT-5.5 |
| Agent | OpenCode 2.2.6, DeepSeek V4.1 Flash (medium) on OpenCode Go, 3,600 s a task, 16 sandboxes at once |
| Sandbox | LAB's sandbox image for v1.4.0 (by digest), 2 CPUs, 4 GB, 10 GB disk; the verifier 1,800 s |

| file | what |
|---|---|
| `benchmark.yaml` | the task set (`harvey-lab@1.4.0`, its split) and the Daytona settings the configs share |
| `baseline_opencode_go.yaml` | no adapter, the 70 test tasks |
| `skillopt_opencode_go.yaml` | SkillOpt in the paper's protocol, as `../labbench/modal/` (4 epochs, a strict gate on the mean reward, the slow update on 15 tasks) |
| `utils/convert.py` | `select` (`subset.txt`), `convert` (the Harbor tasks) |
| `utils/lab_grade.py` | the grader, copied into each task's `tests/` |
| `utils/grader-requirements.txt` | LAB's grader dependencies as LAB's `uv.lock` pins them, with their hashes |
| `utils/task-info/` | the benchmark as the learner is told about it |

## Data

```bash
git clone https://github.com/harveyai/harvey-labs ~/.cache/hermit/harvey-labs
git -C ~/.cache/hermit/harvey-labs checkout v1.4.0
python examples/harvey/utils/convert.py select  --lab ~/.cache/hermit/harvey-labs     # rewrites subset.txt
python examples/harvey/utils/convert.py convert --lab ~/.cache/hermit/harvey-labs \
    --out ~/.cache/hermit/harbor-tasks/harvey-lab@1.4.0
python -m hermit.harbor.dataset prepare examples/harvey/benchmark.yaml
```

`convert.py` refuses a checkout that is not at v1.4.0 (`580611b6af43152162546fffad8b0143938a397f`). Harbor here is 0.28 with Daytona's and Modal's
clients, in a venv of its own (`~/.cache/hermit/harbor-venv-cloud`). The keys come from the environment:
`OPENCODE_API_KEY` (the agent), `DAYTONA_API_KEY` (the sandboxes), `OPENROUTER_API_KEY` (the judge, passed to the
verifier only).

**The subset** (`select`). LAB has no split of its own: 2,010 tasks in 27 practice areas. Two areas are left out for
their documents: firm-knowledge (250 tasks over one shared 518 MB document store) and diligence (11 data rooms of
120-313 MB). Of the rest, a task is eligible with at most 100 rubric criteria (one judge call each) and 1 to 40
documents of at most 5 MB in all. A workflow's scenarios share its rubric's design, so at most one task is taken from
each workflow; 4 tasks are drawn from each of the 25 areas with seed 42.

## A task

- `environment/`: LAB's sandbox image (`ghcr.io/harveyai/lab-sandbox`, the build of the release's last sandbox change,
  by digest), the task's documents at `/workspace/documents` (read-only), LAB's skill scripts at
  `/workspace/skills/<name>/scripts`, an empty `/workspace/output`, LAB's `WORKSPACE_DIR`, `DOCUMENTS_DIR` and
  `OUTPUT_DIR`; OpenCode 2.2.6 on PATH (npm's archive, sha256-checked); LAB's grader (the `lab_core` 1.4.0 wheel,
  sha256-checked, and its pinned dependencies) in a virtualenv of its own at `/opt/lab-grader`, so the agent's Python
  packages are the image's own.
- **The grader is in the agent's image.** `/opt/lab-grader` is built into the image the agent runs in, the image runs
  as root (`USER root`), and the verifier runs in the same sandbox after the agent's phase (no
  `environment_mode = "separate"`). An agent could change the grader or its dependencies; nothing here checks for that,
  so audit the transcripts for writes under `/opt/lab-grader` or `/tests`. The fix is a separate verifier, as
  `../secrtl/` and `../cybergym_patch/` have: a fresh container that gets only `/workspace/output` as Harbor's artifact.
- `instruction.md`: LAB's system prompt, edited for an agent outside LAB's harness (`PROMPT_EDITS`: OpenCode's `read`
  does not parse .docx, so `parse-doc` in `bash` does; nothing routes its writes to `output/`; no `task.json` in the
  sandbox; no `finish` tool, so LAB's finish guidance stays as an instruction), LAB's three skill manuals (with the
  same edit, `SKILL_EDITS`), then the task's own instructions.
- `tests/` (the verifier's only): `task.json` (the rubric), `lab_grade.py`, `test.sh`.

**Grading** (`utils/lab_grade.py`, in the task's sandbox after the agent's phase): links in `/workspace/output` are
removed first, then LAB's own scorer (`lab_core.evaluation.scoring.score_rubric`, with the task's title as LAB's
`evaluate_run` passes it) runs on the output with the OpenRouter judge: LAB's prompt (`rubric_criterion`), its strict
JSON verdict, temperature 0, reasoning off, one call per criterion, 8 at once, each retried as LAB retries its judge.
LAB's LLM matching of a misnamed deliverable runs its own prompt on the same judge. The judge must answer one probe call
before any criterion is scored. `/logs/verifier/scores.json` is LAB's `scores.json` with the judge's calls, tokens and
cost; `reward.json` holds `reward`, `all_pass`, `n_criteria`, `n_passed` and `judge_cost_usd`. The judge is paid per
call (OpenRouter).

**`judge_failed`, `grader_failed`.** A criterion LAB marks `error` because a deliverable could not be read fails: the
file is the agent's. So does one the judge refused or answered without a verdict (a request the provider rejected for
what it held, a deliverable too long for the judge's context): what the agent wrote can cause it (`n_judge_refused` in
scores.json). A criterion the judge's provider could not serve after its retries (rate limits, outages, timeouts; or a
misnamed deliverable it could not match for the same reason) writes `reward.json` with `judge_failed` (the count) and
no `reward`; a grading that failed otherwise (LAB's scorer, pandoc, the key) writes `grader_failed: 1` and no
`reward`. Hermit reads a verdict with no `reward` as the trial's infrastructure, not a score of 0: the task runs again
in a fresh sandbox (`environment.harbor.infra_retries`, 2 by default), and one that stays so is unscored: left out of
`hermit eval`'s `mean_score`, counted (`unscored`), and in `mean_all` as 0; compare arms paired, on the tasks scored in
each (`python -m hermit.harbor.report --paired`). A verifier that runs out of its time is infrastructure as well
(`verifier_timeout: infra`): grading is LLM calls, though a long deliverable makes them longer, so give `mean_all`
and the unscored count beside every figure.

## Network

LAB's own sandbox has no network. On Daytona, a sandbox of an organization below Tier 3 has the provider's own policy,
which no sandbox may change, per phase or at all: Tiers 1 and 2 reach Daytona's essential services (package
registries, git hosts, model providers; OpenCode's and OpenRouter's APIs among them). So the tasks set no network of
their own here, and the agent's phase reaches whatever that policy allows. GitHub is among it, and LAB's rubrics are
public there: check a run's transcripts for it. `convert.py --allowlists` writes each phase its own allowlist (the
agent: `opencode.ai`, `*.opencode.ai`; the verifier: `openrouter.ai`, `*.openrouter.ai`), each phase switching the
sandbox's allowlist; that needs a provider that allows it (Modal, or a Daytona organization of Tier 3 or 4).

## Runs

```bash
export OPENCODE_API_KEY=...  DAYTONA_API_KEY=...  OPENROUTER_API_KEY=...
hermit eval  --config examples/harvey/baseline_opencode_go.yaml --adapter none \
    data.test=splits/smoke.txt trainer.run_name=opencode-go-smoke     # two tasks first
hermit eval  --config examples/harvey/baseline_opencode_go.yaml --adapter none
hermit train --config examples/harvey/skillopt_opencode_go.yaml        # again to resume
hermit eval  --config examples/harvey/skillopt_opencode_go.yaml --adapter final
```

SkillOpt (`skillopt_opencode_go.yaml`): 20 training tasks, all in one step an epoch, 4 epochs, reflection minibatches
of 8, at most 4 edits a step decaying to 2, a strict validation gate on the mean reward over the 10 validation tasks,
from the second epoch the slow update (15 training tasks) and the meta skill. A rollout counts as a success, for the
analysts and the slow update, when every criterion passes. The learner is the acting model, one text-only OpenCode
session a call; the skill starts empty (the prompt-only template's `ADAPTER.md`). It sets no time limit
(`hours: null`: it runs its epochs to the end).

There is no GEPA config here: only the baseline and SkillOpt were set up for LAB. One would follow
`../secrtl/gepa_opencode_go.yaml` (GEPA's defaults, a hard stop in hours); note that each rollout's grading is paid
judge calls.
