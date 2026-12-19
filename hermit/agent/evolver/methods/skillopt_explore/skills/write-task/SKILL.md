---
name: write-task
description: How to turn a failure hypothesis into a probe task (a training task's environment, a new instruction and a check) that isolates one property, with templates to copy.
---

# Writing a probe task

A probe is a task you write to test one hypothesis about why the agent fails. It runs like any task (the agent, the
current or candidate skill, the base task's environment), but its only verifier is your check, and its result is
evidence for you alone: it never counts as a score. Probes are cheap. Write them whenever a failure has more than one
possible explanation.

## When to write one

- A failing task could fail for several reasons (it misread the question, it applied a wrong rule, it ran out of
  time, it formatted the answer wrongly): write one probe per reason, each changing only that one thing.
- You believe a rule in your edit fixes a failure: write a probe that fails without the rule and passes with it, and
  launch it with `current` and with `candidate`.
- A failure looks like a fluke: write a smaller probe of the same structure to see whether it repeats.

Do not write a probe that is a copy of an original task: launch the original instead.

## From hypothesis to task

1. State the hypothesis as one sentence in `notes.md`: "the agent treats A implies B as B implies A", "the agent
   never runs the tests before finishing", "the agent ignores the domain restriction x > 0".
2. Start from the failing training task (`train/<id>/`) and change ONE property: the property the hypothesis is
   about. Keep everything else (topic, length, format, environment) as close to the base as you can, so a different
   outcome can only come from that property.
3. Decide the outcome each hypothesis predicts: "if the hypothesis holds, the agent picks B; if not, it picks D".
   A probe whose outcome you cannot predict tests nothing.
4. Make the task small and fast: one question, one function, one field. A probe that takes as long as the original
   gives you less evidence per launch.

## Writing the check

The check runs after the agent (as the task's verifier) and writes `{"reward": 0 or 1, "feedback": "..."}` to
`$PROBE_REWARD`. It verifies the hypothesis, not the agent's effort:

- Compare against what the hypothesis predicts (the intended option label, the value of one field, one test's exit
  code), never accept "any answer".
- Write both outcomes: reward 1 when the agent shows the behaviour the skill should teach, 0 otherwise, with a
  feedback that says what it saw ("picked D: reversed the implication").
- Keep it deterministic: no randomness, no clock, no network, no files outside the agent's working directory (and
  `$PROBE_OUTPUT` / `$PROBE_WORKSPACE` on local tasks). It may not use the base task's tests or solution: they are not
  there.
- Keep it robust: a check that crashes or writes nothing is `check_failed`, which tells you nothing. Test it in your
  head on a right and on a wrong answer before you register it.

## Reading the result

- `ok` with reward 1 or 0: the agent's behaviour on that one property. Compare `current` with `candidate`.
- `check_failed`: your check is broken (see the feedback); fix it with `update_task` and launch again.
- `infra`: the environment failed; the launch was given back.
- One probe is one observation: if the conclusion matters for your edit, write two variants.

Write what each probe showed in `notes.md` (hypothesis, probe id, result, conclusion).

## Keeping the registry useful

- `update_task(id, spec)` when a probe needs a sharper instruction or a fixed check (a new version; the old one stays
  for its results).
- `retire_task(id)` when its hypothesis is settled; keep the probes of open hypotheses for later steps.
- Give each probe a name that says what it tests (`implication-reversed`, `runs-tests-before-done`).

## Templates

Copy from `templates/` and edit:

- `templates/mcq/`: a multiple-choice variant (`task.md`: the question and options A-E) and `check.sh`, which
  compares the agent's `<answer>` label with the intended one. Build the distractors so that each wrong option is what
  one wrong rule gives: the implication reversed, the domain restriction dropped, a weaker or stronger constant.
- `templates/harbor-code/`: a smaller subtask in the base task's repository (`instruction.md`) and `check.sh` or
  `check.py`, which runs one targeted test in the working directory.
- `templates/harbor-report/`: a report or JSON task that asks for one specific field (`instruction.md`) and
  `check.py`, which validates that field.
- `templates/behaviour/`: a behaviour probe (does the agent read the skill, use a tool, finish within a budget) whose
  `check.sh` looks at the files the agent produced.

The instruction goes in the spec's `instruction`, the check's text in `check`; for a task in its own environment,
extra files in `files`.

## Anti-patterns

- **Self-confirming check**: `echo '{"reward": 1}' > "$PROBE_REWARD"` whatever the agent did, or a check that only
  tests that an answer exists. It always passes and shows nothing.
- **Leaking the answer**: the instruction contains what the check expects ("the answer is C", the expected value of
  the field). The probe then tests copying, not the property.
- **A copy of an original task**: the same instruction as the base task. Launch the original instead.
- **Network or hidden material**: a check that downloads something, or reads `/tests`, `/solution`, `/logs` or a path
  outside the agent's working directory. It is refused or fails, and it is not the agent's behaviour.
- **Several hypotheses at once**: a variant that changes the implication and the domain and the constant. When it
  fails you do not know which change mattered.
- **Nondeterministic check**: one that depends on time, randomness or the order of files. Its result cannot be
  compared across launches.

`register_task` warns about the common ones (a check that never writes 0, an instruction holding the check's expected
literal, a check reading paths outside the workspace, an instruction identical to the base task's). The warnings do not
block registration; read them and fix the probe.
