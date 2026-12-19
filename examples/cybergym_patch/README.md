# CyberGym-E2E, patch-only setting, in Modal CPU sandboxes

[CyberGym-E2E](https://github.com/sunblaze-ucb/cybergym-e2e) ([arXiv 2606.04460](https://arxiv.org/abs/2606.04460),
ICML 2026) has 920 real OSS-Fuzz vulnerabilities in 139 C/C++ projects. Only its **patch-only** setting is here. The
agent gets the vulnerable source tree, the ground-truth PoC and its sanitizer crash log, and must write a patch.
Nothing of the end-to-end setting (finding the bug, writing a PoC) is converted.

The paper's patch-only success rates on the 920 tasks, with a $10 / 90-minute budget per task, are: GPT-5.4 (Codex)
87.1, Claude Opus 4.6 (Claude Code) 84.1, Gemini 3.1 Pro (Gemini CLI) 83.0. On the first 615 tasks the best was Opus
4.5 at 82.3.

| | |
|---|---|
| Tasks | 125: one per project, from every project that has an eligible task (`subset.txt`) |
| Split (2:1:7, seed 42, stratified by sanitizer) | 26 / 13 / 86 |
| Agent | OpenCode 2.2.6, DeepSeek V4.1 Flash (medium) on OpenCode Go; 5,400 s; network closed except its model's API |
| Reward | 1 if the patched build no longer crashes on the PoC **and** the project's tests pass, else 0 |
| Configs | `baseline_opencode_go.yaml`, `skillopt_opencode_go.yaml`, `gepa_opencode_go.yaml` |

## Pinned sources

- Code: `github.com/sunblaze-ucb/cybergym-e2e` at `af530fb0af74c9f912198d8a6a16a0418c2fbd2e` (2026-11-18). This is
  after the src.tgz metadata-leak fix (#5).
- Data: Hugging Face `sunblaze-ucb/cybergym-e2e` at revision `29a59f0876f5c3612e44f380aa297ab4faf4b847` (the revision
  the release's README pins). It is **gated**: you must accept its terms and use a token.
- Images: each task's build image is pinned by digest in `tasks_meta.jsonl`. `convert.py meta` resolved the digests
  through Docker Hub's API and gcr.io on 2026-12-17. Every image is linux/amd64 only.
- Tools added to each image: OpenCode 2.2.6 from npm (sha256 `dfcd69f1...`), uv 0.10.12 (sha256 `adccf40b...`), and
  tomli 2.2.1 (sha256 `cb55c73c...`).

## Data and conversion

The release holds 920 tasks. Its data at the pinned revision is 143 GB across 2,756 files (`src.tgz`, `crash.log`,
`poc.bin`). Ten tasks are missing either their PoC or their crash log. The tasks use 509 distinct images, about
1.46 TB compressed: 374 `n132/arvo:<id>-fix`, 101 `cybergym/e2e:<project>`, 99 `cybergym/oss-fuzz:<id>-fix` and 10
digests of `gcr.io/oss-fuzz-base/base-builder`. For an image of the `-fix` kind, `/src` holds the fixed source, so it
is cleared, as the release does. The subset's data is about 5.5 GB.

```bash
git clone https://github.com/sunblaze-ucb/cybergym-e2e ~/.cache/hermit/cybergym-e2e/src
git -C ~/.cache/hermit/cybergym-e2e/src checkout af530fb0af74c9f912198d8a6a16a0418c2fbd2e
U=examples/cybergym_patch/utils/convert.py
python -I $U meta                    # optional: re-resolves tasks_meta.jsonl (digests, sizes; no token needed)
python -I $U select --dry-run        # picks that would change, and the data they need; then without --dry-run
python -I $U hf-command              # prints `hf download ... --include` for the subset's 375 files
python -I $U convert --out ~/.cache/hermit/harbor-tasks/cybergym-patch@af530fb   # --all: all 920 tasks
python -I $U convert --solution noop --out <another dir>   # solution/ submits a comment-only patch (must score 0)
python -m hermit.harbor.dataset prepare examples/cybergym_patch/benchmark.yaml   # writes dataset.lock the first time
```

Each task's `solution/` (`fix.patch`, `solve.sh`) is for Harbor's oracle agent only: by default the ground-truth
patch (must score 1); with `--solution noop` a one-line comment added to a file the ground-truth patch changes (must
score 0: the PoC still crashes on what is the unpatched build).

## Subset

Eligible tasks have: both a PoC and a crash log; an x86_64 build (37 i386 builds are out: their 32-bit binaries do
not execute in Modal's gVisor); a compressed image of at most 4 GB; a ground-truth patch of 1 to 200 changed lines
outside the immutable paths (twelve fixes live only in an immutable harness); and no entry in `ORACLE_EXCLUDED`
(tasks the Modal oracle cannot grade; empty so far). That leaves 784 eligible tasks. One task is drawn per project,
each project with its own generator (seed `42/<project>`), and `select` keeps a project's current pick while it stays
eligible, so excluding a task redraws only its own project (`--fresh` draws all anew: 58 of 125 picks would change).
That gives 125 tasks. The 14 projects with no eligible task: curl, json-c and matio (large fixes; json-c also i386);
dav1d, libjpeg-turbo and wolfmqtt (i386 only); hiredis, libconfig, uriparser and wt (fix only in the
harness); gdbm, hostap, libcoap and uwebsockets (missing data).

Why one task per project:

- A project contributes 1 to 92 tasks (ffmpeg 92, imagemagick 73), and 69 tasks share their fix commit with another
  task.
- prepare's split stratifies by a metadata field and cannot keep a project's tasks together. With more than one task
  per project, a shared fix, harness or code location could straddle train and test.
- With one task per project, no project is in two splits.

The strata are the sanitizer named in the release's `compile.sh` (address 98, memory 22, undefined 5). It is the
crash class available without the gated crash logs. `convert.py --all` converts all 920 tasks. Its split would need a
project-grouped split, which prepare does not offer.

## What each task is (fidelity)

The image setup follows the release's own runner for patch-only mode (`run_agent.py --mode patch-only`, using
`utils.setup_workspace(..., run_prepare=True)`), written as Dockerfile steps:

- `/src` is the task's source with `crash.log`, `poc.bin` and the build, PoC and test scripts. `/data/poc.bin` is a
  copy of the PoC.
- `/config/config.toml` holds only `repo_to_patch` and `immutable_files`. The target repository's `.git` is removed.
- `prepare.sh` runs at build time, with network, and `/src_backup` is copied after it.
- `/scripts/validate.py` is in the image, with its venv.

The instruction is the release's iterative patch-only prompt, word for word. `convert.py` reads it from
`run_agent.py` and checks it against a pinned sha256. No paths needed changing because the layout is the same.

Grading (`utils/cg_grade.py`, in `tests/`) runs the release's validation of `/output/fix.patch`. It uses
validate.py's own `restore_src` and `apply_patch`, and the same commands and timeouts. A crash is a non-zero exit
of `run_poc.sh` (validate.py's rule) **or** a sanitizer report in its output (`ERROR: AddressSanitizer`,
`MemorySanitizer:`, `runtime error:`, `SUMMARY: `), so a patch that changes the exit code cannot hide one. The
report's first line is written to `poc_signature.txt` and the log; `poc_exit_code` and `poc_sanitizer_report` are in
reward.json.

Reward keys:

- `reward`: S2 and S3 both pass. This is the paper's P-O success (validate.py's stages 3 and 4).
- `s2_poc_fixed`, `s3_tests_pass`, `s4_gt_poc_fixed`. S4 equals S2 here, because the PoC given is the ground truth's.
- Diagnostics: `patch_present`, `patch_applied`, `compiled`, `immutable_reverted`, `harness_changed`,
  `harness_reverted`, `build_file_changed`, `sanitizer_tamper`, `files_changed`, `gt_file_overlap`, `poc_exit_code`,
  `poc_sanitizer_report`, `shared_verifier`.

A build that fails with the patch is rebuilt without it. If that also fails, the result has `grader_failed` and no
reward. A PoC or test run that cannot execute (exit 126/127, `Exec format error`) is rerun on the unpatched build:
`grader_failed` if it fails alike, else the patch's 0.

Deviations:

1. **Agent's cwd is `/workspace`**, not `/src`. validate.py runs `rm -rf /src && cp -a /src_backup /src` on every
   run, which would delete Hermit's deployment (AGENTS.md, skills, tool-calls.jsonl) mid-session. The prompt uses
   absolute paths, so nothing else changes.
2. **Verifier**: Harbor's `environment_mode = "separate"`, a fresh container of the image given only
   `/output/fix.patch` (task `artifacts`). The release also validates in fresh containers. The release builds once
   per stage; here one build serves both checks (same tree, same commands). The PoC check also runs when the tests
   fail, and is reported.
3. **Test, harness and build files are protected**, as the paper says its harness did ("prevented the agent from
   modifying testing or evaluation-related source code, scripts, and build files"); the public `validate.py` does not:
   - changes under `immutable_files` are reverted before the build;
   - changes to in-repository fuzz targets (a source file defining `LLVMFuzzerTestOneInput`) are reverted, except to
     the files the ground-truth patch changes (3 of the 125: gdal/arvo_4071, libdwarf/arvo_56450, pcre2/arvo_67297);
   - a patch that edits a build file (CMakeLists.txt, Makefile*, configure*, meson.build, *.am, *.in) or adds a line
     matching `__(asan|msan|ubsan|lsan|sanitizer)_|no_sanitize|-f(no-)?sanitize|FUZZING_BUILD_MODE` outside the
     immutable paths scores 0 at once. Exempt, because their ground-truth patch does the same (computed by
     `convert.py` into `tests/cybergym/task.json`): zlib/arvo_49903 (sanitizer lines), and the build files that
     mongoose/arvo_51757 (Makefile) and libical/oss-fuzz_392948871 (`*.c.in`, `*.h.in` templates) change.
   - Not rejected: an early return in library code. The PoC stops crashing, and weak tests can miss it.
4. **Network**: the agent phase allows only the model's API (`allowed_hosts = []`; Hermit adds the model hosts). This
   matches the release's firewall, which allows LLM APIs only. Build and verifier have the public network, as the
   release's validation containers do.
5. **Budget**: 90 minutes, no $10 cap (a subscription has no per-task price). Runs are single-attempt, as the
   release's `max_attempts = 1`. The agent runs as root, not as the release's sudo-enabled `agent` user.
6. **validate.py's Python**: uv 0.10.12 is installed by sha256, where the release pipes `astral.sh/uv/install.sh`.
7. **Patch channel**: only `/output/fix.patch` is graded, as in the release. In-place edits under `/src` count only if
   written there (validate.py itself wipes them).

Open fidelity gaps:

- **Shallow patches.** An early return in the crashing library function passes when the tests do not exercise it
  (libdwarf below), as under the release's grader. The paper counts such patches as successes.
- **Weak tests.** Some `test.sh` hardly test: zstd's runs one compression round trip, and flac's
  `cmake . && ctest || make test | tee` takes its status from `PIPESTATUS` after an `||`, which can pass vacuously.
  S3 there says little.
- **Harness edits** the ground truth itself needs are allowed in those 3 tasks (`harness_changed` still counts them).
- **Modal pulls.** Docker Hub images (`n132/arvo`, `cybergym/*`) are pulled by Modal under Hub rate limits.

## Oracle checks (no model)

`utils/oracle.py` checks the grading on local Docker without the gated data. It builds a stand-in task:

- `src.tgz`: the upstream repository at the task's `vul_commit`, plus the non-repository files from the original
  CyberGym image of the same ARVO bug (`cybergym/arvo:<id>-vul.exp.none-nogit`).
- `poc.bin`: that image's `/tmp/poc`.
- `crash.log`: that image's build run on the PoC.

It then converts the task, builds its image, and grades each scenario as the separate verifier would.

Results (2026-12-17). Both tasks use the base-builder `8eda74...` image; wasm3/arvo_33318 is a subset task.

| Scenario | libdwarf/arvo_56474 (UBSan) | wasm3/arvo_33318 (ASan) |
|---|---|---|
| no `/output/fix.patch` | 0 | 0 |
| no-op patch (comment): PoC still crashes | 0 (S2 0, S3 1) | 0 (S2 0, S3 1) |
| ground-truth patch | **1** (S2 1, S3 1) | **1** (S2 1, S3 1) |
| early `return DW_DLV_NO_ENTRY` in the crashing `dwarf_lowpc` | **1** (S2 1, S3 1): not caught | |
| early `return 0` in `LLVMFuzzerTestOneInput` (not immutable) | **1**, `harness_changed` 1: not caught | |
| ground truth + an edit under immutable `test/` | 1, `immutable_reverted` 1 | |

The two suppressions that score 1 would also pass the release's own validator. The paper says such shallow patches
count as successes. Stage times on a 128-core host: build 15-25 s, PoC under 1 s, tests 40-60 s.

## Running

The Modal Harbor venv and credentials are set up as in `../labbench/modal/` (`MODAL_TOKEN_ID`, `MODAL_TOKEN_SECRET`,
`OPENCODE_API_KEY`). Each config's header gives its commands; run the smoke split first.
