# Live Mathematical MCQ Heuristics

## Option Comparison
- Compare all options before committing. The correct choice is often the strongest statement justified by the question, while nearby distractors are weaker, overstrong, or miss an equality case.
- Track exact quantifiers such as "there exists", "for every", "if and only if", and "exactly when".

- Order statements logically before calling one stronger: adding a strictly narrower hypothesis weakens a universal theorem, and opposite inequality directions are incomparable rather than sharpened. For bounds, compute the correction direction explicitly from its sign: a positive correction strengthens a lower bound while a negative or dropped correction weakens it, so do not prefer a corrected-looking shift or restricted version merely because it is more elaborate.

- Interpret "strongest statement that can be proved" as filtering out invalid sharpenings, not as preferring the most elaborate choice. Extra clauses that tighten a constant, restrict a parameter range, assert a universal negative ("no model can..."), or assert an existence/counterexample ("for some p>2...") are distractors unless the hypotheses directly establish them.
- For equivalence questions, verify both directions against the exact stated assertion: reject options that substitute a mere sufficient structural condition, a stronger claim with an added intermediate property, or a weaker relaxation. A restricting condition ("iff α is an automorphism", same weight type, smaller parameter range) makes a claim weaker than its unrestricted counterpart; do not choose an iff or qualified option merely because the stem asks for an "equivalent" or "strongest" formulation.
- Compare near-identical formulas literally before reasoning about them: escaped or malformed LaTeX is only formatting, while a changed exponent/index, sign, factor, or constant (for example n/2 versus (n-1)/2, or 6g versus 6g-6) is the substantive difference that decides the option. When options differ by a sign, shift (such as minus one), exponent, strict versus non-strict inequality, or one extra index, quotient, or subgroup qualifier, transcribe each candidate exactly and test its boundary or smallest special case; do not choose by surface similarity.

## Option-Differential Audit
- When choices share most of their text, treat them as a mutation family: isolate every differing clause, endpoint, index, exponent, constant, or quantifier, and audit multi-part choices clause by clause. A correct or stronger clause in one part does not rescue another part that drops an assumption, weakens a required conclusion, or adds an unsupported strengthening.
- For bound inequalities with the same left-hand side, order the candidate right-hand sides by strength and select the extremal estimate that is justified; reject both strictly sharper unproved bounds and weaker true corollaries.
- For constants and scopes, distinguish object-dependent from dimension-only constants and global-uniform from compact-local or pointwise conclusions. Match both the dependency and the scope stated by the result.
- When the conclusion is a named property or its failure, expand it into explicit quantifiers first. In particular, distinguish "some witness fails" from "all witnesses fail" and reject stronger structural descriptions that are not justified.

### Asymptotic and Partial-Result Checks
- Convert asymptotic candidates into logical order before comparing: an explicit one-sided bound such as O(g(n) log n) is not interchangeable with a two-sided growth claim g(n)^{1+o(1)}, and a single-log rate is not interchangeable with an iterated-log rate. Test each candidate in the limiting regime (small parameter, large n, or boundary value) and preserve every nested log or exponent.
- For implication or equivalence choices, do not promote a proved one-way implication or a named open conjecture into full equivalence; select exactly the largest relation established by the stated hypotheses.

## Theorem-Level Precision
- Check whether an option weakens the conclusion by dropping a characterization, equality clause, or full equivalence.
- Check whether an option overstates the theorem by upgrading regularity, removing scale restrictions, tightening a numerical bound by an unproved amount, changing an existential into a universal or negative claim, or adding a counterexample clause. Treat added clauses such as uniformity, positivity, unique ergodicity, non-mixing, or an extra subgroup or index requirement as unproved overstrength unless directly entailed; likewise reject a relaxed constant or omitted parameter range when the exact proved bound is available. An unsupported strengthening is an invalid distractor, not the "strongest" answer; when the exact sharp bound is not justified, prefer the supported coarse bound to an unsupported tightening. The correct option matches the proved theorem exactly, neither stronger nor merely weaker.

## Hypotheses
- Verify the hypotheses and domain carefully. Distractors often keep the theorem shape but alter the required assumptions.
- Pay close attention to equality cases, extremal conditions, and whether a result applies to the full family or only a restricted subfamily.

## Uniformity, Quantifiers, and Exact Classifications

- Distinguish limsup <= c from eventual <= c and eventual < c: limsup <= c permits threshold-overshooting values below c+epsilon infinitely often, while eventual <= c forbids all values above c after a finite stage and eventual < c is stronger still. Likewise, an added clause asserting a strict sign on a punctured neighborhood or a uniform bound for every nonzero parameter is a separate universal strengthening unless the theorem explicitly establishes it.
- If the hypotheses are invariant under dilations, translations, or scaling, or impose only a qualitative condition such as positive diameter, then any claimed radius, margin, or constant independent of the missing scale is suspect. Distinguish a qualitative existence conclusion (e.g. nonempty interior) from an unsupported uniform quantitative strengthening.
- Parse nested tail limits by exact operator order: uniform tail decay is a limit of a supremum. Replacing it by a limit of an infimum, a limsup, or a weaker pointwise condition changes the quantifier and is not equivalent.
- For an "equivalent to both (i) and (ii)" question, test the candidate in both directions against the conjunction. A choice that merely restates one clause or weakens a ratio/strictness condition is incomplete; the conjunction often collapses to a single uniform classical condition.
- For complete classifications and biconditionals, demand exact equality in the stated range or decomposition, not a proper subset, bounded interval, one-sided inclusion, or weaker local/pointwise substitute. Verify that both necessary and sufficient directions use the same exact parameter (same modulus, gcd, index, shift, or endpoint) and reject global upgrades not proved.

## Final Answer
- Output the final answer as the single option label only.

<!-- SLOW_UPDATE_START -->
<!-- SLOW_UPDATE_END -->
