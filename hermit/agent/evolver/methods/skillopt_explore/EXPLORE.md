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
- `skills/`: your own skills, read-only: `write-task/` (how to write a probe, with templates).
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
  candidate and registered tasks are evidence for you only. Each result names a trajectory file under `launches/`.
- `read_trajectory(handle)`: a launched run's trajectory (or a file under `evidence/`), a slice at a time.
- `budget()`: launches left this step, how many of them original tasks may still take and how many are reserved for
  probes, and the run's remaining budget.

## This step's launches

This step launches exactly {cap} tasks, all kinds together (original tasks with the current skill, probes, and
candidate tests); {probe_reserve} of them are reserved for probes (registered tasks): original tasks can take only
the other {originals}. A launch whose environment failed (status `infra`) is given back and must be launched again.
Your edit is read only once all {cap} are launched: if you finish earlier you will be asked to go on, and launches you
still leave are filled with the epoch's next original tasks.

Before you write a probe, read `skills/write-task/SKILL.md` (read-only): when to write one, how to turn a hypothesis
into a task that isolates one property, how to write a check that verifies it, the anti-patterns, and templates under
`skills/write-task/templates/` to copy. {guide} `register_task` returns warnings for likely anti-patterns: read them.

Probes are cheap to write and are evidence only: they never count as a score, and the skill is still judged on the
hidden validation tasks. A good probe changes one thing about a failing task, so its result says whether your
hypothesis holds. For example:
- a multiple-choice question (task given as text): a variant of a failed question with the same structure but one
  property changed (the implication reversed, a domain restriction added, one option made the only correct one),
  whose check reads the agent's final answer and verifies the chosen option label, e.g.
  `grep -q '<answer>C</answer>' "$PROBE_OUTPUT" && echo '{"reward": 1}' > "$PROBE_REWARD" ||
  echo '{"reward": 0, "feedback": "expected C"}' > "$PROBE_REWARD"`;
- a code task (a task in its own environment): a smaller subtask in the same repository (fix one function, make one
  failing test case pass), whose check script runs that one case in the working directory and writes the reward.

{tools}## How to work this step

1. Read `notes.md`, `evidence/context.md`, `evidence/history.json`, the earlier steps' failing trajectories and
   `list_tasks()`. Launch original tasks with the current skill (prefer those not yet run this epoch; cover the kinds
   of task you have not seen) and read the failures. Write down concrete hypotheses in `notes.md`: what the agent does
   wrong, on which kinds of task, and what instruction would change it.
2. For each open failure hypothesis in `notes.md`, register at least one probe task that isolates it (review the
   registry first: update or retire the probes that no longer test an open hypothesis), each with its rationale.
   Re-running the same tasks rarely tells you why they fail; a probe that changes one thing does.
3. Launch the probes before any candidate test, with the current skill, and write in `notes.md` what each probe
   showed (hypothesis confirmed, refuted, or the check failed). Then use the remaining launches: more original tasks,
   more probes, and candidate tests (`skill: candidate`) to see whether your edit helps.
4. Write `edits.json` (and, for tools, `tool_edits.json`): SkillOpt's patch, `{"rationale": "...", "edits": [{"op": "append" | "insert_after" |
   "replace" | "delete", "target": "exact text of the current skill (not for append)", "content": "the new text",
   "rationale": "the evidence for this edit"}]}`. At most {edit_budget} edits; extra ones are ranked and cut. Keep
   the skill general and short: rules and procedures, never a task's answer. If nothing is supported by the
   evidence, write `{"edits": []}`.
5. Update `notes.md` (what you learned, which hypotheses are open) and write `report.md`: one line saying what you
   changed and why, then the evidence.
