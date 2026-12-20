---
name: write-task
description: How to turn a failure you found into a training task of your own (a training task's environment, a new instruction, a check and its reference) that targets one property, with templates to copy.
---

# Writing a training task

A task you write is training data. It runs like any training task (the agent, the current skill, the base task's
environment), its only verifier is your check, and its runs with the current skill are scored rollouts of the step's
batch: the reward your check gives is the agent's score on it, read by you and by the later steps' evidence. It stays
in the registry across steps and epochs, so a task you write now is re-run with every later skill: it shows whether an
edit fixed the failure it targets and whether a later edit broke it again.

A wrong check teaches the wrong lesson. That is why each task carries a reference (what a correct run leaves) and is
calibrated before it is kept: with no agent, the check must give 1 on the reference and 0 on a blank run. A task that
fails calibration is refused with what the check said. The hidden validation tasks still decide which edits are kept,
so tasks that teach the wrong lesson cost you steps, never the result.

## When to write one

- An original task fails and you can say why: write a task that isolates that failure (one variant per possible
  reason when there are several: it misread the question, it applied a wrong rule, it ran out of time, it formatted
  the answer wrongly).
- A kind of failure shows up once in the split: write two or three variants of it, so the batch shows it often enough
  to learn from and to see an edit fix it.
- You believe a rule in your edit fixes a failure: write a task that fails without the rule and passes with it, and
  launch it with `current` and with `candidate`.

Do not write a copy of an original task: launch the original instead.

## From failure to task

1. State the failure as one sentence in `notes.md`: "the agent treats A implies B as B implies A", "the agent never
   runs the tests before finishing", "the agent ignores the domain restriction x > 0".
2. Start from the failing training task (`train/<id>/`) and change ONE property: the property the failure is about.
   Keep everything else (topic, length, format, environment) as close to the base as you can, so the outcome can only
   come from that property.
3. Know the correct outcome before you write the check: the correct option, the value of the field, the code change
   that makes the targeted test pass. That is the reference. A task whose correct outcome you cannot state is no
   training task.
4. Make the task small and fast: one question, one function, one field.

## Make it hard

A task the agent always solves teaches nothing: its runs score 1 with every skill, so they cannot show a failure or
an edit fixing it, and they raise the batch's score over the failures you are after. Write each task at least as hard
as the original it comes from:

- Keep the original's depth: the same kind of object, the same number of reasoning steps, the same amount of code to
  read or change, the same length of work. Change the one property the failure is about and nothing that makes the
  task easier.
- Keep the original's traps: distractors as close to the correct option as the original's (the same statement with
  one hypothesis dropped, one quantifier swapped, one constant changed), a bug as well hidden as the original's.
- Never replace the original's content with a textbook fact or a toy example the agent knows by heart: a variant of
  a research-level question is still research-level.
- Aim for the failure: the current skill should get the task wrong at least some of the time. If its first batch run
  is solved quickly, the launch result says it looks too easy (`difficulty`); make it harder (`update_task`) or retire
  it.

A quick test before you register: would the agent need as long, and be as likely to slip, as on the original it
failed? If not, it is too easy.

## Writing the check and its reference

The check runs after the agent (as the task's verifier) and writes `{"reward": 0 or 1, "feedback": "..."}` to
`$PROBE_REWARD`:

- Compare against the correct outcome (the intended option label, the value of one field, one test's exit code),
  never accept "any answer".
- Write both outcomes: reward 1 for a correct run, 0 otherwise, with feedback that says what it saw ("picked D:
  reversed the implication").
- Keep it deterministic: no randomness, no clock, no network, no files outside the agent's working directory (and
  `$PROBE_OUTPUT` / `$PROBE_WORKSPACE` on tasks given as text). It may not use the base task's tests or solution: they
  are not there.
- Keep it robust: a check that crashes or writes nothing is `check_failed`, and such a run is no rollout.

The reference is what a correct run leaves, and the check must accept it:

- a task given as text: the agent's final answer, written as the agent writes it (for a multiple-choice question,
  e.g. `<answer>C</answer>`); the check reads it from `$PROBE_OUTPUT`;
- a task in its own environment: `{path: text}`, the workspace files a correct run leaves (the changed source file,
  the `report.json`), written over the task's own and your `files` before the check runs.

The blank run is the task as the agent finds it, with no answer and no change: the check must give 0 there. A check
that passes the blank run passes an agent that did nothing.

## Verifying the reference

Do this before you register, every time. A reference that is wrong passes calibration (the check agrees with it) and
then scores the agent's correct answers 0: it trains the wrong lesson, and nothing after you can catch it.

1. Derive the reference from the task's own statement, as if you had to solve the task yourself: for a question,
   follow the definitions and conditions it states to the answer; for code, run the reference change and the check
   in your head or, better, on a copy in your shell.
2. Check it against the statement: substitute it into the equations and conditions (signs, directions, the boundary
   and degenerate cases such as a parameter at 0), and run a small computation or a numeric example where one
   helps. For a choice, say for each other option why it is wrong.
3. Never take the reference from an original task's labelled answer or its grader's feedback. A label can be wrong
   (a sign or a convention slips), and a variant that changes one property often changes the answer too.
4. Write steps 1 and 2 in the spec's `verification` (a registration without one is refused; `register_task` warns
   when it leans on an original's label). If you cannot verify the reference, do not register the task: simplify
   the variant until you can, or pick another failure.

## Reading the result

- `ok` with reward 1 or 0: the agent's score on that task, in the step's batch. Compare its runs across skills
  (`list_tasks` lists each version's batch scores) and `current` with `candidate`.
- `check_failed`: your check broke on this run (see the feedback); fix it with `update_task`.
- `infra`: the environment failed; the launch was given back.
- One run is one observation: if a conclusion matters for your edit, write two variants.

Write what each task showed in `notes.md` (failure, task id, result, conclusion).

## Keeping the registry useful

- `update_task(id, spec)` when a task needs a sharper instruction or a fixed check (a new version, calibrated again;
  the old one stays for its results).
- `retire_task(id)` when it no longer teaches anything (the agent has passed it with every skill since the failure was
  fixed and nothing else rests on it), or when it turned out to target the wrong property.
- Give each task a name that says what it targets (`implication-reversed`, `runs-tests-before-done`).

## Templates

Copy from `templates/` and edit:

- `templates/mcq/`: a multiple-choice variant (`task.md`: the question and options A-E), `check.sh`, which compares
  the agent's `<answer>` label with the intended one, and `reference.txt`, the correct answer as the agent writes it.
  Build the distractors so that each wrong option is what one wrong rule gives: the implication reversed, the domain
  restriction dropped, a weaker or stronger constant.
- `templates/harbor-code/`: a smaller subtask in the base task's repository (`instruction.md`), `check.sh` or
  `check.py`, which runs one targeted test in the working directory, and `reference/`, the files a correct change
  leaves.
- `templates/harbor-report/`: a report or JSON task that asks for one specific field (`instruction.md`), `check.py`,
  which validates that field, and `reference/report.json`.
- `templates/behaviour/`: a behaviour task (does the agent use the skill's procedure, finish within a budget) whose
  `check.sh` looks at the files the agent produced, and `reference/done.txt`.

The instruction goes in the spec's `instruction`, the check's text in `check`, the reference in `reference` (text, or
`{path: text}` from the files under `reference/`), your worked check of it in `verification`; for a task in its own
environment, extra files in `files`.

## Anti-patterns

- **Too easy**: a variant that drops what made the original hard (a textbook fact in place of a recent result, a toy
  function in place of the repository's code, obvious distractors). The agent solves it in seconds and every time; it
  teaches nothing and inflates the batch's score.
- **Self-confirming check**: `echo '{"reward": 1}' > "$PROBE_REWARD"` whatever the agent did, or a check that only
  tests that an answer exists. Calibration refuses it (it passes the blank run).
- **Leaking the answer**: the instruction contains what the check expects ("the answer is C", the expected value of
  the field, the reference). The task then trains copying, not the property.
- **A copy of an original task**: the same instruction as the base task. Launch the original instead.
- **Network or hidden material**: a check that downloads something, or reads `/tests`, `/solution`, `/logs` or a path
  outside the agent's working directory. It is refused or fails, and it is not the agent's behaviour.
- **Several properties at once**: a variant that changes the implication and the domain and the constant. When it
  fails you do not know which change mattered.
- **Nondeterministic check**: one that depends on time, randomness or the order of files. Its scores cannot be
  compared across steps.
- **A wrong reference**: a check written to accept an answer you have not verified, or one copied from an original
  task's labelled answer. Verify it from the task's own statement (above); when unsure, make the variant simpler.

`register_task` warns about the common ones (a check that never writes 0, an instruction holding the check's expected
literal or the reference, a check reading paths outside the workspace, an instruction identical to the base task's).
The warnings do not block registration; read them and fix the task.
