TITLE: [Benchmark request] Harvey's Legal Agent Benchmark (LAB): long-horizon legal work, rubric-graded

## Summary

Please add [Harvey's Legal Agent Benchmark (LAB)](https://www.harvey.ai/blog/introducing-harveys-legal-agent-benchmark) (repo [harveyai/harvey-labs](https://github.com/harveyai/harvey-labs), MIT license, release `v1.4.0`). It's a benchmark of long, multi-step legal tasks: an agent reads a matter's documents (for example an M&A data room) and produces the deliverables, such as memos, `.docx` and `.xlsx`.

- **Size:** the repo lists 2,010 tasks across 24 practice areas plus contracting, with about 114,000 expert-written rubric criteria (roughly 57 per task). Harvey's announcement described 1,200+ tasks and 75,000+ criteria, so the set has grown. Scores across releases aren't always comparable, so pin the release.
- **Grading:** all-pass. A task scores 1.0 only if every criterion passes. An LLM judge checks the criteria; the defaults are `claude-sonnet-4-6` and `gpt-5.5`, run independently, configurable with `--judges`.
- **Difficulty:** strict all-pass is hard. Harvey reported under 10% for frontier models at launch, and public leaderboards (Vals, Artificial Analysis) now top out around 20–30% depending on version and harness. That leaves room for learned harness improvements.

## Why it fits Hermit

- It's a long-horizon agent task (tools, files, deliverables), the setting Hermit's adapters and evolvers target, in a professional domain none of Hermit's benchmarks cover yet.
- LAB's own agent loop is a small fixed toolset (`bash`, `read`, `write`, `edit`, `glob`, `grep`, `finish`) in a per-task sandbox (Podman, `--network=none`; `/workspace/documents` read-only; deliverables under `/workspace/output`). That maps directly onto a Hermit task environment and a CLI agent working in a directory.

## Proposed integration

LAB isn't Harbor-format. A task is `task.json` (`instructions`, `deliverables`, `criteria`, `tags`) plus `documents/`, and its harness drives model APIs through `ModelAdapter`s, not agent CLIs. Two options:

1. **Convert tasks to Harbor tasks** (`examples/harvey_lab/utils/convert.py`). The environment holds the documents read-only and an empty `output/`. The instruction comes from `instructions` and `deliverables`. `tests/test.sh` runs `lab_core`'s judge on `output/` and writes the all-pass reward (with per-criterion pass counts as extra metrics). Hermit's CLI agents then run as in other Harbor benchmarks.
2. **Or wrap `lab_core` as a Hermit task family**, with the agent in Hermit's sandbox environment and the judge as a Hermit judge.

Either way:
- **Splits:** sample a fixed subset (stratified by practice area) and split it 2:1:7 with seed 42 for learning methods.
- **Learner signal:** keep the rubric's per-criterion results out of the agent's view, and give learners only what the protocol allows. All-pass rewards are sparse, so `n_passed / n_criteria` may be the better learning signal, reported beside the official all-pass rate.

## Open questions

- **Judge cost:** about 57 criteria × 2 judges per task. Should Hermit support one judge (`--judges <model>`) for development runs and two for reported numbers?
- **Judge keys:** the judges need Anthropic/OpenAI keys at verify time. How should they reach the verifier without reaching the agent's sandbox?
- **Dependencies:** `.docx` grading needs pandoc 3.5+ (`lab_core/sandbox/install_pandoc.sh`), which belongs in the verifier image.
- **Release pinning:** how to pin the release and record it in `dataset.lock`. Are there private holdout tasks that public runs should not claim to cover?
