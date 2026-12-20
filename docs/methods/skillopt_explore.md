# SkillOpt Explore

SkillOpt Explore is [SkillOpt](skillopt.md) with an experimenting learner. Each step, in place of SkillOpt's
minibatch reflection and patch merge, an agentic CLI session reads the training data and the step's results, writes
training tasks of its own that target the failures it finds, decides which original and written tasks to run, and
then writes SkillOpt's patch. Its written tasks are training data: calibrated before they are kept, scored by their
checks in the step's batch, and kept for every later step.
The rest of each step is SkillOpt's, unchanged: its update path, validation gate, slow update, meta skill, finalization
and budgets.

## Setup

```bash
python -m pip install -e . --group skillopt
```

Select `evolver.name: skillopt_explore`, provide `data.val` (the gate) and the run's `llm` (SkillOpt's edit ranking,
slow update, meta skill and the fallback reflection), and give the learner session a CLI with `backend`, `model` and
`login` (as the [OpenCode](agent.md) Evolver). The examples are
`examples/livemath/skillopt_explore/run_opencode_go_clean.yaml` (LiveMath, local tasks in bubblewrap) and
`examples/workbuddy/code_closed/skillopt_explore_opencode_go.yaml` (Harbor tasks on Modal). On LiveMath,
`run_opencode_go_clean_tools.yaml` also learns the agent's tools ([below](#the-agents-tools)).

## A step

The learner chooses each step's batch while the step runs. The Trainer runs no fixed batch before the step, and the
step's rollouts are what the learner launches.

1. A learner session starts in a sandbox of its own. Its working directory holds a copy of the skill, `train/` (each
   training task's public row, instruction and environment files, read-only; `tests/` only with
   `expose_train_tests: true`, `solution/` never), `evidence/` (every earlier step's batch, as SkillOpt's reflection
   reads it: scores, grader feedback, trajectories; SkillOpt's step buffer and meta skill; each earlier step's gate
   outcome and launches), `task-info/`, and its own `notes.md`, kept across steps. Its prompt names the epoch's training
   tasks not yet run. It never sees a validation or test task, id or result other than the gate's aggregate scores,
   nor the run's state, learning material or logs.
2. The session works with its harness tools over a task registry (below). It reviews the registry and the evidence,
   writes or updates training tasks aimed at the failures, launches original and written tasks, and reads their
   trajectories.
   - **The batch.** Original training tasks launched with the current skill are the step's batch. They run through
     the Trainer's `run_batch` with the step's adapter and are written to the step's learning material, exactly as the
     Trainer's own batch would be. They are the step's rollouts in `steps.jsonl`, and SkillOpt's step reads them.
   - **Written tasks in the batch.** A written task launched with the current skill joins the batch too, scored by its
     check: its record is in the step's learning material (SkillOpt's fallback reflection and the later steps'
     evidence read it) and in the step's rollout mean. `steps.jsonl` lists the step's training tasks as `tasks` and its
     written ones apart, as `written_tasks`. A run whose check failed is no rollout.
   - **Evidence only.** Tasks launched with the candidate skill are evidence for the learner only.
   - **Exactly a batch.** A step launches exactly `max_launches_per_step` tasks, every kind counted. The default is
     SkillOpt's batch for that step: `data.step_size`, or what the split has left for an epoch's last step. It therefore runs a batch's worth of rollouts, the same count as SkillOpt, plus the gate's
     validation runs as in SkillOpt. A launch whose environment failed is given back and its slot launched again.
   - **The written share.** `min_written_launches` of a step's launches (`auto`: 2 when a step launches 6 or more,
     else 0; `0` turns it off; `min_probe_launches` is read as its former name) are reserved for written tasks:
     original tasks, with either skill, can take only the rest. Written tasks may take at most
     `max_written_launches` (`auto`: half the step's launches, at least the reserve), so the split's own tasks stay
     most of the batch. `budget()` says how much is left of each.
   - **A session that stops early** is told, in the same session, what it left ("N launches remain, M of them
     reserved for your written tasks"), up to `max_reprompts` (default 3) times. The Evolver then fills what is still
     left itself, with original tasks under the current skill: the epoch's next not-yet-run tasks first, then other
     training tasks not in the step's batch. An unspent reserve is filled the same way, since only the learner can
     write a task. It is recorded as `probe_shortfall` in the step record and logged as a warning.
     The learner's `edits.json` is read only after the count is complete.
3. It writes `edits.json`, SkillOpt's patch: `{"rationale": ..., "edits": [{"op": "append" | "insert_after" |
   "replace" | "delete", "target": ..., "content": ...}]}`. The learner never writes the skill itself.
4. **Fallbacks.** A session that launched nothing has its step filled with the epoch's next original tasks, as
   SkillOpt's step would run them. Then SkillOpt's step runs on the batch. Where SkillOpt would reflect and merge, it takes the learner's edits. If there are
   none (the session failed, timed out or wrote none), it runs SkillOpt's own reflection
   (also `fallback_batch`). Every step then goes through SkillOpt's update path:
   - `rank_and_select` keeps at most the step's learning rate of edits;
   - they are applied and `check_spec` checks the result;
   - the validation gate decides, paired over the tasks scored for every skill compared;
   - at an epoch's end, the slow update and meta skill run.

   The step record says which source the patch came from (`proposal`: `learner`, `fallback_skillopt` or `none`).

**Epochs.** An epoch has as many steps as SkillOpt's: the training split's size divided by `data.step_size`, rounded
up. The learner may launch any training task, and a task may be run again in a later step of the same epoch. Training
tasks an epoch's steps did not run are not carried over: the next epoch starts from the whole split. Coverage is
visible:
- each step's record in `steps.jsonl` has `coverage: {epoch_tasks_run, training_tasks, step_batch}`;
- the Trainer logs, after each step, how many of the split's tasks the epoch has run so far.

**First step.** The learner decides the first step's batch too: it has the training data and can launch original
tasks. With `seed_batch: true`, the run's first step starts from SkillOpt's fixed batch, run by the Trainer before
the session. That batch counts against the step's cap, so the learner can then launch only what the cap leaves.

## The harness

| Tool | What it does |
|---|---|
| `list_tasks()` | The original training tasks (ids, a title, metadata, the last batch score of each one seen) and the written tasks, active and retired, each version with its results (launches, rewards, `check_failed`, infra) and its batch scores |
| `register_task(spec)` | Registers a training task the learner wrote: `spec = {base_task, name, instruction, check, reference, verification, files?, rationale}`, calibrated before it is kept. Returns `probe:<name>@v1` |
| `update_task(id, spec)` | A new version from the given fields over the active version's, calibrated again; older versions are kept for provenance and can no longer be launched |
| `retire_task(id, reason?)` | The task can no longer be launched; its results stay listed |
| `launch(task_ids, skill)` | Runs original training ids and registry ids together, concurrently, with `skill: current` or `candidate` (the skill with `edits.json` applied) |
| `read_trajectory(handle)` | A launched run's trajectory, or a file under `evidence/`, in slices |
| `budget()` | Launches left this step, the cap, and the run's remaining budget |
| `check_tools()` | With a template that has tools: checks the tool changes in `tool_edits.json` (below) |

A written task is a training task's environment with a new instruction, a check the learner wrote and its reference.
The check is the task's only verifier: it runs after the agent and writes `{"reward": 0 or 1, "feedback": ...}` to
`$PROBE_REWARD`. A check that exits non-zero, times out or writes no 0/1 reward is reported as `check_failed`, which
is neither a pass nor a fail. The reference is what a correct run leaves: the final answer (text) for a task given as
text, the workspace files (`{path: text}`) for a task in its own environment. It is never shown to the acting agent.

**Verification.** The learner must verify each reference before it registers the task: the spec's `verification`
(at least 200 characters) is its worked check, from the task's own statement, that the reference is correct and every
other option or outcome wrong (substitution, boundary and degenerate cases, a computation in its shell), never taken
from an original task's labelled answer or grader feedback. A spec without one is refused, as is an `update_task` that
changes the instruction or the reference without a new one; a verification that leans on an original's label draws a
warning. The prompt, the write-task skill and the benchmarks' guides say how. The verification is the learner's own
work, so it reduces wrong references; it does not prove them right.

**Calibration.** A written task is kept only if its check scores two runs with no agent correctly
(`calibrate_task`, no launch charged, no model call): 1 on the reference (its text as the agent's answer, or its files
written into the task's workspace over the task's own and `files`) and 0 on a blank run (no answer, the workspace as
the task gives it). Otherwise `register_task` (or `update_task`) refuses it with what the check said on each run;
`calibration.json` in the task's registry directory keeps the verdicts. On a Harbor task set this costs two
environment starts and verifier runs per registered version. Calibration catches a check that accepts nothing, one
that passes an agent that did nothing, and a reference the check does not accept; it cannot catch a reference that is
itself wrong. The gate is the hidden validation split's alone, so a wrong written task can mislead the learner but
never decide what is kept.

**Difficulty.** The prompt, the write-task skill and the benchmarks' guides ask for written tasks at least as hard as
the originals they come from (the same depth and traps, one property changed, never an easier or textbook stand-in),
aimed at tasks the current skill fails. A written task's batch run that is solved in under a quarter of its base
task's last batch time, or solved in every batch run so far, carries a `difficulty` note in its launch result
("likely too easy: ... make it harder or retire it"); `list_tasks` shows each version's batch scores and times, and
the prompt marks a task always solved as too easy. Nothing is refused for being easy: the note is advice.

Registration checks a spec before it is kept: the base task must be a training task, the name a short slug, the check
must parse (`bash -n`, or Python's compile for a `#!...python` script), neither the check nor the instruction may
name the base task's tests or solution (`/tests`, `/solution`, `solution/`), files must stay inside the workspace and
outside `tests/` and `solution/` (the reference's files too), a reference is required (text for a task given as
text, `{path: text}` for one in its own environment), and a rationale is required. The registry persists across steps and resumes: its
entries live in the Evolver's state (`explore.registry` in `state/skillopt.json`, restored with the state on a
resume) and the tasks themselves in the run's `registry/probe-<name>-v<k>/` (`spec.json`, `provenance.json` with the
step, rationale and author session, the task, and each run's `record.json` under `runs/<step>/`).

Launch rules:

- Only training task ids and active registry ids are accepted. A validation, test or unknown id, a retired task or a
  superseded version is rejected, without saying which split an id belongs to.
- An original task joins the step's batch once per step. It may be launched again only if its run failed for
  infrastructure reasons.
- A written task joins the step's batch once per step, as an original task does.
- Exactly `max_launches_per_step` launches a step, every kind together (null: SkillOpt's batch), with the written
  tasks' reserve held back from original tasks and their share capped at `max_written_launches`. Entries beyond what is left are rejected. A launch whose environment failed
  (`infra`, after the run's own retries), or whose base task the run marked unavailable, is given back and must be
  launched again.
- Launches run through the run's rollout machinery: the acting agent, its sandbox, the task's network policy and
  resources, retries for infrastructure failures and unscored accounting. Their cost counts toward the run's budget.
- An original task's reward is its real verifier's. A written task's reward is its check's, flagged `written`. With
  the current skill, both kinds are the step's batch: its learning material and its rollout mean. Neither enters the
  gate, validation or an eval, which use the hidden validation and test splits only.

### The learner's task-writing skill

The learner's directory holds read-only skills at `skills/`, bound into its sandbox outside `/w` and linked from
there. `skills/write-task/SKILL.md` covers:
- that a written task is training data, re-run with every later skill;
- when to write one;
- how to turn a failure into a minimal task that changes one property, with its correct outcome worked out first;
- how to write a check that verifies that outcome rather than accepting any answer, and its reference;
- calibration, and how to keep tasks small and fast, read their results, and version or retire them;
- the anti-patterns.

Its templates are under `skills/write-task/templates/`:

| Template | Task | Check |
|---|---|---|
| `mcq/` | A multiple-choice variant (`task.md`, options A–E, distractors built from the wrong rules) | `check.sh` compares the agent's `<answer>` label with the intended one; `reference.txt` |
| `harbor-code/` | A smaller subtask in the base task's repository | `check.sh` or `check.py` runs one targeted test; `reference/` holds the fixed file |
| `harbor-report/` | A report asking for one JSON field | `check.py` validates that field; `reference/report.json` |
| `behaviour/` | A behaviour task | `check.sh` reads the files the agent produced; `reference/done.txt` |

`evolver.params.probe_guide` names a benchmark's own guide (relative to the run config), shown as
`skills/probe-guide.md`. The examples point to `examples/livemath/utils/probe-guide.md` and
`examples/workbuddy/code_closed/probe-guide.md`. The session prompt names the skill and the guide.

`register_task` and `update_task` return warnings that never block registration. They are also kept with the version.
They flag likely anti-patterns:
- a check that never writes a reward of 0;
- an instruction holding a literal the check compares against, the reference, or the answer a check's `EXPECTED`
  holds;
- a check naming paths outside the agent's working directory (`/home`, `/etc`, `/tmp`, ...);
- an instruction that is the base task's own.

### Where a written task runs

- **Harbor task sets** (`environment.harbor`): the task is a directory named as its base task's, holding the base's
  `task.toml` (its `[verifier.env]` and `[solution.env]` removed, so the check never receives a grader's variables) and
  `environment/`, the new `instruction.md`, and a `tests/` that holds only the learner's check and a wrapper that runs
  it as Harbor's verifier. The base's `tests/` and `solution/` are not copied. The agent never sees `tests/`. `files`
  are uploaded into the agent's workspace before its session. The task runs with the base task's environment, network
  policy and resources. A multi-step base task cannot be used.
- **Local task sets** (rows, as LiveMath): the task is the base row with its prompt field (`question`, `prompt`,
  `instruction`, `input` or `query`) replaced by the instruction. `files` are refused because a row has no workspace.
  After the agent, the check runs in a sandbox of its own (no network; only its directory writable) with
  `$PROBE_OUTPUT` (the agent's answer), `$PROBE_WORKSPACE` (the agent's workspace, read-only, when the agent reports
  one) and `$PROBE_REWARD`.

## The agent's tools

With the `skill-tools@1.0` template (`hermit/adapter/templates/skill_tools`), the learner can also change the acting
agent's tools. In this template, `ADAPTER.md` is the context, as in prompt-only. Each tool is a Python function in
`tools/<name>.py`, declared in `exports.yaml` with a name, description, entrypoint, JSON Schemas and annotations, and
served to the agent beside the context by Hermit's tool server. `learn_tools: auto` (the default) turns this on
exactly when the template lets `tools/*.py` be learned. With `prompt-only@1.0` nothing changes: no tool files, no
prompt section, and the same text.

**Proposing a change.** The learner's directory holds a working copy of the current tools (`adapter/exports.yaml`,
`adapter/tools/`). It writes a tool's code in `adapter/tools/<name>.py` and lists each change in `tool_edits.json`:
`{"tools": [{action: add | update | remove, name, function, description, input_schema, output_schema,
sample_input, annotations?, rationale}]}`. An update gives only the fields it changes, and a remove gives its name and
rationale. Files it changes without listing them are ignored. `check_tools()` checks the changes as they would be
taken. `launch(..., skill="candidate")` runs the candidate adapter, which is the text edits plus the tool changes.

**Checks before the gate.** These run on every change, and again before a candidate launch:
- the name is free for an add, or a learned tool for an update or remove (the template's own tools outside `tools/`
  cannot be touched);
- the function is defined in the file;
- the description is at most 2,000 characters and the code at most 64 KiB, with at most 8 tools;
- both schemas are valid JSON Schemas of objects, and the sample input fits the input schema;
- the template's static rules (`.hermit/check.py` `scan`, also run by `check_spec`) find no network or process module
  (socket, ssl, http, urllib, requests, httpx, aiohttp, subprocess, multiprocessing, ctypes, ...), no `eval`, `exec`,
  `__import__` or `os.system`/`popen`/`exec*`/`spawn*`/`fork`, and no string that is an absolute path, a `..` path,
  or that names `tests/`, `solution/`, `/logs` or `.hermit`;
- an import and a call of the tool with its sample input succeed in a sandbox (no network, the adapter read-only, a
  scratch directory the only writable place, 30 s, the run's Python: that of the tool server Hermit starts for a
  local agent). The result must be a JSON object that fits the output schema, at most 64 KiB.

A change that fails is left out, with its problems recorded and shown by `check_tools`. At rollout time a tool runs
inside the acting agent's sandbox, as every adapter tool does.

**The update path.** A step's tool changes form one atomic edit of SkillOpt's patch. The skill text carries a marker
line, `<!-- hermit-tools: <digest> -->`, naming its tool set, which is kept in `explore.tool_sets` of the state. A
skill with other tools is therefore another skill to SkillOpt, for its validation cache, gate, current and best skill.
That one edit is never ranked out: it takes one place of the step's learning rate, and the text edits are ranked by
SkillOpt's `rank_and_select` into the rest. Writing a skill into an adapter (the candidate for `check_spec` and the
paired validation gate, the slow update's runs, the skill handed back, `finalize`) writes its tools with it. A
rejected candidate's tools are therefore discarded, and the final adapter carries the best skill's tools.
- Each tool's provenance (the step, action and rationale of every change, its sample input) is in
  `tools/PROVENANCE.json` of every adapter that holds it.
- The step's changes are in the step record (`tools` in the history entry, `launches.tools`).

**Limits.** Tools reach an agent that serves adapter tools on this machine: the built-in CLI agents in the task
sandbox, as on LiveMath. A Harbor task's own environment does not serve them yet, so the workspace agent refuses an
adapter's tools there. Use `prompt-only@1.0` for Harbor task sets. The skill-tools template starts from its own
empty skill, so it cannot take a prompt-only seed adapter as `start_from`.

## Records

- `step_NNNN/output/launches.jsonl`: every launch with its spec and result. `learner_report.md`, `learner_edits.json`,
  `learner_prompt.md` and the session's log `learner-<backend>.jsonl` are in the same directory.
- `tools.jsonl`: every harness call and every Trainer tool call made for it (`write_task`, `calibrate_task`,
  `run_written_tasks`, `run_agent`).
- `registry/`: every registered version with its provenance, its calibration and its run records.
- The step's record: `explore` in each `history` entry of `state/skillopt.json`, and `launches` in
  `step_result.json`'s `extra`. Both summarize the step's launches, its rollout counts (`rollouts`: `batch`,
  `batch_written`, `candidate`, `registered`, `total`, `seeded`, `filled`; `total` is the step's launch count), the
  batch's scores by kind (`batch_scores`: `original`, `written`), `reprompts`, `filled`, `probe_reserve`,
  `written_most`, `probe_shortfall`, `warnings`, the registry's changes and the batch.
- `steps.jsonl`: the step's training tasks as its `tasks`, its written ones as `written_tasks`, the batch's `rollout`
  (both kinds), `batch: launched`, and `coverage` (training tasks only, with `written_tasks` counted).

## Parameters and defaults

```{literalinclude} ../../hermit/agent/evolver/methods/skillopt_explore/evolver.yaml
:language: yaml
```

## Cost and limitations

- A step runs exactly `max_launches_per_step` rollouts (default: SkillOpt's batch for that step), so rollout counts
  compare directly with SkillOpt's. The learner session comes on top, as do SkillOpt's validation and epoch-end runs,
  and on a Harbor task set two agent-free environment runs per written version for calibration.
- Up to `max_written_launches` of a step's batch are the learner's own tasks, so the step's rollout mean mixes the
  split's tasks with tasks whose checks the learner wrote; `batch_scores` keeps the two apart. A written task can be
  easier or harder than the split's, and a wrong reference can survive calibration.
- The learner chooses its batch, so an epoch need not cover the training split. Watch `coverage`.
- A learner on a subscription shares the plan with the acting agent and SkillOpt's `llm` calls.
- If the training data holds what the validation and test tasks ask (shared files, duplicated questions), the learner
  can still read it. The split is the boundary.
- With the run's sandbox off, nothing confines the session, so it could read the run's files. Such a run is not for
  reported results, as for every method.
- A Harbor base task whose separate verifier environment is built from files in its own `tests/` cannot host a written
  task.
