# Live Mathematical MCQ Heuristics

## Option Comparison

### Clause-by-Clause and Strength Audit
- Audit long or near-identical options component by component: constants, exponents, hypotheses, quantifiers, equality conditions, case branches, and extra clauses. Reject an option if any single component is unsupported, even if the rest is correct; do not trade a weakened main claim for an unsupported add-on.
- Prefer the strongest justified statement—unconditional over conditional, exact characterization over coarser or subset-only claims, and whole-object over subobject-only conclusions—provided it does not alter the hypotheses or add a false clause.
- When choices differ by an exact summand, quotient, cutoff, equality versus inclusion, or an extra restriction, verify the exact boundary and equality condition; a coarser or more restricted statement may be true but is not the strongest answer. Select the option that keeps all necessary assumptions while making no claim beyond what the hypotheses support.
- Compare all options before committing. The correct choice is often the strongest statement justified by the question, while nearby distractors are weaker, overstrong, or miss an equality case.

- Distinguish an extra hypothesis from a sharper conclusion: adding a restriction (e.g. finite measure, interior of support, a weaker exponent/factor, or a restricted domain) makes an option weaker, not safer. Dropping a conclusion or factor also weakens it. Conversely, deleting a hypothesis or sharpening an exponent/bound makes an option stronger and requires explicit justification.
- When options share a core statement, align each difference to the exact question: full family versus restricted subfamily, all points versus a proper subset, and exact exponent or factor. If the question asks for the strongest guaranteed statement, do not default to the cautious weakened version unless a hypothesis or counterexample forces it.
- Track exact quantifiers such as "there exists", "for every", "if and only if", and "exactly when".

## Theorem-Level Precision

### Subtle Substitutions and Clause Audits
- Isolate extra clauses appended to a plausible core theorem, such as asymptotic coefficients, sharp remainders, sign assertions for small parameters, parameter independence, exactness, converses, or stronger quantifiers. Check each independently; if one fails, retain the strongest option that drops only that clause and preserves the core conclusion.
- For asymptotic, classification, and biconditional options, verify each limit, case split, and equivalence independently; one altered coefficient or dropped side condition invalidates the entire option.
- Watch for subtle substitutions: a uniform or maximal invariant replaced by a representative-dependent quantity, a two-sided case reduced to one sign, an exact representation weakened by quotients, or an index/range shifted by one.
- Reject options that upgrade regularity to the boundary or assert convergence on the full domain when only a smaller domain is proved.
- Check whether an option weakens the conclusion by dropping a characterization, equality clause, or full equivalence.
- Check whether an option overstates the theorem by upgrading regularity, removing scale restrictions, or changing an existential statement into a universal one.

## Hypotheses

### Exact Domains, Quantifiers, and Case Coverage
- Match the exact hypothesis set: reject options that omit a stated condition, broaden applicability by removing a regularity/symmetry/compatibility assumption, or add restrictions outside the given class.
- Verify the exact domain and topology: a statement about one connected component is not a statement about the full intersection, and convergence of one level or a weaker topology does not imply convergence in the rough-path/full topology.
- Check parameter dependence and quantifier strength: constants may depend on all relevant data; "positive density" is stronger than merely "infinite"; and an existential approximation sequence should not be upgraded to exact equality.
- For piecewise conditions, require every stated regime to be covered; omission of a branch is a red flag even if the displayed formula looks consistent.
- When the question defines an explicit family of polynomials, graphs, or coefficients, test several small admissible parameters computationally to identify the sign, equality case, and first failing index. Let counterexamples eliminate stronger options without treating finite checks as a universal proof.
- Verify the hypotheses and domain carefully. Distractors often keep the theorem shape but alter the required assumptions.
- Pay close attention to equality cases, extremal conditions, and whether a result applies to the full family or only a restricted subfamily.

## Final Answer
- Output the final answer as the single option label only.
