# Written training tasks for LiveMath (the clean set)

Each LiveMath task is a research-level multiple-choice question (`train/<id>/instruction.md`: `## Question`, then
`## Choices` A-E) about one recent result, and the agent answers with `<answer>X</answer>`. The grader only compares
the label. A task you write is the same kind of row: its instruction replaces the question (write the `## Question`
and `## Choices` sections), its check reads the agent's final answer from `$PROBE_OUTPUT` (copy
`skills/write-task/templates/mcq/check.sh`), and its reference is the correct answer as the agent writes it
(`<answer>C</answer>`). Work the variant's correct option out yourself before you write the check, and write that
work in `verification`: substitute it into the statement's equations (signs, which eigenvalue, the degenerate case of
a parameter at 0), check the boundary cases, and say why each other option fails. Never copy the original question's
labelled answer: a label can be wrong. For example, for −Aφ + ωφ = 0 with μ0 the lowest eigenvalue of −A, the
λ = 0 case gives −Aφ = −ωφ, so ω = −μ0, whatever a label says. A wrong reference trains the agent toward the wrong
answer.

Write them as hard as the training questions: research-level statements about recent results, with distractors that
differ from the correct option by one hypothesis, quantifier, constant or domain. Build a variant from the same result
as the failed question (change one property of its statement), never from a textbook fact: the agent answers a
standard fact (fd <= pd, a classical inequality) in seconds, which teaches nothing. A good variant takes the agent as
long as the original and it can fail it.

What usually goes wrong, and the task that targets it:

- **The strongest-statement trap.** The options are nested claims (weaker and stronger versions of the same result),
  and the agent picks a true but weaker one, or an overreaching stronger one. Task: keep the question, and make the
  options a clean chain (a claim, the same claim with one extra conclusion, the same with one more) where you know
  which one is correct and which one each mistake picks.
- **Direction of an implication or an inclusion.** The agent swaps "A implies B" for "B implies A", or "for all"
  for "there exists". Task: the same statement with the direction reversed; the intended label moves accordingly.
- **A dropped hypothesis or domain restriction.** The agent ignores "for κ ≥ 3", "for countable α", "if the space is
  complete". Task: add or remove exactly that restriction, so that only the option that respects it is correct.
- **A constant or a rate.** The agent picks the nearest familiar bound. Task: change the constant in one option only
  (a weaker and a stronger bound), the rest unchanged.
- **Answer format.** A right choice with a malformed answer. Task: an easy question you know the answer to; the
  check gives 0 and feedback "no <answer> tag" when the tag is missing.

Keep each task one question long, change one property, and put the correct option at a different letter than in the
base question (the agent should not be rewarded for remembering a letter). Never copy a validation or test
question's wording from memory: you see only training questions.
