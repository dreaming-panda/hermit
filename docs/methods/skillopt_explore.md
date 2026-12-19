# SkillOpt Explore

SkillOpt Explore is [SkillOpt](skillopt.md) with an experimenting learner. Each step, in place of SkillOpt's
minibatch reflection and patch merge, an agentic CLI session reads the training data and the step's results, writes
tasks that test its hypotheses about the failures, decides which tasks to run, and then writes SkillOpt's patch.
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
`examples/workbuddy/code_closed/skillopt_explore_opencode_go.yaml` (Harbor tasks on Modal).

## A step

1. The Trainer runs the current skill on the step's batch (`data.step_size` training tasks): the default batch, the
   same evidence SkillOpt reflects on, written to the learning material and scored as SkillOpt's.
2. A learner session starts in a sandbox of its own. Its working directory holds a copy of the skill, `train/` (each
   training task's public row, instruction and environment files, read-only; `tests/` only with
   `expose_train_tests: true`, `solution/` never), `evidence/` (this step's batch and every earlier step's, as SkillOpt's
   reflection reads them: scores, grader feedback, trajectories; SkillOpt's step buffer and meta skill; each earlier
   step's gate outcome and launches), `task-info/`, its own `notes.md`, kept across steps. It never sees a validation or
   test task, id or result other than the gate's aggregate scores, nor the run's state, learning material or logs.
3. The session works with its harness tools over a task registry (below): it reviews the registry and the results,
   registers or updates tasks that test specific hypotheses, launches original and registered tasks up to the step's
   cap, and reads their trajectories.
4. It writes `edits.json`, SkillOpt's patch: `{"rationale": ..., "edits": [{"op": "append" | "insert_after" |
   "replace" | "delete", "target": ..., "content": ...}]}`. The evolver takes these edits where SkillOpt takes its merged
   patch: `rank_and_select` keeps at most the step's learning rate of them, they are applied, `check_spec` checks the
   candidate and the validation gate (paired over the tasks scored for every skill compared) decides. The learner never
   writes the skill itself.
5. With `fallback_batch: true` (the default), a session that hands back no usable edit (it failed, timed out, or wrote
   none) is followed by SkillOpt's own reflection on the default batch, so a step never has less than SkillOpt's
   evidence and update. The step record says which (`proposal`: `learner`, `fallback_skillopt` or `none`).

## The harness

| Tool | What it does |
|---|---|
| `list_tasks()` | The original training tasks (ids, a title, metadata, the last batch score of each one seen) and the registered tasks, active and retired, each version with its results (launches, rewards, `check_failed`, infra) |
| `register_task(spec)` | Registers a task the learner wrote: `spec = {base_task, name, instruction, check, files?, rationale}`. Returns `probe:<name>@v1` |
| `update_task(id, spec)` | A new version from the given fields over the active version's; older versions are kept for provenance and can no longer be launched |
| `retire_task(id, reason?)` | The task can no longer be launched; its results stay listed |
| `launch(task_ids, skill)` | Runs original training ids and registry ids together, concurrently, with `skill: current` or `candidate` (the skill with `edits.json` applied) |
| `read_trajectory(handle)` | A launched run's trajectory, or a file under `evidence/`, in slices |
| `budget()` | Launches left this step, the cap, and the run's remaining budget |

A written task is a training task's environment with a new instruction and a check the learner wrote. The check is the
task's only verifier: it runs after the agent and writes `{"reward": 0 or 1, "feedback": ...}` to `$PROBE_REWARD`. A
check that exits non-zero, times out or writes no 0/1 reward is reported as `check_failed`, which is neither a pass
nor a fail.

Registration checks a spec before it is kept: the base task must be a training task, the name a short slug, the check
must parse (`bash -n`, or Python's compile for a `#!...python` script), neither the check nor the instruction may
name the base task's tests or solution (`/tests`, `/solution`, `solution/`), files must stay inside the workspace and
outside `tests/` and `solution/`, and a rationale is required. The registry persists across steps and resumes: its
entries live in the Evolver's state (`explore.registry` in `state/skillopt.json`, restored with the state on a
resume) and the tasks themselves in the run's `registry/probe-<name>-v<k>/` (`spec.json`, `provenance.json` with the
step, rationale and author session, the task, and each run's `record.json` under `runs/<step>/`).

Launch rules:

- Only training task ids and active registry ids are accepted. A validation, test or unknown id, a retired task or a
  superseded version is rejected, without saying which split an id belongs to.
- At most `max_launches_per_step` launches a step, both kinds together (null: the step's batch size, so the learner can
  at most double the step's rollouts). Entries over the cap are rejected. A launch whose environment failed (`infra`,
  after the run's own retries), or whose base task the run marked unavailable, is given back.
- Launches run through the run's rollout machinery: the acting agent, its sandbox, the task's network policy and
  resources, retries for infrastructure failures and unscored accounting. Their cost counts toward the run's budget.
- An original task's reward is its real verifier's. A registered task's reward is its check's, flagged `probe`. It is
  evidence for the learner only. Neither kind enters the learning material, a step's mean, the gate, validation or any
  report.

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

## Records

- `step_NNNN/output/launches.jsonl`: every launch with its spec and result. `learner_report.md`, `learner_edits.json`,
  `learner_prompt.md` and the session's log `learner-<backend>.jsonl` are in the same directory.
- `tools.jsonl`: every harness call and every Trainer tool call made for it (`write_task`, `run_written_tasks`,
  `run_agent`).
- `registry/`: every registered version with its provenance and run records.
- The step's record: `explore` in each `history` entry of `state/skillopt.json`, and `launches` in
  `step_result.json`'s `extra`. Both summarize the step's launches (original and registered, their rewards, check
  failures, infrastructure failures) and the registry's changes.

## Parameters and defaults

```{literalinclude} ../../hermit/agent/evolver/methods/skillopt_explore/evolver.yaml
:language: yaml
```

## Cost and limitations

- The Trainer always runs the default batch before the step, and launches come on top of it. With the default cap a
  step runs up to twice SkillOpt's rollouts, plus the learner session. Set `max_launches_per_step` lower to bound this.
- A learner on a subscription shares the plan with the acting agent and SkillOpt's `llm` calls.
- If the training data holds what the validation and test tasks ask (shared files, duplicated questions), the learner
  can still read it. The split is the boundary.
- With the run's sandbox off, nothing confines the session, so it could read the run's files. Such a run is not for
  reported results, as for every method.
- A Harbor base task whose separate verifier environment is built from files in its own `tests/` cannot host a written
  task.
