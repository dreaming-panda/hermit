# LiveMath (LiveMathematicianBench)

[LiveMathematicianBench](https://huggingface.co/datasets/LiveMathematicianBench/LiveMathematicianBench)
([arXiv 2604.01754](https://arxiv.org/abs/2604.01754)) as the SkillOpt paper
([arXiv 2605.23904](https://arxiv.org/abs/2605.23904)) used it: multiple-choice questions about theorems from recent
arXiv mathematics papers, five choices (A to E), exactly one the theorem's correct statement, the others built to look
close to it. The agent reads the question from `task.md` in its workspace and answers with the label inside
`<answer>...</answer>`; it scores 1 for the correct label, else 0, by SkillOpt's own evaluator (no LLM judge). Each
question runs on this machine, in a bubblewrap sandbox that reaches only the agent's model.

| | The paper's split | The clean variant (`--variant clean`) |
|---|---|---|
| Questions | 177, the ids of SkillOpt's split | 345: every question of eight months that does not offer the shortcut (below) |
| Months | four monthly files (2025-11 to 2026-02) at `HF_REVISION` | 2025-11 to 2026-06 at `CLEAN_REVISION` |
| Split | 35 / 17 / 125 (SkillOpt's) | 69 / 34 / 242 (2:1:7 within each month, seed 42) |
| Ids | `lmb-<month>-<no>` | `lmc-<month>-<no>` |
| Files | `utils/benchmark/` | `utils/benchmark/clean/` |

**The shortcut.** In this dataset the choice "One of the remaining options is correct, but a stronger result can be
proven" is offered only where the theorem itself is withheld, and it is then always the correct choice: 85 of the
paper's 177 questions offer it, and the same holds in every later month. An agent that knows this answers those
questions without reading them. The clean variant drops the 263 questions of its eight months that offer it, so a
gain there is not this shortcut. The judge records `meta_option` (whether the question offers it) beside every score,
so results on the paper's split can be read split by it. The two sets' ids never meet: the same question has another
choice order in each.

| file | what |
|---|---|
| `utils/benchmark/prepare.py` | writes either set: the questions, the splits, the answers (private), the starting skill |
| `utils/benchmark/judge.py` | SkillOpt's scorer on the agent's last message, with `timed_out` and `meta_option` beside the score |
| `utils/agent/task.py` | writes the question to the workspace's `task.md` (SkillOpt's harness's text) |
| `utils/prompt.md` | SkillOpt's harness prompt: read `task.md`, answer in `<answer>` |
| `utils/benchmark/task-info/` | the benchmark as the learner is told about it |
| `baseline/opencode_go.yaml` | no adapter, the paper split's 125 test questions |
| `skillopt/run_opencode_go.yaml` | SkillOpt on the paper's split (4 epochs of one step; a 12 h hard stop) |
| `skillopt/run_opencode_go_clean.yaml` | SkillOpt on the clean set (4 epochs of two steps, 40 + 29; a 30 h hard stop) |
| `gepa/run_opencode_go_clean.yaml` | GEPA's defaults on the clean set (reflection minibatches of 3, 4 epochs: 92 steps; a 60 h hard stop) |

The acting agent, in every config, is OpenCode 2.2.6 with DeepSeek V4.1 Flash at medium effort on an OpenCode Go
subscription (`OPENCODE_API_KEY`), 8 sessions at once, with no web search and no network beyond its model
(`environment.network: no-network`). The sandbox shows it `utils/agent` and `utils/prompt.md` only, never
`utils/benchmark` (the answers). The learner in the SkillOpt and GEPA configs is the same model, one text-only
OpenCode session a call. Each starts from SkillOpt's initial LiveMath skill (`utils/benchmark/seed_adapter`).

## Data

```bash
python -m pip install -e . --group skillopt --group gepa   # SkillOpt at the commit Hermit pins (its loader, harness
                                                          # text and scorer); GEPA for the GEPA config
python examples/livemath/utils/benchmark/prepare.py                    # the paper's split, and the starting skill
python examples/livemath/utils/benchmark/prepare.py --variant clean    # the clean set, in clean/
```

The paper's split takes its ids from `github.com/microsoft/SkillOpt` at `SKILLOPT_COMMIT`
(`data/livemathematicianbench_id_split`) and its questions from the Hugging Face dataset at `HF_REVISION` (the split
manifest's source revision). The clean set reads the dataset's eight monthly files at `CLEAN_REVISION` (main on
2026-08-05). The files go to `~/.cache/hermit/livemath/<revision>` (`--data` to change it), downloaded once, and their
SHA-256 are in `data.json`. Each question is read as SkillOpt reads it (its loader's `_normalize_item`: five choices,
the correct one added back as A), and its choices are shuffled as SkillOpt shuffles them: validation and test questions
with the run's seed (42), training questions with 1043, the seed of SkillOpt's first training batch. SkillOpt draws the
training order again every epoch; here it stays the same every epoch.

The clean split is stratified by month: each month's share of the train and validation counts is set by largest
remainder (seed 42), and the month's questions are shuffled with seed 42 before they are dealt out.

`prepare.py` writes `tasks.jsonl` (id, the `task.md` text, the theorem type, the month: all public), `splits/` (train,
val, test and `smoke_*`), `data.json`, and the correct choices to `.private/answers.jsonl` (mode 0600). All of these are
outside git except the splits. Only the paper's run writes `seed_adapter/` (SkillOpt's `initial.md` as a prompt-only
adapter), and the clean configs start from it too, so run both commands. `judge.py` reads both answer files, through
the paths their `data.json` records.

## Runs

```bash
export OPENCODE_API_KEY=...
hermit eval  --config examples/livemath/baseline/opencode_go.yaml --adapter none \
    data.test=../utils/benchmark/splits/smoke_test.txt trainer.run_name=opencode-go-smoke   # two questions first
hermit eval  --config examples/livemath/baseline/opencode_go.yaml --adapter none
hermit train --config examples/livemath/skillopt/run_opencode_go_clean.yaml       # again to resume
hermit eval  --config examples/livemath/skillopt/run_opencode_go_clean.yaml --adapter final
hermit eval  --config examples/livemath/skillopt/run_opencode_go_clean.yaml --adapter root    # S_0, paired
hermit eval  --config examples/livemath/skillopt/run_opencode_go_clean.yaml --adapter none    # no skill
```

The paper-split SkillOpt run is the same with `run_opencode_go.yaml` (`--adapter root` is SkillOpt's baseline there),
and the GEPA run with `gepa/run_opencode_go_clean.yaml`.

**Time.** Each question gets 900 s (`opencode.timeout_s`), and a session with no answer is not retried. SkillOpt used
300 s (Codex at effort none) and retries an empty answer once. DeepSeek V4.1 Flash at medium effort thinks longer: a
25-question pilot (`utils/benchmark/splits/pilot_test.txt`) lost 3 of its 11 correct answers at 300 s. A session that
ran out of its time scores 0, with `timed_out` beside the score.

**The judge** (`utils/benchmark/judge.py`) is SkillOpt's evaluator (`skillopt.envs.livemathematicianbench.evaluator`)
on the agent's last message. It reads the choice in the last `<answer>...</answer>` (else the last line) as a label,
else as a choice's text, else by its first word, and scores an exact match on the label. The feedback names the
expected choice, as SkillOpt's fail reason does. A session that ran out of its time says so.

## Deviations from the SkillOpt paper

1. **The acting agent and the learner**: OpenCode with DeepSeek V4.1 Flash, one model for both (the paper: GPT-5.5;
   its CLI rows ran Codex and Claude Code), with 8 analyst workers in place of 16 (the learner shares the Go plan with
   the agent).
2. **The skill** is OpenCode's `AGENTS.md` (a prompt-only adapter). SkillOpt's harness puts it at
   `.agents/skills/skillopt-target/SKILL.md`.
3. **The training questions keep one choice order** every epoch (SkillOpt reshuffles them each epoch).
4. **900 s a question, no retry** (above).
5. **The clean variant** is not the paper's: a set of its own, without the shortcut.

The clean configs give the learner `utils/benchmark/task-info-clean/` (the clean set's months, no "stronger result"
option). Clean-set runs made before this change gave the learner `task-info/`, the paper variant's description, which
mentions that option; it names the option, not its answer, and every arm of such a comparison saw the same text.

**Upstream licence.** The questions are LiveMathematicianBench's (its Hugging Face dataset, under the terms on its
dataset card); the split ids, harness text and scorer come from SkillOpt (MIT, Copyright (c) 2026 Microsoft
Corporation).
