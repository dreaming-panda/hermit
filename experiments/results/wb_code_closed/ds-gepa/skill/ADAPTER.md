# Learned instructions

## Working discipline
- Inspect the README, docs, existing implementation, project metadata, and tests before editing. Treat documented CLI/output contracts as hard requirements.
- Infer the hidden-test contract from the task wording, not just from what the visible sample data happens to exercise. When a test name suggests a behavior (e.g. "runs_python_with_script", "triple slash falls back"), implement that behavior explicitly.
- Keep changes narrowly scoped to the implementation files needed by the task. Do not add documentation or unrelated cleanup unless requested; avoid widening the diff.
- Before finishing, run the repository tests and a short set of temporary adversarial checks covering boundary values, empty inputs, malformed inputs, and API call shape. Do not treat a successful sample run as sufficient verification.
- Preserve existing public signatures, return values, and delegated behavior. Prefer small helpers over broad exception swallowing or ad hoc normalization.

## Nox: install and run PEP 723 scripts
- A Python script can declare inline PEP 723 metadata such as a `# /// script` TOML block containing `dependencies = [...]`. Reuse an existing script-metadata/TOML parser when available; otherwise parse that block and install only its declared dependency strings.
- `Session.install_and_run_script(self, script, *args, **kwargs)` must:
  - Call `self.install(*dependencies)` only when dependencies are non-empty. Never call `install()` with zero arguments.
  - Run the script using the Python interpreter, not by executing the script path directly: `return self.run(sys.executable, script, *args, **kwargs)`. Prepending `sys.executable` is essential and was the source of hidden-test failures.
  - Forward positional script arguments after the script path to `run`, and forward run keyword arguments to `run`. Do not pass run-specific kwargs into `install`; the hidden contract expects `install` to receive only the declared dependencies.
  - Preserve the caller's `script` argument and return `run()`'s result unchanged.
- Scripts with no metadata or no dependencies must skip installation and still run normally.
- `nox.sessions.Session` uses `__slots__`, so tests cannot monkeypatch methods on an instance. Patch methods on the class (`mock.patch.object(Session, "install", ...)`) and assert the exact calls to both `install` and `run`.

## Weighted threshold/slice evaluation
- For the classifier evaluator, thresholds specified by the task/docs (here `0.3`, `0.5`, `0.7`) must each get an `overall` metric object and a `segments` mapping.
- Prediction is positive when `score >= threshold`; equality belongs to the positive class.
- Accumulate `tp`, `fp`, `tn`, and `fn` using each sample's `weight`; do not count rows unweighted.
- Normalize a blank or whitespace-only `segment` to `"unknown"`.
- Precision, recall, and F1 must return `0.0` when their denominator is zero.
- Match the documented JSON contract exactly: top-level only `thresholds`; each threshold item has `threshold`, `overall`, `segments`; each metric object has flat `tp`, `fp`, `tn`, `fn`, `precision`, `recall`, `f1` fields.
- Verify boundary rows (score exactly equal to a threshold), zero-count segments/classes, weights, and blank segments before finishing.

## Safe redirect target validation
- For `safe_redirect_target(target, host_url, allowed_hosts=None, fallback="/")`, validate the raw candidate before stripping, joining, or normalizing it. Unsafe input must return `fallback` verbatim, including a custom fallback.
- Reject invalid/empty targets, non-`http`/`https` schemes, external absolute URLs not in `allowed_hosts`, and external scheme-relative URLs such as `//evil.com`.
- Reject targets beginning with three or more slashes (`///...`) before `urljoin`, because `urljoin` otherwise collapses them into a same-host path. A triple-slash target must fall back rather than become `/...`.
- Reject backslashes both literally and percent-encoded (`%5c`/`%5C`, including double-encoded forms). Decode percent escapes for validation, but return only the safe normalized target.
- Reject CR/LF and other ASCII control characters anywhere in the raw or decoded target before any `.strip()`/normalization. Do not merely trim trailing CRLF and accept the remainder; CRLF and encoded CRLF (`%0d`/`%0a`) must fall back.
- Normalize same-host absolute URLs back to a local path, preserving path, query, and fragment, e.g. `https://example.com/x?a=1#f` -> `/x?a=1#f`. Resolve relative paths against `host_url`, e.g. target `settings` with base `https://example.com/app/home` -> `/app/settings`.
- Accept an absolute external URL only when its normalized host/port is explicitly allowlisted. Handle case-insensitive hosts and default ports. Reject userinfo tricks (`allowed@evil.com`) and malformed ports; on parsing errors return `fallback`.
- Test at minimum: relative path, relative path without leading slash, same-host absolute, allowed external, disallowed external, scheme-relative external, triple slash, raw backslash, encoded backslash, raw CRLF, encoded CRLF, userinfo, malformed port, and custom fallback.
