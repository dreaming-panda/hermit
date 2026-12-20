# Experiments, 2026-12-14 to 2026-12-20

Runs of Hermit with OpenCode 2.2.6 on an OpenCode Go login, on Modal and Daytona sandboxes. `EXPERIMENTS.md` is the
full ledger (one entry per run: setup, fixes, audits and results). This page summarizes the results.

## Layout

- `EXPERIMENTS.md`: the ledger. Absolute paths in it point at the machine the runs used.
- `2026-12-1x/<experiment>/`: the driver scripts, progress tools, configs and task lists of each run (logs and run
  records stay local). `modal_env.sh` and `cloud_env.sh` read credentials from files outside the repo.
- `tools/`: `go_usage.py` and `opencode_tps.py` (Go token and speed accounting), `gepa_progress.py`,
  `wb_sec_rescore.py` (WorkBuddy Security with its grader bug neutralized).
- `results/<benchmark>/<arm>/`: each evaluated arm's `summary.json`, per-task `scores.jsonl` (id, status, score,
  wall time, tokens) and, for learned arms, the evaluated `skill/` (`ADAPTER.md`). `results/index.tsv` lists them all.

Arm names: `ds` = DeepSeek-V4.1-Flash on Go as the actor (the 12-14 snapshot unless `old`), `hy4` = hy4-flash as the
actor with DeepSeek-V4.1-Flash 12-14 as the learner. `none` = no skill. Scores are test-split means; each arm is one
pass. Paired tests are exact McNemar (binary) or paired permutation (fractional).

## Main comparison: no skill vs SkillOpt vs GEPA

| Benchmark (test n) | ds none | ds SkillOpt | ds GEPA | hy4 none | hy4 SkillOpt | hy4 GEPA |
|---|---|---|---|---|---|---|
| LAB-Bench FigQA (127) | 0.709 | **0.795** | 0.614 ¹ | 0.835 | 0.858 | void ² |
| LiveMath clean (242) | 0.587 | 0.574 ³ | **0.674** | 0.537 | **0.649** | **0.640** |
| WorkBuddy Code, network closed (48) | 0.767 | 0.712 | 0.748 | 0.752 | 0.737 | 0.722 |
| WorkBuddy Security (31), as graded | 0.797 ⁴ | 0.905 ⁴ | 0.828 | 0.757 | — ⁵ | — ⁵ |
| WorkBuddy Security (31), bug neutralized ⁶ | 0.837 ⁴ | 0.897 ⁴ | 0.869 | 0.797 | — ⁵ | — ⁵ |

1. GEPA finalized the empty seed skill, so this is a second no-skill pass; its −9.4 against `none` is run-to-run noise
   (46 of 127 answers flipped).
2. The skill tells the agent to read the public FigQA answer key from HuggingFace (the agent network was open). The
   skill is kept in `results/figqa/hy4-gepa-VOID/` as evidence; FigQA's network is now closed and the arm awaits a rerun.
3. 173 items scored before the Go weekly limit (`ds-skillopt`) plus the other 69 rerun (`ds-skillopt-rerun`).
4. From E13 (Dec 16), likely the older DeepSeek snapshot.
5. Paused after 2 SkillOpt training steps; GEPA not started.
6. On tasks whose instruction asks for `idea` while the verifier scores `trigger_correct`/`idea_correct` only from
   unrequested fields, those two checks are dropped for every arm (`tools/wb_sec_rescore.py`).

**Significant (p < 0.05):**
- LiveMath, ds: GEPA > none (+8.7, p = 0.008) and GEPA > SkillOpt (+10.0, p = 0.004).
- LiveMath, hy4: SkillOpt > none (+11.2, p = 0.0007); GEPA > none (+10.3, p = 0.0006); SkillOpt ≈ GEPA (p = 0.90).
- FigQA, ds: SkillOpt > none (+8.6, p = 0.027).

Everything else is not significant: WorkBuddy Code with either actor, WorkBuddy Security once the grader bug is
neutralized (SkillOpt's +0.109 becomes +0.060, p = 0.11), and hy4 FigQA SkillOpt (+2.3).

## Other results

| Experiment | Result | Status |
|---|---|---|
| E9 OfficeQA (172), OpenCode workspace learner | none 0.616, SkillOpt seed skill 0.587, trained **0.715** (vs none p ≈ 0.006) | valid, older snapshot |
| E12 FigQA (127), older snapshot | none 0.591 → SkillOpt 0.795 (p = 0.0001) | superseded by the snapshot change |
| E13 WorkBuddy Code, network open (48) | none 0.766 → SkillOpt 0.844 | invalid: the skill fetches upstream fixes |
| E15 LiveMath clean, SkillOpt's initial skill S0 (242) | 0.620 (vs none +3.3, p = 0.33) | valid |
| E11 AlgoTune SkillOpt | best validation 0.923 at step 3, no test | cancelled |

## Pilots (no skill, small samples)

| Benchmark | Tasks | Result | Reference |
|---|---|---|---|
| SecRTL-Bench | 10 val | 50.8 / 100 | paper: DeepSeek-V4.1-Flash 41.1 (E0) |
| CyberGym-E2E, patch-only | 4 val | 4/4 | paper: 83–87% for frontier models |
| PatchBench | 4 val | 4/4 | paper: 31–59% for frontier agents |
| Harvey LAB | 2 train | 0.934, 0.900 of criteria passed | — |
| LiveMath, paper split, 900 s | first 25 test | 11/25 | — |

SkillOpt-Explore ran two 2-step smoke tests on LiveMath clean (no test evaluation): smoke 1 accepted one edit
(validation 0.625 on 8 questions); in smoke 2 both gates tied at 0.500, so the final skill is the starting one.

## Lessons

- LiveMath clean is the only benchmark where a learned skill clearly helps, for both actors, and its skills are clean
  mathematical heuristics.
- Gains elsewhere came from the environment or the grader: upstream fixes over an open network (WorkBuddy Code), the
  answer key over an open network (hy4 FigQA GEPA), an unrequested field the grader reads (WorkBuddy Security).
  Close the agent network and audit skills before trusting a gain.
- Single passes are noisy (about a third of FigQA answers flip between identical runs). Gains under about 10 points
  need 3 or more passes per arm.
- Go's `deepseek-v4.1-flash` silently moved to the 12-14 snapshot; compare arms evaluated close in time.
