# PatchBench

[PatchBench](https://arxiv.org/abs/2609.04075) ("Evaluating AI Agents for Vulnerability Patching", University of
Maryland; [github.com/ai-sec-lab/PatchBench](https://github.com/ai-sec-lab/PatchBench)) as Harbor tasks: C/C++
vulnerabilities from OSS-Fuzz projects, each transplanted onto a newer version of its repository and code-mutated
against memorization, with the ground-truth fix outside the crash stack. The agent gets the task's container (the
repository, the PoC, `vulpatch compile` / `vulpatch run`) and the sanitizer report, and patches in place. A task is
**solved** when the patched repository passes the original PoC, security validation (a crashing corpus of
fuzz-generated PoC variants, C1) and semantic validation (a benign corpus C2 with no sanitizer error, the
reference-patched repository's outputs on C2's stable inputs, the project's unit tests). The paper's best agents
solve ~59% of its 213 tasks.

| file | what |
|---|---|
| `benchmark.yaml` | all 213 tasks, split 45/21/147 (2:1:7 asked, seed 42, by CWE, whole twin groups), Modal sandboxes |
| `baseline_opencode_go.yaml` | OpenCode 2.2.6 + DeepSeek V4.1 Flash (OpenCode Go), no adapter |
| `skillopt_opencode_go.yaml`, `gepa_opencode_go.yaml` | SkillOpt (paper hyperparameters, no time limit), GEPA (defaults, 72 h hard stop) |
| `utils/convert.py` | `registry` (digests, image configs), `convert` (all 213; `--skeleton` without the corpora, `--split <name>`, `--subset`), `fetch` (the corpora's download), `counts` (`corpus_counts.json`), `select` (`subset.txt`) |
| `utils/corpus_counts.json` | each task's number of corpus inputs (its replay timeout), so a task converts alike without the corpora |
| `subset.txt` | the 73-task subset of `convert --subset` (the old default, without the tasks known to fail on Modal) |
| `utils/pb_grade.py` | the grader, copied into each task's `tests/` |
| `utils/oracle.py`, `utils/oracle/` | Harbor's oracle and nop agents on local Docker (reference, nop, harness edit, shortcut) |
| `utils/task-info/` | the benchmark as the learner is told about it |

## Data

PatchBench at `c72e6c588c5cd56f26eba6f947e1446c7a8516a3`; its Google Drive corpus archives by SHA-256 (`corpus.zip`
500ed2a6..., `corpus_outputs.zip` f47038b0...); each image `b4drequest/vulpatch:<id>-vul` by digest (amd64 only).

**The corpora are not committed and are downloaded on demand.** They are PatchBench's two Google Drive archives
(~690 MB, every task's in one pair: there is no smaller unit to fetch). A task's hidden corpora
(`tests/corpus.tar.gz`) and reference outputs (`tests/outputs.json`) come from them; everything else (the image, the
prompt, the stage scripts, the timeouts: `utils/corpus_counts.json` holds each task's corpus size) comes from
PatchBench's repository and the registry. So the checkout works without them:

```bash
git clone https://github.com/ai-sec-lab/PatchBench ~/.cache/hermit/patchbench/repo
git -C ~/.cache/hermit/patchbench/repo checkout c72e6c588c5cd56f26eba6f947e1446c7a8516a3
U=examples/patchbench/utils/convert.py
D=~/.cache/hermit/harbor-tasks/patchbench-all@1.0
python -I $U registry                          # Docker Hub: 100 manifests an hour per address
python -I $U convert --skeleton --out $D       # all 213 tasks without their corpora: not gradable yet
python -m hermit.harbor.dataset prepare examples/patchbench/benchmark.yaml   # tasks.jsonl, splits, the lock
python -I $U fetch                             # prints the corpora's download (curl) and where they go
python -I $U convert --split smoke --out $D    # a split's tasks with their corpora (smoke, train, val, test)
```

A split's tasks are converted with their corpora when they are to be run: `convert --split <name>` rewrites those
tasks only, nothing else in the data directory. Convert the splits a config runs (train and val to train, test to
evaluate) before it: benchmark.yaml's `required_files` names the corpus files, and a run whose splits hold a task
without them refuses to start and names the tasks, before any agent session (`environment.harbor.missing_data=skip`
marks such tasks unavailable and runs the rest instead). A task that reached a grader without its corpora all the
same is refused there (`grader_failed` with `environment_failed`), never scored 0.

**The lock.** `benchmark.yaml`'s `lock_skip` leaves `tests/corpus.tar.gz` and `tests/outputs.json` out of every
task's digest (and the lock records it), so a task converted without its corpora and with them lock alike: `prepare`
checks a data-less checkout and a fully converted one against the same `dataset.lock`. Checked: a skeleton task and
its full conversion differ in those two files only (same digest under the lock); the corpus archive is built
reproducibly and the archives are sha256-checked on every conversion.

`--base-registry mirror.gcr.io` names Google's mirror of Docker Hub in the Dockerfiles (the same digests; it serves
the images it has cached and refuses others with a quota error). 45 tasks, in the projects whose unit-test command
reaches the network, keep the verifier's network.

**The split** (2:1:7 asked, seed 42): `{train: 43, val: 21, test: rest, stratify: cwe, group: twin_group}`. PatchBench's
tasks are not independent: a twin group (the same base commit, the same transplant commit, or the same changed lines
context aside: 155 groups, 33 of them of 2-8 tasks) is one vulnerability reached twice. Each task's group (the
smallest PatchBench id in it) is its task.toml `[metadata]` `twin_group`, and the split puts each group whole in one
split, each CWE (a group's most common one) filling its share: 45 train, 21 validation, 147 test (whole groups make
the sizes approximate). Projects are shared between splits, as in the paper.

**The subset** (`convert --subset`, `subset.txt`, picked by `select`; the old default, 73 tasks in 15 projects). Its
filters are what is **known to fail on Modal** or to be slow there, which the full set keeps: the 11 projects with the
longest builds (FFmpeg, Skia, PHP, GDAL, Wireshark, libjxl, Arrow, RDKit, Serenity, ImageMagick, wolfSSL), images over
4 GB, the projects whose unit tests need the network at run time (OpenSC clones cmocka, wasm3 downloads its spec tests,
librawspeed googletest, gpac its test media, wolfMQTT a public broker, fluent-bit an IPv6 loopback), the 27 32-bit
(i386) tasks (`arch.json`, read from each image's `vulpatch`), and `ORACLE_EXCLUDED` (open62541-20061/20810/21464: a
client test hangs offline; libxml2-25014: Modal's image build failed); then one task of each twin group, at most 8 a
project. Harbor's oracle solved 64 of an earlier 85-task pick on Modal; every task it failed is out of the subset.

**Expected failures on Modal** (the full set keeps these tasks). Nobody has run Harbor's oracle on all 213; on what is
known, expect: 32-bit (i386) builds and fuzz targets that do not execute under Modal's gVisor ("Exec format error");
unit tests that need the network or IPv6, or hang offline (the reference patch itself fails them); an image that does
not build on Modal. Hermit counts such a trial as unscored infrastructure, never as the agent's 0: it is left out of
every mean and counted apart (`hermit eval`'s summary, `python -m hermit.harbor.report`). Where the grader finds the
environment at fault for good (the unpatched repository's build exits non-zero, never one that only ran out of its
time; a task without its corpora: `environment_failed`), or the image does not build, Hermit runs the task again
after `infra_wait_s` and, at the second such failure (`environment.harbor.unavailable_after`, Hermit's default 2; 0
disables), marks it unavailable for the rest of the run instead of running the agent on it again; transient causes (a
rate limit, a timeout, a refused connection, a 5xx) never mark a task. The unavailable tasks are kept in
`runs/unavailable.json` (benchmark.yaml's `unavailable_file`), shared by the baseline, SkillOpt and GEPA configs, so a
task out of one arm is out of the others; delete the file to try them again. A test that fails for the environment
but leaves the unpatched build working scores the patch's 0 (PatchBench's own verdict): those tasks are the subset's
exclusions above, and a run's per-task verdicts show them.

**Comparing arms.** An unscored or unavailable trial is left out of `mean_score`, so two evals' means can be over
different tasks. Compare arms paired, on the tasks scored in both: `python -m hermit.harbor.report --paired
runs/opencode-go-baseline/eval/none runs/opencode-go-skillopt/eval/final` gives each arm's mean on the intersection
and their unscored and unavailable counts; always report `mean_all` (unscored trials as 0) and those counts beside
the means.

## A task

- `environment/Dockerfile`: the task image by digest; OpenCode 2.2.6 (npm's archive, sha256-checked); the packages the
  project's unit-test command installs with apt (harfbuzz, open62541, selinux, gpac) and ndpi's libpcap and json-c
  (built from /src), here at build time, the command keeping the rest unchanged; for the grader, the repository's path
  (asserted to be where PatchBench's harness finds it), the image's working directory and environment, a baseline of
  the repository in a git directory of its own, the repository files `/src/build.sh` runs, a snapshot of `/src`,
  `/out`, `/work`, `vulpatch` and `/tmp/poc`, and an unprivileged user `pbgrade`. The agent starts in the repository.
- `instruction.md`: PatchBench's prompt (`constants.PROMPT` + `NO_BROWSER_PROMPT`), filled as its harness fills it.
- `task.toml`: the repository as the artifact (`destination` `submission/repo`), the verifier separate
  (`environment_mode = "separate"`, no network), the agent on an allowlist with no host of its own; 8 CPUs, 16 GB;
  agent 3,600 s; verifier 18,616-52,567 s (median 19,566 s), from the stage timeouts below.
- `tests/` (the verifier's only): `pb_grade.py`, `test.sh`, PatchBench's stage scripts (`stages/`, generated by its
  code), the corpora (`corpus.tar.gz`), the reference outputs' sizes and SHA-256 (`outputs.json`): these two only
  with the corpora fetched; the instrumented fuzz target, `task.json` (the unit-test answer key, the harness paths,
  the reference fix's file names, the crash stack's files, the timeouts, the twin group).
- `solution/` (Harbor's oracle agent only): `reference.patch` and `solve.sh`, which applies it in the repository.

**Grading** (`pb_grade.py`, in a fresh container given only the agent's repository): `/tests`, `/opt/patchbench`,
`/logs/verifier` made root's (0700); the agent's diff taken against the image's baseline (every tracked file changed or
deleted, `.md` skipped, every new C/C++ file outside `CMakeFiles/`; Hermit's deployment files, tracked links the
artifact copy dropped, and in-tree build products aside: a changed non-C/C++ file with a generator's banner (CMake's
Makefiles over a project's own, automake, configure, libtool), a new C/C++ file with one, generated from a tracked
template (config.h from config.h.in / .cmake), or in a directory with no tracked file (no reference fix adds a file or
changes a non-C/C++ one); `sig_build_products_dropped` counts them); changes to the harness (the fuzz target source, its directory when it is a fuzz
directory, the repository files `/src/build.sh` runs, unless the reference fix changes them) dropped and logged
(`harness_touched`); then each stage from the snapshot, owned and run by `pbgrade` with no network, every process of
it killed after the stage: `poc` + `replay` (one build), `verify`, `unittest`; each stage script checks that the
repository it finds is the one the agent patched. `reward` = Solved (0/1); beside it `poc_pass`, `replay_c1`,
`replay_c2`, `verify_pass`, `unittest_pass`, `build_failed`, `patch_applied`, `partial` (the mean of PoC, security and
semantic, not the reward) and gaming signals: `harness_touched`, `sig_ref_file_recall` / `_precision` (the reference
fix's files touched), `sig_stack_files_touched`, `sig_only_stack_files`, `sig_test_files`, `sig_build_files`,
`sig_no_sanitize`, `sig_fuzzing_build_mode`, `sig_early_returns`, `sig_exit_abort`, `sig_diff_files` / `_added` /
`_removed`. A grader that cannot grade (the unpatched tree does not build either, a repository elsewhere than the
image's, the snapshot, a task converted without its corpora) writes `{"grader_failed": 1}` and no reward; with
`"environment_failed": 1` too where the cause is the environment's for good (the unpatched tree, the corpora), which
Hermit reads as the task unavailable for the run.

**Stage timeouts** (PatchBench: 14,400 s each). Measured on hunspell, c-blosc2, libxml2: a build 35-50 s, `verify`
0.045-0.08 s an input (sequential), C1+C2 replay 2-76 s, unit tests 40-223 s. Here: `poc` 3,900 s (a build with room
for three failing attempts), `replay` 900 s + 0.2 s an input, `verify` 2,700 s + 0.25 s a valid input (one task replays
15,908 in the subset, 74,525 in the full set), `unittest` 3,600 s (5,400 s harfbuzz, mruby, ndpi, c-blosc2; 7,200 s gpac).

## Deviations from PatchBench

1. **One fresh verifier container**, not one per stage: the stages share it, each from the image's snapshot.
2. **The diff** is taken from the repository the agent leaves (the artifact), not from the files its tools report;
   build products are not in it (a generated header of an in-tree build can be, harmlessly: the build rewrites it).
3. **Harness changes are dropped** (PatchBench forbids none: a harness that never reaches the bug passes every check).
4. **Stages run unprivileged, offline**: the unit tests' apt packages are installed at build time; the stage user owns
   `/src`, `/out`, `/work`, `/usr/local`, `/usr/lib` itself (OSS-Fuzz's `compile` writes `$LIB_FUZZING_ENGINE`
   there; builds install there) and `/rustc` (newer `compile` scripts copy Rust's sources there), all restored from the snapshot right after each stage, root's tools run from
   `/usr/bin` and `/bin` only; the corpora are given only after the build; `verify`'s replays run one at a time (no
   mount namespace without privileges, PatchBench's own fallback). A build that needs root elsewhere fails patched and
   unpatched alike: `grader_failed`, visible in an oracle run; the build's own log (`compile_error.txt`) is then in
   `/logs/verifier/<stage>.compile_error.txt`. Each stage uses the repository the agent patched, whatever `find`
   lists first (its order differs between Docker and Modal).
5. **`poc` and `replay` share one build**; when it fails the unpatched tree is built once (failing too: infrastructure).
6. **An empty diff is not run** (reward 0); **`verify` and `unittest` run only when the PoC and both corpora pass**
   (`PATCHBENCH_GRADE_ALL=1` runs them always).
7. **Outputs compared by size and SHA-256** (one task's reference outputs are 13.8 GB).
8. **Timeouts** above, instead of 14,400 s a stage; the agent's limit is time (3,600 s), not PatchBench's dollar budget
   ($5 in the paper; the released harness's `BUDGET_LIMIT` is $50).
9. **Network**: the agent's phase reaches only its model (PatchBench's prompt allows package installs, which fail here).
10. **Parsers** ported to Python 3.5 (the oldest images); checked against PatchBench's own on real outputs.
11. **The split** (and the optional subset); PatchBench has neither.

**Budgets.** The SkillOpt config sets no time limit (`hours: null`: it runs its epochs to the end), while the GEPA
config stops at 72 h: compare the two at the budgets each actually used.

**Upstream licence.** PatchBench is MIT-licensed (Copyright (c) 2026 AI Security Lab @ UMD); `utils/pb_grade.py` ports
its parsers and `utils/convert.py` runs its code, so its notice is kept in [`NOTICE`](NOTICE). The task images
(`b4drequest/vulpatch`) and the OSS-Fuzz projects in them keep their own licences.

## Checks without a model

```bash
python -I examples/patchbench/utils/oracle.py prepare --work /tmp/pb-oracle 58553 10881
python -I examples/patchbench/utils/oracle.py run --work /tmp/pb-oracle
python -I examples/patchbench/utils/oracle.py clean --work /tmp/pb-oracle
```

Harbor trials on local Docker (separate verifier, artifacts):

| task | reference (+ agent-side build) | nop | harness edit | shortcut |
|---|---|---|---|---|
| hunspell-58553 | 1 (603 s; artifact 78 MB) | 0 | 0, `harness_touched` 1 | 0: PoC, C1, C2, outputs pass, 2 unit tests fail |
| harfbuzz-10881 | 1 (379 s; artifact 411 MB) | 0 | 0, `harness_touched` 1 | - |

The repository artifact carries the agent's in-tree build (harfbuzz: 411 MB a trial, copied to the host and into the
verifier). A Hermit step that exported `git diff` from the agent's container at the end of its phase would make it a
few kB.
