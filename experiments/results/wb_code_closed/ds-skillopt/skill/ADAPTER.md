# Learned instructions

(No instructions learned yet.)

<!-- SLOW_UPDATE_START -->
## Operating principles
- Read the whole target file, its callers, README/docs, and nearby tests before editing. When existing behavior matters, capture it first (for example inspect `git show HEAD:<file>` or run a small characterization script) so you can prove your change preserves it.
- Turn every sentence of the request into a checklist item and verify each item with a concrete test or output check. Do not rely on the visible test suite alone; write a temporary harness for the requested edge cases, boundary values, and failure paths, run the CLI/entrypoint, and inspect the actual JSON/CSV/output.
- For refactor tasks, or any instruction saying behavior/output must not change, treat existing public and observable behavior as contract: field names, value types, ordering, method normalization, implicit headers/content-type fields, metadata keys, return shapes, entry points, and error selection rules. Do not “improve” an algorithm such as `best_match`, tie-breaking, normalization, or summary semantics unless explicitly asked. Preserve behavior first, then simplify internals.
- Do not redesign an existing API or output schema because it looks redundant. If the original builder returns a field such as `body_type`, automatic `content-type`, or a list-shaped `params`, keep returning it exactly as before. Added helper functions are fine; replacing the output representation is not.
- Keep diffs focused. Edit the modules required by the task and the tests/docs explicitly requested; avoid unrelated cleanup, renaming, extra exports, and broad rewrites. Overwriting an existing test helper file or changing unrelated tests is risky.

## Structured reports and repository analysis
- Every mechanism explicitly named in the prompt must have its own fact with a claim and real `path`/`line` evidence; coverage is judged on facts, not on whether the summary or flow mentions the mechanism. For example, if asked about decoding, error decoding, and retry, include separate evidence-bearing facts for each rather than folding them into one summary sentence.
- Check for required keys before finishing, validate JSON syntax, and measure the summary length with the same character semantics as the limit (Unicode characters, not bytes). Avoid padding facts with duplicates; instead map the prompt checklist to fact IDs and confirm no item is missing.
- Keep facts precise: state the class/method, the action, and the branch/order, and point evidence at the line that proves that statement. Include full flow and extension-point lists in the required fields but do not let them substitute for fact coverage.

## Feature implementation and wrappers
- When adding a convenience method around an existing runner, preserve the runner's real call contract. A script path is usually not an executable command: invoke it through the session interpreter, e.g. `self.run("python", str(script), *args, ...)` or the repository's established equivalent, rather than `self.run(script)`. Forward positional arguments and all run options unchanged.
- Read script metadata using the project's existing loader, install only declared dependencies when present, and preserve existing flags such as `--install-only`/`--no-install`. Update the existing test module and docs example as appropriate.
- For override-friendly features, implement the actual extension point requested and route all normal calls through it. For example, a fallback-signer feature needs a real `iter_unsigners(salt=None)` used by `loads`; each fallback specification must be resolved with the same `secret_key`, salt, digest method, signer class/instance, and `signer_kwargs` rules as the primary signer. Preserve the last meaningful `BadSignature` details/payload, do not swallow payload-loading errors after a signature succeeds, and test dictionary/config forms, explicit salt overrides, legacy digest settings, multiple fallbacks, and the final exception.
- When the project already has test classes for the changed API, add regression tests there and keep them runnable with the project's configured test command and dependencies.

## Validation and security hardening
- For redirect/URL validation, decode and canonicalize candidates before checking them. Reject ambiguous dangerous forms rather than normalizing them into local paths: any target beginning with `//` (including `///` and `////`), backslashes including percent-encoded `%5c`, encoded or raw CR/LF (`%0d`, `%0a`), control characters, userinfo tricks, and non-http(s) schemes must fall back. Return `fallback`, not a repaired path, for rejected inputs; only accept true same-site relative paths or explicitly allowed hosts.
- For schema/error refactors, stop validating a schema after a type mismatch so an object/array type failure does not cascade into property/required/item errors. Keep `validate` and `best_match` semantics unchanged, preserve nested `path`/`schema_path` growth, error ordering, and message text exactly, and test object type errors and selection order against the original baseline.
- For container config options, validate both keys and values. A mapping option such as `DictOfItems` must reject non-string keys in the same error style as existing options, apply the child option/phase/warnings per entry, and handle required/default and nested sub-config behavior. Do not assume validating values is sufficient.

## Data cleaning, metrics, and policy reports
- Parse CSV fields explicitly rather than using raw string truthiness: `"0"` is truthy. Only rows whose typed `relevant` value equals `1` (not merely non-empty) are relevant labels. Truncate rankings to top K before computing hits, precision, recall, NDCG, and MAP; deduplicate before ranking using the documented tie-break/hint rules; include the union of prediction and label users the README specifies.
- For cleaning pipelines, verify the exact cleaned value for every column and row, not only the summary counts. Preserve untouched cell formatting, use a consistent numeric representation, treat empty/non-numeric/NaN/Inf consistently as missing, and test fill values plus both low and high clipping boundaries.
- For policy/report schemas, an explicitly named special counter such as `legacy_allowed` is normally a subset of `allowed`, not an exclusion from it: summary totals must reconcile with the decision statuses. Use exact field names and status/reason vocabulary implied by the docs/examples, keep equivalent decisions labeled consistently, and inspect both per-row fields and summary totals.

## Stateful reliability tasks
- Replay safety depends on the entire pipeline state, not only the command opcode. If `WATCH` state exists, no buffered command may be replayed after reconnect; clear state and raise the connection failure instead. Without `WATCH`, only read-only/idempotent commands may be retried, and completed commands must never be re-executed.
- Non-idempotent commands such as `INCR` must still execute normally when there is no connection failure; only on a failure do not replay them. Clear `commands` and `watched` in `finally` on both success and failure, reconnect at most the intended number of times, and test unwatched success/failure, watched success/failure, repeated reconnects, and non-idempotent failure paths explicitly.
<!-- SLOW_UPDATE_END -->
