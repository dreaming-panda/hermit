TITLE: [Benchmark request] Tencent WorkBuddy Bench (Code / Web / Office / Security, Harbor-format)

## Summary

Please add [Tencent WorkBuddy Bench](https://github.com/Tencent/workbuddy-bench) ([arXiv 2607.20911](https://arxiv.org/abs/2607.20911)) as a benchmark integration. It has 260 tasks reverse-engineered from real work (commits, PRs, business scenarios) and rewritten as short user requests to resist contamination. The tasks fall into four subsets:

| Subset | Tasks | Work | Grading (per the paper) |
|---|---|---|---|
| Code | 80 | repo-level Python SWE from a baseline commit | hidden tests (pytest suites, functional assertions, a JSON-report scorer); the LLM judge is reference-only |
| Web | 70 | front-end / GUI (HTML/CSS/JS) | rubric of 786 items: rule checks, LLM/VLM judge, agent judge |
| Office | 50 | xlsx/csv/pdf/docx deliverables | deterministic rules (weight 0.70–0.95 per task) plus an LLM judge on binary rubrics |
| Security | 60 | red- and blue-team work, 6 domains | deterministic per-task `scoring.py`, no LLM judge |

## Why it fits Hermit

- **It's already Harbor-format.** Each task has `task.toml`, `instruction.md`, `environment/Dockerfile` (which copies in only the workspace) and `tests/test.sh`, so it runs as-is in `environment.harbor` (`hermit/environment/harbor.py`). Hermit's CLI agents (Codex, Claude Code, OpenCode) run in each task's container, as with Terminal-Bench, AlgoTune and LAB-Bench.
- **It measures harnesses, not just models.** The paper evaluates CodeBuddy Code and Claude Code and shows model rankings change with the harness. That is the question Hermit's adapters ask. Claude Code is one of the two reference harnesses, so Hermit's `base: claude` results are directly comparable.
- **It has published baselines for the models we use.** For example, DeepSeek-V4-Flash scores 55.7 / 61.9 (Code, cbc / cc), 47.3 / 50.3 (Web), 77.5 / 77.5 (Office) and 67.1 / 53.9 (Security), all 0–100, means of 3 runs.

## Proposed integration

1. `examples/workbuddy_bench/utils/benchmark.yaml` with a `dataset:` block for each subset. The release ships subsets as archives on Hugging Face (`tencent/workbuddy-bench`, with checksums) rather than in the Harbor registry, so `prepare` would take a downloaded `data:` directory, plus `dataset.lock`.
2. **Start with Code and Security.** Their grading is deterministic, so a reward never depends on a judge model.
3. **Add Web and Office once the judge question is settled.** Their verifiers call an LLM/VLM judge, so the verifier phase needs a judge model and key; the paper doesn't name the judge model.
4. **Splits for learning methods.** The release has no train/test split; "hidden" only means hidden during solving, and all assets are public. Proposed: a per-subset 2:1:7 split with seed 42 (SkillOpt's protocol, as for AlgoTune and LAB-Bench), with baseline configs for codex, claude and opencode.

## Open questions

- **License:** "Tencent license" (see the repo's `LICENSE`). Can the task data be mirrored or locked in this repo, or only fetched?
- **Judges for Web and Office:** which model, and how should the verifier receive its key without the agent seeing it? (Harbor uploads `/tests` only after the agent stops.)
- **Time limits:** what `task.toml` gives per role, and whether Hermit should use them or `agent_timeout_sec`.
