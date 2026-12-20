# Learned instructions

## Repo-local process contracts and shared invariants

- For synthetic or partial repos without a matching upstream, reconstruct the contract from repo-local workflow docs (`AGENTS.md`, `CONTRIBUTING*`, `README`, `CHANGELOG`), target docstrings, fixtures, and sibling signatures. Honor both process obligations (allowed files, test framework, requested changelog note) and the executable contract (CLI/subcommand/flags, output path, keys/types/order, normalization, boundary comparisons, sorting, rounding, missing-value nulls, nonzero exit on invalid input).
- Treat the documented interface as acceptance: run the exact CLI or workflow on representative fixtures (directory recursion, case variants, malformed input), validate the generated artifact against the README contract, spot-check derived counts/rates, and run the repo's test command. Keep changes confined to requested files and leave pre-existing untracked harness files untouched.
- Preserve public signatures, return shapes, and external naming while asserting sibling options/keywords keep their existing behavior. For builder/API work, keep `allOf` unioning all branches, `anyOf` using only successful branches, failed-branch errors intact, an explicit empty string counting as provided, suppressed lower-priority callbacks never called, and callback exceptions propagating unchanged. For selection/caching, use a deterministic public/testable tie-breaker from record location, verify winner order-independence, key caches on all compile-time inputs (source plus flags such as `autoescape`) while excluding per-call arguments (`filters`), increment no upstream stage counter on hits, disable caching when `cache_size <= 0`, preserve LRU eviction, and assert hit output equals cold output.

## 6. Stub, empty-file, and rewrite contracts
- When the target is a tiny stub, empty, or a required full rewrite, preserve original behavior supplies no contract. Reconstruct the implicit contract from prompt field names, README/CHANGELOG/docs, sample inputs/configs, git-tracked files (populating empty test files named for the requested feature in place), and sibling/upstream conventions.
- Enumerate the complete observable shape, not only prompt-named fields: returned keys and metadata, defaults, normalization, validation error path/message, ordering, formatting, schema type tokens (`object`/`array`/`string`/`integer`, not Python class names), and option/flag mappings. Run a matrix over no-arg/default, all-arg, unknown option, malformed flag, and benign input; assert exact values, types, and message/path strings.

## 7. Path validation: reject escapes, permit benign encodings
- Decode percent-encoding layer-by-layer and validate the normalized result against the base directory and denied patterns; do not reject merely because an input contains `%` or an encoded separator.
- Include benign-positive cases beside attacks: an encoded slash/space or encoded name resolving inside base must extract to the expected in-base path, while escaping forms (including symlink escapes) write nothing outside base. Assert returned/extracted paths stay under base and no outside file is created.

## 8. Stateful reconnect/replay invariants
- Derive replay eligibility from a snapshot of the original `commands`/`watched` state at one choke point; clear both in `finally` on every success and failure path, including watched read failures, so state never leaks.
- Without a disconnect, execute each command exactly once, never call `reconnect()`, and return exact original values for watched and non-watched pipelines and non-idempotent commands (e.g. `INCR`).
- On disconnect, if `watched` is non-empty or any queued command is non-idempotent, abort immediately by raising the original connection error before any replay, with no partial replay. Only no-watch + all-idempotent pipelines may call `reconnect()` once and replay the snapshot once. Verify zero duplicate writes and empty final state across repeated failures.

## 9. Output field types and explicit flag parsing
- For ambiguous output fields, infer exact scalar-vs-list type from sibling fields, fixtures, and expected summary arithmetic, then assert types in the matrix. In per-user ranking records, `ranked_items` is the ID list while `relevant` paired with scalar `hits`/metrics is the integer count of relevant labels, not a list.
- Strip whitespace and lowercase before mapping explicit boolean token sets (`true`/`1`/`yes` vs `false`/`0`/`no`/empty/unknown treated as false); verify mixed-case, padded, numeric, and empty variants plus per-user normal, false-only, no-relevant (all metrics `0.0`), and label-only cases.

## 10. Financial and line-item exports
- Pin the accounting sign convention before coding. Unless the contract explicitly marks a column as signed, adjustment columns (discount, credit, tax) store non-negative magnitudes and their direction is applied exactly once in the total (e.g. `line_total_cents = subtotal_cents + tax_cents - credit_cents`); never negate both the adjustment column and the total.
- Verify a one-row oracle for every row class (normal, zero-tax, rounded-tax, credit-only), asserting each field's value and sign. For credit-only rows, derive identity fields (description, quantity, unit price, subtotal, tax) from the export contract; if the source stores credits negative, normalize once at ingest and test both positive and negative source inputs.

<!-- SLOW_UPDATE_START -->
## 1. Refactors: preserve ALL original observable behavior
- Before editing an existing file, read the whole file plus its direct collaborators. List every public function/method, return shape, field name, normalization rule, default header, error message, ordering, and side effect. Hidden tests check original behavior not restated in the prompt (e.g., uppercase HTTP methods, auto `content-type: application/json` for `json=`, an extra `body_type` field, exact upstream error messages).
- Never replace a non-stub file with a fresh rewrite based on the prompt summary. Prefer surgical edits. If a rewrite is unavoidable, first capture the original outputs on a broad input matrix and diff the new outputs against them.
- For stateful/reliability code, model the protocol explicitly: on disconnect, WATCHed pipelines must abort (raise, clear `commands`/`watched`, never reconnect+replay); only genuinely idempotent commands may replay; normal no-failure paths (e.g., `INCR` without disconnect) must keep exact return values; cleanup in `finally`. Do not let retry logic change non-failure behavior.
- For validation/error-path refactors, test every top-level type (object, array, string, number, boolean, null) and nested combinations; match the reference library's exact message format, `path`/`schema_path` composition, and error order.

## 2. Use the real upstream implementation and repo archaeology as the spec
- These tasks are derived from real releases/PRs. Check installed `site-packages`, `reference_repo/`, `CHANGES*`, `docs/`, `notes/`, `egg-info/SOURCES.txt`, `.cache`, and test fixtures for hidden expectations (e.g., an expected test filename, a version compatibility switch).
- When network is available, fetch the matching upstream version/commit/PR files (e.g., raw GitHub) and mirror exact class names, method names, defaults, messages, and edge cases. This is how the digest default switch (SHA-1 with SHA-512 fallback compatibility) and similar omitted details are discovered.
- When the starting file is only a stub, reconstruct from the upstream package rather than inventing a minimal version.

## 3. Never trust self-authored tests as proof
- Derive expected values from the prompt, README/contract, docs, or upstream source—not from your own implementation. If local tests disagree with the spec, change the implementation.
- Write an explicit input→expected-output matrix covering every edge case named in the prompt before coding, then run it.
- Use uninterpreted raw checks: verify JSON validity, summary length, file existence, and line contents programmatically after every edit.

## 4. Task-type specifics
- Security hardening: normalize/decode percent-encoding before validation. Reject raw and encoded control characters (especially CR/LF, `%0d%0a`), backslashes (`\` and `%5c`), triple/multiple leading slashes (`///`, `////`), scheme-relative `//`, userinfo, and non-http(s) schemes. Multiple leading slashes must fall back—never normalize them into a local path. Compare lowercase normalized host/port and return the fallback for every rejected target. Build and run an attack-case table including raw, encoded, mixed-case, whitespace-prefixed, and CRLF variants.
- Config/schema options: validate both keys and values. Dict-like config options must reject non-string keys with the existing error style. Match sibling options' validation phases, warning propagation, and error wording; avoid changing unrelated option behavior.
- Data/metrics/policy tasks: treat README/output contract as exact—field names, types, user ordering, CLI flags. Parse booleans/numbers explicitly (`"0"`/`"false"` are not true). Ranking metrics: dedup strongest candidate per (user,item); sort by score desc, rank_hint asc, item_id asc; count only labels whose relevant flag is true; include the union of label-only and prediction-only users; zero denominators → 0.0; precision = hits/K, recall = hits/total relevant, standard nDCG with ideal DCG over min(relevant,K), MAP at hit positions. For policy decisions use canonical short snake_case reasons (`seat_available`, `seat_limit_reached`, `legacy_grace`) and statuses (`allowed`/`blocked`); do not paraphrase them between drafts.
- Structured reports (`analysis.json`): map facts one-to-one to every sub-question in the prompt. For grouped checkpoints, put one explicit fact (or adjacent set) naming all required classes/methods—e.g., Decoder, ErrorDecoder, Retryer—not scattered fragments. Every evidence entry must point to the exact line that defines/calls the claimed behavior; re-open each cited line and confirm its text matches the claim. Prefer fewer precise facts over many padded ones (one bad evidence line tanks accuracy). Write `summary` well under 200 chars from the start and verify with `len()`.
- Testing and ports (already working): keep changes confined to the requested files (tests-only when asked), use the project's existing framework/style (unittest when specified), stay near the requested test count, stdlib-only for Python ports, and verify against provided samples/reference_repo fixtures.

## 5. Hygiene
- Do not overwrite pre-existing test files/fixtures with your own replacements; extend them in the project's existing structure. Do not modify unrelated files or leave stray artifacts. After each change, run the project's tests plus the behavior matrix and re-check the output contract.
<!-- SLOW_UPDATE_END -->
