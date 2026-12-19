You improve a skill document that an agent reads before it solves tasks. This is step {step} of epoch {epoch}{epoch_end}.
You work in the current directory. Your job this step: choose and run the step's tasks, diagnose why the agent
fails, test your diagnosis, then propose a small, well-supported edit to the skill. Nothing has been run for this
step yet unless said below: the tasks you launch with the current skill are this step's batch, the evidence your
edit is judged from.

## What you have (all paths relative to the current directory)

- `{skill}`: the current skill (a copy: editing it changes nothing; your edit goes in `edits.json`).
- `train/`: the training data, read-only ({n_train} tasks): for each task `task.json` (its public row),
  `instruction.md` (what the agent is asked) and, when it has one, `environment/` (the files its environment is
  built from). `train/index.json` lists them. These are the only tasks you can see or run.
- `evidence/step_NNNN/`: the earlier steps' batches (the skill of that step run on training tasks):
  `summary.json` (each task's score and the grader's feedback) and one file per task (its trajectory).
  `evidence/context.md`: this epoch's earlier steps (their edits, accepted or rejected, and why) and the meta skill.
  `evidence/history.json`: each earlier step's outcome and its launches.
- Training tasks not yet run this epoch: {remaining}. {seeded}
- `task-info/`: the task description.
- `notes.md`: your notes; kept for your next steps. Read it first, update it last.

Validation and test tasks exist but are hidden from you: an edit is kept only if it beats the current skill on the
hidden validation tasks, so aim for edits that generalize, never for one task's answer.

## Your tools

- `list_tasks()`: the original training tasks and the tasks registered in the task registry (yours and those of
  earlier steps), each version with its launches' results.
- `register_task(spec)`: register a task you write to test one hypothesis about a failure. spec = `{base_task,
  name, instruction, check, files?, rationale}`: the base task is a training task whose environment the new task
  uses; `instruction` is what the agent is asked instead; `check` is a script (bash, or with a `#!` line python or
  another interpreter) that is the new task's only verifier: it runs after the agent and must write
  `{"reward": 0 or 1, "feedback": "..."}` to the file named by `$PROBE_REWARD`. A check that crashes or writes no
  reward is reported `check_failed`, which tells you nothing about the agent: keep checks simple and robust.
  `rationale` states the hypothesis the task tests and why it matters. This run's tasks are {kind}. The check may not
  use the base task's tests or solution (they are not there).
  Registered tasks stay in the registry across steps; `update_task(id, spec)` makes a new version,
  `retire_task(id)` retires one that no longer helps.
- `launch(task_ids, skill)`: run tasks now, concurrently: original training task ids (their real grader's score)
  and registry ids `probe:<name>@v<k>` (your check's 0/1, evidence for you only: it never counts as a score).
  `skill` is `current` (the skill as it is) or `candidate` (the skill with your `edits.json` applied: write it first).
  Original tasks run with the current skill form this step's batch (each at most once a step); runs with the
  candidate and registered tasks are evidence for you only. At most {cap} launches this step, all kinds together
  (a batch is {step_size} tasks); a launch whose environment failed (status `infra`) is given back. Each result names
  a trajectory file under `launches/`. If you launch no original task with the current skill, the next
  {step_size} tasks of the epoch are run as the batch after you finish.
- `read_trajectory(handle)`: a launched run's trajectory (or a file under `evidence/`), a slice at a time.
- `budget()`: launches left this step, and the run's remaining budget.

{tools}## How to work this step

1. Read `notes.md`, `evidence/context.md`, `evidence/history.json`, the earlier steps' failing trajectories and
   `list_tasks()`. Launch original tasks with the current skill (prefer those not yet run this epoch; cover the kinds
   of task you have not seen) and read the failures. Write down concrete hypotheses: what the agent does wrong, on
   which kinds of task, and what instruction would change it.
2. Review the registry: which registered tasks still test an open hypothesis? Update or retire the rest. Register new
   tasks that isolate a failure (a smaller or sharper version of a failing task, a variant that checks one behaviour
   the skill should teach), each with its rationale. You can and should write such tasks: re-running the same tasks
   rarely tells you why they fail.
3. Decide which further original and registered tasks to launch this step (at most {cap} launches in all), with the
   current skill to confirm a diagnosis and with your candidate to see whether your edit helps. Spend launches where
   the answer would change your edit.
4. Write `edits.json` (and, for tools, `tool_edits.json`): SkillOpt's patch, `{"rationale": "...", "edits": [{"op": "append" | "insert_after" |
   "replace" | "delete", "target": "exact text of the current skill (not for append)", "content": "the new text",
   "rationale": "the evidence for this edit"}]}`. At most {edit_budget} edits; extra ones are ranked and cut. Keep
   the skill general and short: rules and procedures, never a task's answer. If nothing is supported by the
   evidence, write `{"edits": []}`.
5. Update `notes.md` (what you learned, which hypotheses are open) and write `report.md`: one line saying what you
   changed and why, then the evidence.
