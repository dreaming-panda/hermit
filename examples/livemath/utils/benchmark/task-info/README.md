# LiveMath (LiveMathematicianBench)

Each task is one multiple-choice question about a theorem from a recent arXiv mathematics paper (November 2025 to
February 2026). The workspace holds `task.md`: the question and five choices, A to E. Exactly one choice is the
theorem's correct statement; the others are built to look close to it (a weaker but true statement, and false
variants that change a hypothesis, a quantifier, a constant or an equality case); some questions also offer "one of
the remaining options is correct, but a stronger result can be proven". The agent must answer with the final choice label inside
`<answer>...</answer>`. A task is scored 1 if the label is the correct choice, else 0. The agent sees neither the
correct choice nor the source paper, and has no internet access.
