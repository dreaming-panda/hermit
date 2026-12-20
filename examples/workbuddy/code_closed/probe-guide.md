# Written training tasks for WorkBuddy Bench Code (closed network)

Each task is a work request on a Python repository under `/workspace` in its own container (bug fix, feature,
refactor, ...), scored by hidden checks; the agent's network reaches only its model. A task you write uses the base
task's environment (the same repository and image) with your instruction and your check, which runs as the verifier
in that container, after the agent, from its working directory, and its reference: the files a correct change leaves
(`{path: text}`, whole files), which calibration writes over the repository's before it runs the check. Verify
the reference before you register: apply it to a copy of the repository in your shell when you can, run the check's
test on it, and write what you ran and saw in `verification`. Copy
`skills/write-task/templates/harbor-code/`.

Write them as hard as the training tasks: in the same repository, on code as involved as the original's (the same
module, a bug as well hidden, a change touching as many places), never a toy function the agent fixes in one edit. A
good task takes the agent about as long as the original, and it can fail it.

What usually goes wrong, and the task that targets it:

- **The agent stops before verifying.** It edits code and finishes without running anything. Task: a small change in
  the same repository plus a test you supply in `files` (under `probe_tests/`, never `tests/`), whose check runs that
  one test; a behaviour task (`templates/behaviour/`) checks whether it ran the tests at all.
- **It fixes the symptom, not the cause.** Task: the same bug reached through a second call path (write a small test
  for that path in `files`); a symptom fix passes the base's path and fails yours.
- **It misreads the repository's conventions** (where configuration lives, how a module is registered). Task: ask
  for one small addition that needs exactly that convention; the check imports or runs it.
- **It breaks something else.** Task: ask for the base task's change in a smaller form and check one existing
  behaviour next to it (run one existing test by name from the repository's own suite, as it is in the image).
- **It needs the network** (pip install, a download). Task: a task that is solvable offline; the check gives 0
  with feedback when the agent's output shows a failed install.

Keep checks fast (one test, seconds), deterministic and inside `/workspace`; the check may not use the base task's
tests or solution (they are not in the written task's container).
