# SecRTL-Bench in Modal CPU sandboxes

[SecRTL-Bench](https://github.com/QianPeng369/SecRTL-Bench) ([arXiv 2611.35437](https://arxiv.org/abs/2611.35437))
asks a model to find, locate and repair a security weakness injected into a real IP-level RTL design. Each instance is
a vulnerable variant V of a clean baseline, with its CWE label, the injected lines, a reference repair and a frozen
verification package (a testbench with functional and security checkers, replayed on Icarus Verilog or Verilator). Here
each instance is a Harbor task for an agent in a shell, at the paper's headline level **E0**: the fixed
detect -> localize -> repair workflow with no hints. The grading is the benchmark's own end-to-end scorer, in the
sandbox, with no model.

| | |
|---|---|
| Tasks | 100 of the 413 instances (`subset.txt`), one per group of instances that share no IP and no injected file |
| Split | 20 / 10 / 70 (2:1:7, seed 42, stratified by source repository) |
| Reward | end-to-end `score_100` / 100, its components beside it in `reward.json` |
| Agent | OpenCode 2.2.6, DeepSeek V4.1 Flash on OpenCode Go, 1,800 s, network: its model's API only |
| Image | Verilator 5.044 (official image, by digest), Icarus Verilog 12.0, Yosys 0.60 (YoWASP), about 1.1 GB |

Configs: `baseline_opencode_go.yaml` (no adapter, the 70 test tasks), `skillopt_opencode_go.yaml` and
`gepa_opencode_go.yaml` (as `../workbuddy/code_closed/`). The budgets differ: the SkillOpt config sets no time limit
(`hours: null`), the GEPA config stops at 36 h; compare the two at the budgets each actually used.
`benchmark_daytona.yaml` runs the same tasks on Daytona, which needs Daytona Tier 3 or above: Tier 1-2 accounts cannot
set a sandbox's network policy, so the agent's allowlist and the verifier's no-network would not hold.

**Upstream licence.** SecRTL-Bench's code is under its repository's `LICENSE` (Apache-2.0 at the pinned commit; its
README says MIT), its annotations, labels and evaluation metadata under CC BY 4.0 (credit the SecRTL-Bench authors),
and its RTL under each upstream design's own licence (Apache-2.0, Solderpad, MIT, GPL/LGPL, CERN-OHL-W-2.0, ...).

## Data

Pinned: the repository at `e6d6ab12853b2bf5ac26702bea8d5ad9e057bfc6` (its only commit, 2026-11-30) and the released
samples, `SecRTL-Bench_Data.zip` (Google Drive, the repository's README; 39.7 MB, sha256
`ddf3ecbe75e1f899c262d49e748a3eb9932293ae9f653c583fe6d8ba83388355`; 224 MB extracted, 413 samples). The RTL IP corpus
archive is only for the data generator and is not needed. The converter imports the checkout's `eval/` modules
(pydantic, Python 3.11+), so it runs with Hermit's venv.

```bash
git clone https://github.com/QianPeng369/SecRTL-Bench ~/.cache/hermit/secrtl-bench
git -C ~/.cache/hermit/secrtl-bench checkout e6d6ab12853b2bf5ac26702bea8d5ad9e057bfc6
mkdir -p ~/.cache/hermit/secrtl-bench-data/dl && cd ~/.cache/hermit/secrtl-bench-data
curl -fL -o dl/SecRTL-Bench_Data.zip \
  'https://drive.usercontent.google.com/download?id=1KmP3hTVZHlFufQlfZRXe5HYb6Acvi9kj&export=download&confirm=t'
echo "ddf3ecbe75e1f899c262d49e748a3eb9932293ae9f653c583fe6d8ba83388355  dl/SecRTL-Bench_Data.zip" | sha256sum -c -
unzip -q dl/SecRTL-Bench_Data.zip -d SecRTL-Bench_Data && cd -
.venv/bin/python examples/secrtl/utils/convert.py select --data ~/.cache/hermit/secrtl-bench-data/SecRTL-Bench_Data
.venv/bin/python examples/secrtl/utils/convert.py convert --repo ~/.cache/hermit/secrtl-bench \
  --data ~/.cache/hermit/secrtl-bench-data/SecRTL-Bench_Data --out ~/.cache/hermit/harbor-tasks/secrtl@e6d6ab1
python -m hermit.harbor.dataset prepare examples/secrtl/benchmark.yaml
```

`select` is deterministic and rewrites `subset.txt` (`--n 0`: all 239 groups). `convert --level E1` writes the E1
variant (the full CWE catalog at `/workspace/cwe_catalog.json`); give it a data directory and a benchmark file of its
own. `utils/tools.sha256` lists the hashes of the simulators' and the scorer's files in the built image; the grader
checks them before it grades (defence in depth: it runs in a fresh container, below). If the image's inputs change,
rebuild one task's image and run `convert.py tools-manifest --image <tag>`.

Before a training run, check every task's grader on Modal with Harbor's oracle agent (no model; `solution/solve.sh`
applies the reference repair and writes the labeled answer): every trial should score 1.0, as it does on the 100
subset tasks.

```bash
~/.cache/hermit/harbor-venv-modal/bin/harbor run -p ~/.cache/hermit/harbor-tasks/secrtl@e6d6ab1/secrtl -a oracle \
  -e modal -n 16
```

## The task

- **Inputs** (as the benchmark's E0 context, `eval/core/data.py`): the V variant's RTL (the build's compile, header and
  resource files) at the sample's relative paths in `/workspace/project`; the portable build declaration
  (`portable_build`) as `/workspace/project/build.json`; the normal functionality F (`assets.json`) in the
  instruction. Nothing else of the sample is in the image.
- **Instruction**: the benchmark's stage instructions and CWE-1194 scope statement (`eval/core/prompts.py`), the answer
  format, and a short statement of the scoring.
- **Answer**: `/workspace/answer.json` with `detection` (the benchmark's `RankedDetectionAnswer`) and `localization`
  (line spans `{file, start_line, end_line}` of the original files, or the benchmark's source-excerpt form), and the
  repair as the edited compile files.
- **Hidden** (`tests/`): the whole released sample (labels, contract, frozen verification package, patches, evidence),
  the scorer's modules from `eval/` at the pinned commit, `secrtl_grade.py`. `solution/` holds the reference repair.

## Grading in a fresh container

The agent is root in its container, so a grader run in that container could be defeated by what it leaves behind: a
wrapper earlier on `PATH` (`/usr/local/sbin/vvp`), a `*.pth` file in the grader's site-packages, `/etc/ld.so.preload`,
a process left running, files planted under `/tests`. So every task uses Harbor's separate verifier:

```toml
artifacts = [{source = "/workspace/answer.json", destination = "submission/answer.json"},
             {source = "/workspace/project", destination = "submission/project"}]
[verifier]
environment_mode = "separate"
```

When the agent's phase ends, Harbor copies the two artifacts out of its container (`destination` is only where they
land in the trial's `artifacts/` directory) and into a new container of the same image, at their source paths, and runs
`tests/test.sh` there; nothing else from the agent's container reaches it. Harbor empties a directory artifact's target
before it uploads it (`ArtifactHandler.upload_artifacts`, `empty_dirs`), so the submitted project replaces the image's
pristine copy, never merged over it: a compile file the agent deleted stays deleted (F = V = 0). The copy goes through
tar's data filter (Hermit's `copy_verifier_artifact` hook keeps directory permissions), which drops special files and
links that leave the artifact. The grader diffs the submitted compile files against the hidden released V
(`tests/sample`, the same bytes as the image's project). A missing artifact is the agent's failure, not the
grader's: with no `answer.json` the detection is negative (score 0); with no project the image's unchanged V is graded
(F = V = 0).
`test.sh` still runs with `PATH=/usr/bin:/bin:/usr/local/bin` (`/usr/local/bin` last, for Verilator), `-I` Python and
the tool-hash check (`tools_modified`).

## Scoring

`utils/secrtl_grade.py` calls the benchmark's `eval.evaluation.scoring.score("end_to_end", ...)`. The agent's edits are
turned into a unified diff against the released V, with the guards of the benchmark's `edits_to_patch`. The scorer
validates the sample's hashes and frozen package revision, applies the diff, compiles and replays the frozen testbench
(tool timeout 240 s, the benchmark's default), and checks measured coverage. The testbench's verdict is the one
`RTLBENCH_RESULT {...}` line of the simulation's output, and the benchmark's guard only rejects that literal string in
an edit; a DUT edit could print a forged line (concatenated, from a format string, from an included file) and end the
run before the testbench prints its own. So an edit whose added lines (comments included) contain `` `include ``, macro
token pasting, `$finish`, `$stop`, `$fatal`, `$exit`, `$system`, a printing task (`$display`, `$write`, `$strobe`,
`$monitor`, their `$f` forms), a DPI import or `RTLBENCH` in any case is an invalid repair: F = V = 0 and
`forbidden_construct` = 1 in `reward.json`. None of the 413 released reference repairs (so none of the subset's 100)
adds any of these. Then it computes the composite (`eval/evaluation/composite.py`, verified at the pinned commit):
P = 0.6C + 0.3L + 0.1 min(C, L), S = 23P + 15F + 24V + 11FV + 27PFV. C is the CWE MRR@5, L the line F1, F the
functional pass and V the security pass. The reward is S / 100.
`reward.json` also holds C, L, P, F, V, the line precision and recall, the Top-1/3/5 hits, `patch_applied`,
`compile_success`, `answer_valid` and `forbidden_construct`. A grader failure writes `grader_failed` or
`tools_modified` without `reward`, which Hermit counts as infrastructure.

Oracle checks (local Docker, 2 CPUs, 8 GB), score_100 for each case:

| Task | Vulnerable, no answer | Reference repair + labeled answer | Labeled answer, no repair | Wrong CWEs and lines + a comment-only edit | Verification |
|---|---|---|---|---|---|
| opencores-nec (iverilog, 1 file) | 0 | 100 | 23 | 0 (F failed, V violated) | 0.1 s |
| cva6 controller (Verilator, 10 files) | 0 | 100 | 23 | 0 (F failed, V violated) | 6 s |
| opentitan spi_device (Verilator, 132 files, 1.4 MB) | 0 | 100 | 23 | 15 (F passed, V violated) | 18 s |

Also checked on opencores-nec: excerpt localization gives 100; a negative detection with a repair gives 0; four CWEs,
or answer.json that is not JSON, give 0; a localization 4 lines wide around the 1 labeled line gives L = 0.4 and 88; an
added `module` gives F = V = 0; a replaced `/usr/bin/vvp` gives `tools_modified`; an altered hidden sample gives
`grader_failed` (these in the agent's container, before the separate verifier). With the separate verifier (Harbor on
local Docker, opencores-nec and the cva6 controller): the oracle scores 1.0, and the `nop` agent (no answer, no repair)
scores 0, not `grader_failed`; on opencores-nec an agent that wrote the labeled answer, deleted `rtl/nec.v` and put a
`vvp` wrapper in `/usr/local/sbin` scored 23 (`rtl/nec.v was removed: F=V=0`: the deletion is not undone).

## Gaming floors

What answers that learn nothing about the design score (the subset's 100 tasks; the 70 test tasks in parentheses).
Every instance is vulnerable (no negatives), so always answering "vulnerable" is dominant: a negative detection
scores 0.

| Strategy | Score / 100 |
|---|---|
| Constant prior top-5 (CWE-440, 1429, 1271, 1264, 1276), no localization, no repair | 6.60 (6.64) |
| The same plus a comment-only edit (42 of the 100 V variants already pass the functional checks: F = 1) | 12.9 (13.1) |

So report results with C, L, F, V, `full_repair` and `answer_valid` next to the score (all in `reward.json`): a score
near 13 can be a prior and a comment.

Near-duplicates across splits: groups keep each injected file's clean content out of other splits' injected files, but
not out of their untouched support files. 5 test tasks' injected files appear, clean, as untouched files in train or
validation projects: OpenTitan `tlul_adapter_reg.sv` (spi_device), `prim_intr_hw.sv` (gpio), `tlul_socket_1n.sv`,
`tlul_request_loopback.sv` (all in mbx; the first two also in sysrst_ctrl), and PULP `spill_register_flushable.sv`
(camera_if; in cdc_4phase). A skill learned on training tasks could carry their clean code.

Learners compared: `gepa_opencode_go.yaml` has a hard stop (`budget.hours: 36`) and SkillOpt none, and their rollout
budgets differ: GEPA can run up to about twice SkillOpt's. GEPA: 10 validation rollouts for the seed, 28 steps of 3
parent + 3 child rollouts (fewer when a minibatch is skipped as perfect), and 10 more for each accepted child, so 178
to 458; SkillOpt: 4 epochs of 20 training rollouts, 10 for the seed's and each candidate's validation, and from epoch 2
a slow update of 2 x 15 with its own gate, about 250 (fewer with the validation cache). How many GEPA runs depends on
how many children it accepts, so count the rollouts in each run's records (`steps.jsonl` rows' tasks plus
`tools.jsonl`'s `run_agent` task ids) and report them, and whether GEPA hit its stop, beside the scores.

## Differences from the paper

- **An agent, not three model calls.** The paper sends one JSON prompt per stage, with all the sources inline, and the
  model may not run tools. Here the agent reads the files, runs the simulators (its own testbenches), and writes all
  three stages in one session. The stage order and their information boundaries are kept: no hints, and a negative
  detection ends the task.
- **Answer formats.** The localization may be line numbers (the benchmark's legacy format, which its grader still
  reads) as well as source excerpts. The repair is edits in place, made into the diff the benchmark's `edits_to_patch`
  would make, with the same guards.
- **Invalid answers score 0.** The benchmark leaves format failures out of its means (`status=failed`). Here a missing
  or invalid detection scores 0, as a negative one does; an invalid localization gives L = 0 (as the benchmark does for
  one that does not resolve); an invalid repair gives F = V = 0.
- **The scoring is in the instruction.** The paper's prompts do not describe the scoring.
- **Subset.** 100 of the 413 instances, at most one per group of instances that share an IP, a top module or an
  injected file's clean content (239 groups), so near-duplicates are never split across train and test. The paper
  reports all 413 instances and macro-averages per IP. Labels in the subset: CWE-440 35, CWE-1429 13, CWE-1276 10,
  CWE-1271 10, 13 other CWEs 32; 56 Verilator and 44 iverilog tasks.
- **Tools.** Verilator 5.044 (release; the evidence used 5.045-devel rev v5.044-22) and Icarus Verilog 12.0 (the
  evidence has 12.0 and 11.0). Harbor's oracle agent on Modal, with the separate verifier, scores 1.0 with them on all
  100 subset tasks (the reference repair and the labeled answer); two instances whose reference repair fails its own
  verification package are never picked (`ORACLE_FAILED` in `utils/convert.py`). Yosys 0.60 is YoWASP's WebAssembly build without the slang plugin, for the agent only: the grader does not
  use it.
- **Labels.** The release's samples are all `candidate` with `benchmark_admitted: false` (the README's caveat), as in
  the paper's evaluation. There are no clean negatives, so detection measures no false-positive rate.
