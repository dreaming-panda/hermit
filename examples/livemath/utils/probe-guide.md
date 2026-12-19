# Probes for LiveMath (the clean set)

Each LiveMath task is a research-level multiple-choice question (`train/<id>/instruction.md`: `## Question`, then
`## Choices` A-E) about one recent result, and the agent answers with `<answer>X</answer>`. The grader only compares
the label. A probe is the same kind of row: its instruction replaces the question (write the `## Question` and
`## Choices` sections), and its check reads the agent's final answer from `$PROBE_OUTPUT` (copy
`skills/write-task/templates/mcq/check.sh`).

What usually goes wrong, and the probe that isolates it:

- **The strongest-statement trap.** The options are nested claims (weaker and stronger versions of the same result),
  and the agent picks a true but weaker one, or an overreaching stronger one. Probe: keep the question, and make the
  options a clean chain (a claim, the same claim with one extra conclusion, the same with one more) where you know
  which one the hypothesis predicts the agent picks.
- **Direction of an implication or an inclusion.** The agent swaps "A implies B" for "B implies A", or "for all"
  for "there exists". Probe: the same statement with the direction reversed; the intended label moves accordingly.
- **A dropped hypothesis or domain restriction.** The agent ignores "for κ ≥ 3", "for countable α", "if the space is
  complete". Probe: add or remove exactly that restriction, so that only the option that respects it is correct.
- **A constant or a rate.** The agent picks the nearest familiar bound. Probe: change the constant in one option only
  (a weaker and a stronger bound), the rest unchanged.
- **Answer format.** A right choice with a malformed answer. Probe: an easy question you know the answer to; the
  check gives 0 and feedback "no <answer> tag" when the tag is missing.

Keep each probe one question long, change one property, and put the correct option at a different letter than in the
base question (the agent should not be rewarded for remembering a letter). Never copy a validation or test
question's wording from memory: you see only training questions.
