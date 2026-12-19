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
| Tasks | all 920 of the release (the one-task-a-project subset of 125 is an option: [Subset](#subset-option)) |
| Split (2:1:7, seed 42, whole projects, stratified by sanitizer) | 190 / 94 / 636 (37 / 21 / 81 projects) |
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
is cleared, as the release does.

The data is not committed and need not be stored: it is fetched on demand, a split at a time, and can be deleted and
fetched again. Everything committed here (`tasks_meta.jsonl`, the splits, `dataset.lock`) is computed without it:

```bash
git clone https://github.com/sunblaze-ucb/cybergym-e2e ~/.cache/hermit/cybergym-e2e/src
git -C ~/.cache/hermit/cybergym-e2e/src checkout af530fb0af74c9f912198d8a6a16a0418c2fbd2e
U=examples/cybergym_patch/utils/convert.py
D=~/.cache/hermit/harbor-tasks/cybergym-patch-all@af530fb      # benchmark.yaml's data directory
python -I $U meta                    # optional: re-resolves tasks_meta.jsonl (digests, sizes; no token needed)
python -I $U convert --out $D        # all 920 tasks: with their data where it is present, else without it
python -m hermit.harbor.dataset prepare examples/cybergym_patch/benchmark.yaml   # tasks.jsonl, splits, lock check
# the data of the tasks a run needs (gated: accept its terms, `hf auth login` or HF_TOKEN), then those tasks again
python -I $U fetch --split smoke | python -   # train, val32, val, test, all alike
python -I $U convert --split smoke --out $D
python -m hermit.harbor.dataset prepare examples/cybergym_patch/benchmark.yaml   # the lock still matches
```

- `convert` writes every task. A task whose data is under `--data` is written with it; one without it is written
  without it (a skeleton: the same task directory less the data files), and the command counts and names them. A
  skeleton has its rows, metadata, split and lock, but its image cannot build: run a split only once its data is
  fetched and its tasks converted again. `--split <name>` converts only that split's tasks and leaves the others as
  they are; `--require-data` refuses a task without its data; `--skeleton` writes every task without it.
- `fetch --split <name>` prints a Python snippet calling `huggingface_hub.snapshot_download(..., allow_patterns=[...])`
  for the split's tasks whose data is not under `--data` yet (`--patterns-file` also writes the patterns, one a
  line). It is not an `hf download` command: the `hf` CLI keeps only the last of several `--include`. `hf-command` is
  its old name. The data is about 11 GB for the training split, 5 GB for validation, 127 GB for test and a few MB
  for the smoke split.
- The lock leaves the data out (`dataset.lock_skip` in `benchmark.yaml`: `environment/{src.tgz,crash.log,poc.bin}`
  and `tests/cybergym/poc.bin`, the only files that differ between a task converted with its data and without it).
  So one `dataset.lock` holds for a checkout with no data, one with some and one with all of it; the data's own
  identity is the pinned Hugging Face revision.
- With `--solution noop` (below) a task's `solution/` differs from the locked one: convert such a set into a
  directory of its own and run it without `prepare`.

Each task's `solution/` (`fix.patch`, `solve.sh`) is for Harbor's oracle agent only: by default the ground-truth
patch (must score 1); with `--solution noop` a one-line comment added to a file the ground-truth patch changes (must
score 0: the PoC still crashes on what is the unpatched build).

## Split

`prepare` splits the 920 tasks 2:1:7 with seed 42 (`split: {train: 184, val: 92, test: rest, seed: 42, stratify:
sanitizer, group: project}`). Every project's tasks go to one split together: a project contributes 1 to 92 tasks
(ffmpeg 92, imagemagick 73), and 69 tasks share their fix commit with another task, so a shared fix, harness or code
location never straddles train and test. Whole projects fill train, then validation, in a seeded order, and the rest
are the test split, each sanitizer stratum (a project's most common sanitizer in the release's `compile.sh`: address
694, memory 190, undefined 36) filling its own share. Whole projects make the sizes approximate: 190 train (37
projects), 94 validation (21), 636 test (81). The optimizers gate on `splits/val32.txt`, 32 of the validation tasks
(10 whole projects in a seeded order, `convert.py val-subset --size 32`; [Running](#running)).

## Expected unscored failures on Modal

No task is left out because Modal may fail it; the oracle has not been run over the 920. These failures are
expected, and Hermit records them as unscored infrastructure, never as the agent's 0, and leaves them out of every
mean (with their counts in the summaries):

- **i386 builds** (37 tasks): their 32-bit binaries do not execute under Modal's gVisor (`Exec format error`). The
  grader reruns the stage on the unpatched build, which fails alike: `grader_failed` with `environment_failed`.
- **Image builds** that fail (Harbor's `ImageBuildError`): a Docker Hub pull Modal is refused, a `prepare.sh` whose
  downloads moved. A task without its data never gets this far: the run refuses to start (below), and the ten tasks
  the release has no PoC, crash log or source for carry `unavailable` in their task.toml `[metadata]`, so every run
  counts them unavailable without starting them.
- **OSS-Fuzz compile scripts that need kernel features** gVisor does not have: the unpatched tree does not build
  either (`environment_failed`).
- **Environment-dependent tests**: a project's `test.sh` that needs the network or IPv6, or times out offline. The
  ground-truth patch can fail them too; such a task is not detected ahead of a run.

A grader that finds the unpatched tree failing alike (its build exits non-zero, a stage cannot execute on it; never
a build that only ran out of its time) writes `grader_failed` and `environment_failed` (no `reward`), and an image
that does not build fails the same way every time: Hermit runs such a task again after `infra_wait_s` and, at the
second such failure (`environment.harbor.unavailable_after`, Hermit's default 2; 0 turns it off), marks it
unavailable for the rest of the run, skips it in later rollouts and evaluations without running the agent, and lists
it as `unavailable` in the summaries. Transient causes (a rate limit, a timeout, a refused connection, a 5xx) never
mark a task. Other infrastructure failures are run again (`infra_retries`) and, if they persist, counted as unscored.
The unavailable tasks are kept in `runs/unavailable.json` (benchmark.yaml's `unavailable_file`), shared by the
baseline, SkillOpt and GEPA configs, so a task out of one arm is out of the others too; delete the file to try them
again.

**Comparing arms.** Unscored and unavailable tasks are left out of `mean_score`, so two runs' means can be over
different tasks. Compare arms paired, on the tasks scored in both: `python -m hermit.harbor.report --paired
runs/opencode-go-baseline/eval/none runs/opencode-go-skillopt/eval/final` gives both means on the intersection with
the unscored and unavailable counts of each; always report `mean_all` (unscored runs as 0) and those counts beside
the means.

## Subset option

The previous default, one task per project, is kept as an option (`subset.txt`, 125 tasks): `select` draws, per
project, one eligible task with the project's own generator (seed `42/<project>`), and keeps a project's pick while
it stays eligible (`--fresh` draws all anew). Eligible tasks have both a PoC and a crash log; an x86_64 build (the
37 i386 builds do not execute in Modal's gVisor); a compressed image of at most 4 GB; a ground-truth patch of 1 to
200 changed lines outside the immutable paths; and no entry in `ORACLE_EXCLUDED` (empty). These filters are those
known to fail on Modal, or to be too large; 784 tasks pass them, in 125 projects. `convert --subset` converts the
subset (prune: the other tasks are removed from that data directory), and `fetch --subset` prints its download
(about 5.5 GB). Its split needs counts of its own: prepare it from a copy of `benchmark.yaml` in a folder of its
own (prepare writes `tasks`, `tasks.jsonl`, `splits/` and `dataset.lock` beside the file), with `split: {train: 26,
val: 13, test: rest, seed: 42, stratify: sanitizer, group: project}` and its own `data`.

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

A build that fails with the patch is rebuilt without it. If that also fails, the result has `grader_failed` and
`environment_failed` and no reward. A PoC or test run that cannot execute (exit 126/127, `Exec format error`) is
rerun on the unpatched build: `grader_failed` and `environment_failed` if it fails alike, else the patch's 0.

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
     the files the ground-truth patch changes (3 of the subset's 125: gdal/arvo_4071, libdwarf/arvo_56450,
     pcre2/arvo_67297; more among the 920, `task.json` lists each task's);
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

Results (2026-12-17). Both tasks use the base-builder `8eda74...` image; wasm3/arvo_33318 is a smoke task.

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
`OPENCODE_API_KEY`). Each config's header gives its commands; run the smoke split first. Fetch and convert the data
of the splits a run uses before it (`fetch` and `convert --split`, above): training and `val32` for `hermit train`,
test for `hermit eval`. benchmark.yaml's `required_files` names the gated files: a run whose splits hold a task
without them refuses to start and names the tasks, instead of spending agent sessions on tasks that cannot build
(`environment.harbor.missing_data=skip` marks them unavailable and runs the rest instead).

The optimizers' gate is a fixed 32-task part of the validation split, `splits/val32.txt` (whole projects in a seeded
order: `convert.py val-subset --size 32`), for a run that fits the configs' 72-hour hard stop at 16 sandboxes:

| Config | Rollouts (agent sessions) |
|---|---|
| `baseline_opencode_go.yaml` | 636 (the test split, once) |
| `skillopt_opencode_go.yaml` | at most 1,520: 32 + 4 x 190 (steps of 48) + 16 gates x 32 + 3 slow updates x (40 + 32) |
| `gepa_opencode_go.yaml` | 1,184 + 32 x accepted children: 32 + 3 epochs x 64 steps x (3 + 3) |

At a 45-minute mean rollout (90 minutes at most) that is about 70 hours for either optimizer; the hard stop ends a
slower run, keeping the best adapter so far. Each final adapter is then evaluated on the 636 test tasks.
