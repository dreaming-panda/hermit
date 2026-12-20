# Hermit experiments ledger

One entry per run. **Status:** done, running, invalid or superseded. A score is the test split's unless it says otherwise.
Records live where each entry says. Configs moved out of the repo are under `2026-12-14/` (its README).

## Latest

### E13: WorkBuddy Bench Code and Security in Modal CPU sandboxes, OpenCode on OpenCode Go (2026-12-16, Code done; Security running)
- **Why:** open-model headroom on deterministic subsets. Per the paper, DeepSeek-V4-Flash scores Code 55.7 (CodeBuddy Code) / 61.9 (Claude Code) vs GLM-5.2 77.1, and Security 67.1 / 53.9 vs GLM-5.2 80.9. The harness sensitivity is strong.
- **Code:** worktree `~/hermit-src/hermit-workbuddy`, branch `workbuddy-bench` (from `labbench-modal`), commit dc2546f, with its own `.venv` (`uv pip install -e '.[test]' --group skillopt`). `examples/workbuddy/{code,security}/`, `utils/patches.py`.
- **Data:** HF `tencent/workbuddy-bench` v1.0 archives (sha256 checked), in `~/.cache/hermit/workbuddy-bench/v1.0/`. Prepared copies are in `~/.cache/hermit/harbor-tasks/workbuddy-{code,sec}@1.0/`.
- **Integration findings:**
  - Code is graded by WorkBuddy's CompositeVerifier, not Harbor, and its `test.sh` is a stub that exits 64. Each `test.sh` is now generated from the release's `shared/verifier/rule.py` (families: pytest_injected 22, script_verifier 54, repo_understanding 4). Its compose file was only a host gateway, so it was removed and the tasks run in Modal direct mode.
  - Security graders write reward/overall/score; a wrapper maps them to `reward`. The 9 multi-step tasks are set aside (Hermit's Harbor driver does not serve multi-step tasks), leaving 51.
  - Harbor's keepalive overrides CMD in both Docker and Modal, so the default is kept.
  - One `debian:bookworm-slim` task had no curl, wget or python3, so the OpenCode step failed to build. Fixed with an apt fallback that purges curl after the download.
- **Splits:** Code 24/8/48, Security 15/5/31 (2:1:7, seed 42).
- **Smoke (baseline, 2 tasks each, 0 errors, about 2 min for Code and 15–25 min for Security):**
  - Code: bug_fix-easy-a_crash_in_local 0.333 (1/3 tests, twice); product_policy-medium-coupon_eligibility 0.846, then 0.769.
  - Security: linux-ld-preload-investigation 0.79, then 0.82; bb-bin-oob-read-003 1.0 (after the build fix).
- **Logs:** `2026-12-16/workbuddy_opencode_go_modal/`.
- **Independent review (before launch), commit b6b823e. Two blockers fixed:**
  1. **Code grading did not match WorkBuddy's runner.** It now follows `workbuddy_bench.judge` at Tencent/workbuddy-bench@a4ef69ca06 (a clone in `~/.cache/hermit/workbuddy-bench/src`, needed at prepare):
     - the resilience rewrite of fragile `verifier.py` (23 of 54), with the fixed denominator;
     - `score.json` first, clamping, and build or judge errors scoring 0.
     - Tested on synthetic payloads: a run truncated after 2 of 13 checks scores 0.154 (it was 1.0 before).
  2. **Hermit's deployment in `/workspace` counted as code changes under SkillOpt.** Before, all 4 repo_understanding tasks would score 0 and all 4 testing tasks would always fail, skewing the comparison with the baseline. `test.sh` now removes it, restoring a tracked `AGENTS.md`.
  - **Also:**
    - The scorer is staged at `/environment` and stale results are removed.
    - `set -e` now holds in `wb_grade.sh`.
    - The Security patch checks every task before changing any.
    - Code sandbox lifetime is 4200 s.
    - `utils/score.py` reports Security's difficulty-weighted mean (1/1.5/3/6) beside the plain one.
  - **Noted:**
    - The release license says WorkBuddy Bench is not intended for use within the EU.
    - `bb-bin-oob-read-003`'s image ships a working PoC (a release issue).
- **Post-review smoke (0 errors):**
  - Code with an adapter deployed: repo_understanding-hard-interface_http_flow scored 0.733 with an empty `business.patch` (the cleanup works); testing-medium-format_errors 1.0 (14/14).
  - Security: the compose task bb-bin-stack-auth-002 ran in `_ModalDinD` and scored 1.0; supply-chain-npm-postinstall (node:20-slim) 1.0.
- **Code launched 02:07 (commit b6b823e), 16 Modal sandboxes:**
  - `code_run_all.sh`: SkillOpt train (24/8, 4 epochs, resume-retry) then eval final on 48.
  - `code_baseline.sh`: eval none on 48.
  - Logs: `code_*.log`. `code_progress.py` prints a summary.
  - At 02:09: 6 trials done, 0 exceptions, mean 0.835.
- **Code baseline done (02:07–02:21, 13.5 min):** no adapter, 48 test tasks.
  - **Mean 0.766** (fraction of checks passed); difficulty-weighted 0.803.
  - Full passes 23/48; zeros 2; 0 errors; all 48 `ok`.
  - Paper (all 80 tasks, 3 runs): DeepSeek-V4-Flash 55.7 (cbc) / 61.9 (cc). Ours: V4.1 Flash, OpenCode, test split only, 1 run, so not directly comparable.
  - Records: `hermit-workbuddy/examples/workbuddy/code/runs/opencode-go-baseline/eval/none/`.
- **Code SkillOpt training (02:07–04:25, 2 h 18 min):** 0 exceptions.

| Step | Rollout mean (24 train) | Gate on 8 val |
|---|---|---|
| 1 | 0.869 (empty skill) | edit rejected (empty skill's val 0.901) |
| 2 | 0.912 | edit rejected, but the epoch-end **slow update accepted**, val 0.942 |
| 3 | — | rejected |
| 4 | 0.935 | **accepted**, val **0.962** (best) |

  - The final skill is tree commit 54d48f6. The step-2 skill (5.5 KB) said: preserve the observable behaviour of refactors; use the upstream implementation and repo history as the spec; never trust self-written tests; task-type specifics; hygiene.
- **Code test (48 tasks):**

| Skill | Mean | Weighted | Full passes | Errors | Wall |
|---|---|---|---|---|---|
| none (baseline) | 0.766 | 0.803 | 23 | 0 | 813 s |
| **SkillOpt final** | **0.844** | 0.846 | **29** | 0 | 537 s |

  - Paired: better 14, worse 7, same 27. Diff +0.078. Paired permutation p = 0.042; sign test p = 0.19. Moderate evidence: one run each, with noticeable per-task run-to-run variance (the smoke task scored 0.85, then 0.77).
- **Cleanup audit (final test, adapter deployed):** repo_understanding ×2 and testing ×3 have 0 Hermit files in their patches, an empty `business.patch`, and rewards 0.88–1.0. Without the fix they would have scored 0 or failed.
- **Whole Code experiment:** about 2.5 h on Modal.
- **Security split fixed (commit a6972da) before launch.** The seed-42 split had put all 6 white-box tasks in test. Hermit now supports `dataset.split.stratify` (a task.toml metadata field; largest-remainder shares, same totals; plain splits unchanged), and Security splits by category, 15/5/31: white-box 2/1/3, black-box 4/1/8, malware 3/1/7, security-ops 2/1/5, exploitation 2/1/4, agent-security 2/0/4. Also fixed 4 example tests that had failed since the LAB-Bench Modal commit (variant-folder layout).
- **Security launched 04:42 (commit a6972da), 16 Modal sandboxes:**
  - `sec_run_all.sh`: SkillOpt 15/5 (stratified), 4 epochs, then eval final on 31.
  - `sec_baseline.sh`: eval none on 31.
  - Logs: `sec_*.log`. `sec_progress.py` prints a summary.
  - **Early observation:** agents finish in 10–112 s (budgets are 30–85 min) with 2–13 tool calls and no errors. Many score 1.0, but some stop early with partial credit (e.g. a 2FA bypass at 0.25 after 10 s). Quitting too soon is a likely target for the learned skill.
- **Security baseline done (04:42–05:21, 39 min):** no adapter, 31 test tasks.
  - **Mean 0.797**; difficulty-weighted **0.756** (the release's headline metric).
  - Full passes 17/31; zeros 1; 0 errors; all 31 `ok`.
  - Paper (60 tasks incl. multi-step, 3 runs): DeepSeek-V4-Flash 67.1 (cbc) / 53.9 (cc). Not directly comparable.

### E12: LAB-Bench FigQA in Modal CPU sandboxes, OpenCode on OpenCode Go (2026-12-15, done)
- **Why:** AlgoTune (E11) takes ~2 days, and this host's Docker is congested. LAB-Bench trials take about a minute, and Modal runs them off this host.
- **Setup (a new environment, nothing shared with E11):**
  - Worktree `~/hermit-src/hermit-modal`, branch `labbench-modal` (from `opencode-parity` a06a719), commit f490388, with its own `.venv`.
  - Harbor venv `~/.cache/hermit/harbor-venv-modal`: harbor 0.28.0 plus modal 1.7.0 (`harbor[modal]`).
  - Modal credentials come from `~/.modal` (now mode 600) via `2026-12-15/labbench_opencode_go_modal/modal_env.sh` (mode 600) as `MODAL_TOKEN_ID`/`SECRET`. `~/.modal.toml`'s profiles are untouched.
- **Code:** `examples/labbench/modal/`:
  - `benchmark.yaml` and `patches.py`: LAB-Bench's patch, plus OpenCode 2.2.6 baked into each image. The binary is npm `@opencode/cli-linux-x64` with a pinned sha256, byte-identical to the local binary.
  - `keepalive: [/entrypoint.sh]`, because Harbor's default no-op would skip the choice shuffle and the verifier's mapping.
  - `disk_gate_gb: 0`.
  - Configs: `baseline_opencode_go.yaml` and `skillopt_opencode_go.yaml`, both 16 sandboxes at a time; SkillOpt uses 8 analyst workers.
  - The tasks are a separate prepared copy `labbench@1.0+6ccedf6f2e3d`, with the same splits as `utils/`.
- **Smoke (2 questions):** 2/2, 0 errors, 82 s wall. Per trial: sandbox start 24–38 s (first image builds), install 0 s, agent 25–41 s, verifier 1–4 s.
  - For comparison, Harbor's opencode-v2 installer took ~410 s per trial in E7.
  - Records: `~/.cache/hermit/harbor/jobs/labbench-modal-opencode-go/`.
  - The first attempt failed with `No module named 'dockerfile_parse'`; fixed by installing `harbor[modal]`.
- **Review (independent agent) before launch:** no blockers. Fixed in commit 600f4c4:
  - Modal's infra errors were classified as the agent's failures; they now count as `sandbox_failed` (infra, retried), with a test.
  - `sandbox_timeout_secs: 3600`, because Harbor's default of a day would leave orphaned sandboxes billing.
  - Stricter `patches.py` idempotence and refusal order (task hashes unchanged), and the venv recipe is documented.
  - Kept: the network is public in both variants (agents can `pip install`, and could `curl` the public dataset), so audit transcripts for downloads after the runs.
- **Launch (22:18, in parallel with E11):**
  - `2026-12-15/labbench_opencode_go_modal/run_all.sh` runs SkillOpt train, then eval final. It retries `hermit train` (which resumes) up to 3 times.
  - `baseline.sh` runs eval none on the 127 test questions.
  - Both use 16 Modal sandboxes.
  - Logs: `train.log`, `eval_final.log`, `eval_none.log` and stage files. `progress.py` prints a summary.
  - The first two train starts failed:
    - SkillOpt was missing from the new venv; installed with `uv pip install -e . --group skillopt`.
    - The strict-sandbox probe timed out: a trivial `bwrap` took 183 s at 22:22, then 0.1 s minutes later, a transient host namespace stall.
  - Training runs from 22:26.
- **Baseline done (22:18–22:31):** no adapter on 127 test questions, **0.591 (75/127)**, 0 errors, all 127 `ok`, wall 751 s (12.5 min) at 16 Modal sandboxes. Records: `hermit-modal/examples/labbench/modal/runs/modal-opencode-go-baseline/eval/none/`.
- **SkillOpt training (22:26–00:20, 1 h 55 min):** 535 Modal trials, 0 exceptions.

| Step | Rollout mean (36 train) | Gate on 18 val |
|---|---|---|
| 1 | 0.500 (empty skill) | accepted, val 0.667 |
| 2 | 0.778 | rejected |
| 3 | 0.778 | accepted, val **0.722** (best) |
| 4 | 0.778 | rejected |

  - The final skill is step 3's: tree commit e8810eb, final 0e0c0fe, `ADAPTER.md` 5.8 KB. It covers the answer-file contract plus read-back, writing a provisional answer early, figure technique (whole view, then crop and enlarge panels, no answering from memory), and matching options by text.
- **Test (127 questions, 16 Modal sandboxes):**

| Skill | Accuracy | Errors | Wall |
|---|---|---|---|
| none (baseline) | 0.591 (75/127) | 0 | 751 s |
| **SkillOpt final** | **0.795 (101/127)** | 0 | 782 s |

  - Paired by question: final-only right 34, baseline-only right 8. **Exact McNemar p = 0.0001.** That is +20.5 points.
- **Audits:**
  - **Web lookups** (Google, Crossref, Europe PMC; never the LAB-Bench dataset) appear in 1% of baseline trajectories, 1% of training and 0% of the final test. The skill never mentions the web.
  - **Misses:** wrong letters dominate both runs (baseline 64, final 19 in the trial windows). Missing answer files are 6 vs 7. So the gain is correctness, not format fixes.
- **Whole experiment:** about 2 h 15 min of wall time for baseline, training and test.

### E11: AlgoTune full, SkillOpt with OpenCode acting and learning on OpenCode Go (2026-12-15, CANCELLED 2026-12-16 13:30 at the user's request)
- **What:** SkillOpt paper protocol (31 train / 15 val / 108 test, 4 epochs, strict gate, slow update and meta skill from epoch 2). The agent and the learner are both OpenCode 2.2.6 + DeepSeek V4.1 Flash (medium) on `login: opencode-go`, the agent in each task's Harbor container. Then the final skill on the 108 test tasks. Then the baseline: no adapter on the same 108.
- **Code:** branch `opencode-parity` at a06a719 (pushed to the fork). It includes the file-watcher fix and the start watchdog (E10).
- **Configs:** `examples/algotune/skillopt/run_opencode_go.yaml` (concurrency 6); `examples/algotune/baseline/opencode_go.yaml` (concurrency 6) with its own jobs dir `~/.cache/hermit/harbor/jobs/algotune-opencode-go-baseline`. At most 6 trial containers at a time, each 8 CPUs and 64 GB.
- **Drivers:** `2026-12-15/algotune_opencode_go_full/run_all.sh` (train, then eval final), started 10:41. `then_baseline.sh` waits for it to exit, then runs `baseline.sh` (eval none).
  - The baseline first ran alongside at 3 at a time from 10:41. At the user's request it was stopped at 10:57 to save resources, before any trial finished. Its empty run folder is `opencode-go-baseline.stopped-1041` and its logs are `*.stopped-1041.log`.
  - `resources.sh` logs `resources.csv` once a minute until both drivers exit: RAM, load, CPU, D-state tasks, free disk, containers.
  - Logs: `train.log`, `eval_final.log`, `eval_none.log`, `stages.log`, `baseline_stages.log`.
- **Records:** `examples/algotune/skillopt/runs/opencode-go-skillopt/` and `examples/algotune/baseline/runs/opencode-go-baseline/`. Score with `python examples/algotune/utils/judge.py <eval dir>` (harmonic-mean speedup).
- **At start:** 665 GB RAM available, load ~140 (other users), 200 GB free on `/var/lib/docker`, 65 GB on `/tmp`, 737 GB on `/home`.
- **Estimate:** ~290 training trials at 6 at a time (~24 h), then 108 test trials (~10 h), then the baseline's 108 trials (~10 h).

- **Cancelled 2026-12-16 ~13:30, about 26.8 h in, during epoch 4.**
  - Training reached step 3; no final test or baseline was run.
  - The processes were stopped cleanly and no containers were left.
  - Leftover AlgoTune images and 2 stale containers (ours) were removed, freeing about 15 GB on `/var/lib/docker`.
  - Run records, logs and the adapter tree are kept in `hermit-opencode/examples/algotune/skillopt/runs/opencode-go-skillopt/`.
- **Partial results (training/validation only, no test):**

| Step | Rollout mean (31 train) | Gate (15 val) |
|---|---|---|
| 1 | 0.513 | accepted, val 0.682 → **0.793** |
| 2 | 0.716 | rejected |
| 3 | 0.696 | accepted, val **0.923** |

  - 281 trials: 7 zero-reward (agent mistakes such as Numba `cache=True` or running out of time), and exceptions from 1-hour timeouts plus the trials cancelled by the stop.
- **Why so slow:**
  - Trials averaged 29 min (agent median 17 min, verifier up to 89 min), and only 6 could run at a time on local Docker.
  - Each phase waits for its slowest trial, so epochs took 7–9.5 h.
  - The Modal estimate for the whole experiment was about 19–24 h, against about 50–55 h locally.
- **The 64 GB memory override** (PR #106) exists because the reference timing was killed at 16 GB on some tasks. It dominates cloud cost; measure per-task peak memory before any cloud run.

### E10: AlgoTune, OpenCode acting and learning on OpenCode Go, Harbor (2026-12-15, smokes done; full run not started)
- **What:** SkillOpt on AlgoTune in Harbor task environments. The agent and the learner are both OpenCode 2.2.6 + DeepSeek V4.1 Flash on `login: opencode-go`. The OpenCode binary is mounted into each task container (Harbor 0.25). The smoke is 2 tasks (aes-gcm-encryption, count-connected-components), 2 epochs, then the final skill's test.
- **Configs (branch `opencode-parity`, pushed to the fork at a06a719):** `examples/algotune/baseline/opencode_go.yaml`, `examples/algotune/skillopt/{smoke,run}_opencode_go.yaml`.
- **Driver:** `2026-12-15/algotune_opencode_go_smoke/run.sh`. Logs are `train<N>.log`, `stages<N>.log` and `eval_final<N>.log`.
- **Records:** `~/hermit-src/hermit-opencode/examples/algotune/skillopt/runs/smoke-opencode-go-skillopt-<N>/`. Harbor jobs are in `~/.cache/hermit/harbor/jobs/algotune-opencode-go-smoke/`.
- **Blockers found and fixed:**
  1. **Every trial `adapter_failed`:** `render_exports` ran the conda `python3` on PATH (py3.9). Fixed in commit 53fa29d, which renders with the framework's interpreter.
  2. **Strict sandbox probe timed out once** during an I/O stall on the shared disk. It was transient: the probe passes in 0.6 s since the disk cleanup.
  3. **OpenCode printed nothing for the whole 30-min agent budget, so there was no `solver.py` and a score of 0** (both trials of smoke 3).
     - *Root cause:* OpenCode 2.2.6's server hangs at its start, at its first `watcher subscribe`, when it can get no inotify instance. `fs.inotify.max_user_instances` is 128 here and is counted per user across the machine, and every container's root is one user. Other users' containers left root only 4–7 free instances.
     - *Proof:* with a spare user's 128 instances all held, every start with the watcher hung at `watcher subscribe`, and every start without it ran (3.8 s, 23.9 s). Network, DNS, stdin, the CPU quota and earlier kills were all ruled out.
     - *Fix:* commit 4e24f53 sets `OPENCODE_DISABLE_FILEWATCHER=1` in every OpenCode session.
     - *Safety net:* commits 42b3233 and 77832de add a start watchdog in Harbor environments. A start that prints nothing in 60 s is cut from the stream and stopped with its whole process tree, and restarted up to 5 times; after that the session ends as an outage, which is rerun in a fresh environment. The baseline run at 04:04 showed that this path works.
- **Smoke 4** (the first watchdog version, watcher still on; stopped at epoch 2 so it could be rerun with the fix):
  - Step 1 trials: count-connected-components **7.91x** speedup (score 0.874), with 1 stalled start recovered; aes-gcm-encryption **2.45x** (0.592).
  - Gate: rejected (validation 0.786, the same as step 0's). The learner ran without errors.
- **No-adapter baseline on the 2 smoke tasks** (commit 4e24f53, watcher off; 04:30–05:03, done):
  - 2/2 trials scored, 0 errors, 0 infra failures. Every OpenCode start printed on its first try.
  - Speedups: count-connected-components **111.19x**, aes-gcm-encryption **7.21x**. Harmonic-mean speedup **13.54x** (mean score 0.926).
  - Records: `examples/algotune/baseline/runs/opencode-go-baseline-smoke-fw/eval/none/`.
- **Smoke 5** (commit 4e24f53, started 04:30; logs `train5.log` and `eval_final5.log`). Every trial printed on its first OpenCode start, with 0 errors.
  - Step 1 rollout: aes-gcm-encryption **7.59x**, count-connected-components **74.25x**.
  - Validation of the current skill: 5.94x and 6.68x (mean score 0.841).
  - The learner (2 OpenCode sessions in the sandbox) made an edit that passed the check. Gate validation of the edit: count-connected-components **132.8x**, aes-gcm-encryption 2.35x (mean 0.783), so it was rejected.
  - On a 2-task gate, aes timing noise (2.3–7.6x across runs) decides it. The full run's gate has 15 tasks.
  - Docker on the shared host was slow (`/var/lib/docker` 95% full, load ~320): Harbor's `compose down --rmi local` of one trial took ~30 min after its verifier passed. Not a blocker, but it costs wall time.
  - Step 2 (epoch 2): rollout aes 0.562 / count-connected-components 0.985. The learner's edit (`.hermit/CARD.md`, +3/−1) was accepted as the new best (validation 0.968 vs. 0.841).
  - Final skill's test (09:28–09:53): 2/2 scored, 0 errors, 0 infra. aes-gcm-encryption **2.43x**, count-connected-components **74.71x**. Harmonic-mean speedup **4.72x** (mean 0.788).
  - Two tasks, one run each, so this is no comparison with the baseline's 13.54x. aes timing alone ranges 2.3–7.6x across runs. The smoke shows that the pipeline works end to end.

### E9: OfficeQA Full, OpenCode acting and learning on OpenCode Go (2026-12-14, done)
- **What:** prompt-only skill learning on OfficeQA Full (paper split 50 / 24 / 172), the agent and the learner both OpenCode 2.2.6 + DeepSeek V4.1 Flash on `login: opencode-go`. The agent runs in a `hermit-opencode:2.2.6` container per question (egress proxy to opencode.ai only). Training: steps of 5, 2 epochs = 20 learner steps, from SkillOpt's initial skill.
- **Config:** `~/hermit-src/hermit-opencode/examples/officeqa/opencode_go/run.yaml` (branch `opencode-parity`).
- **Driver:** `2026-12-14/officeqa_opencode_go/run_all.sh` runs train, then eval final, eval initial skill, then eval none. Logs, plus `resources.csv` (RAM, CPU and disk each minute), are in that folder.
- **Records:** `~/hermit-src/hermit-opencode/examples/officeqa/opencode_go/runs/opencode-go-run/`. Eval summaries are in `eval/{final,seed_adapter,none}/summary.json`.
- **Pre-flight checks (verified):**
  - No answer path is reachable: neither the learner's sandbox nor the agent's container sees `.private/answers.jsonl` or the dataset CSV.
  - The learner's `find /` found nothing. The egress proxy denied the agent's attempt to fetch a source bulletin online.
- **Training (done 18:44–22:24):**
  - 20/20 learner steps, no question errors.
  - 84/100 training answers right (epoch 1 40/50, epoch 2 44/50). These are not test scores; the learner saw those answers.
  - About 94M tokens. Final `ADAPTER.md` is 26.8 KB.
- **Test (172 questions):**

| Skill | Accuracy | Errors | Wall | Status |
|---|---|---|---|---|
| trained (`final`) | **0.715** (123/172) | 0 | 50 min | done 23:14 |
| initial (SkillOpt's seed) | **0.587** (101/172) | 0 | 48 min | done 00:02 |
| none | **0.616** (106/172) | 0 | 47 min | done 00:49 |

Paired per question on the same 172 (one pass each, exact McNemar):
- **trained vs. initial: +12.8 points** (27 vs. 5 questions only one got right), p ≈ 0.0001
- **trained vs. none: +9.9 points** (26 vs. 9), p ≈ 0.006
- initial vs. none: −2.9 points (8 vs. 13), p ≈ 0.38, no significant difference: SkillOpt's seed skill does not
  help this agent, but the learned one does

Resources over the run (362 one-minute samples): available RAM 713–1021 GB, CPU 6–80% busy (other users' load
average up to ~450), free disk on `/home` 19–164 GB, on `/tmp` 14–23 GB, on the Docker disk 32–144 GB. At most 8 of our
containers at once. No alert threshold was crossed.

- **Notes:**
  - Docker on this shared machine was congested: `/var/lib/docker` at 96%, 231 `runc` processes blocked on I/O, load average up to about 450 from other users' container churn. Some container starts took about 14 min. Nothing failed.

- **Model-version caveat (noted 2026-12-15):** DeepSeek released **V4.1-Flash-1214** (changelog dated 2026-12-14) under the same name; DeepSeek's API serves "the latest" as `deepseek-flash`. Which snapshot OpenCode Go's `opencode-go/deepseek-v4.1-flash` served, and when it switched, is unknown. So E9 (Dec 14) and E11/E12 (Dec 15) may differ in weights. Within-run comparisons (baseline vs. trained, same window) are unaffected unless the switch happened mid-run.

## Done

### E8: OfficeQA OpenCode smokes (2026-12-14)
- **Configs:** `examples/officeqa/opencode_go/smoke.yaml` on the opencode-parity branch. Each smoke is 4 training questions (2 steps of 2) and 4 test questions.
- **Results:**

| Run | Setup | Test | Errors |
|---|---|---|---|
| `opencode-go-smoke` (worktree, early) | bubblewrap sandbox, Go endpoint as a backend `OCGO_API_KEY` | 3/4 | 0 |
| `opencode-go-smoke` (worktree, container) | `hermit-opencode` container + `login: opencode-go` | 2/4 | 0 |
| `preflight-smoke` | the same, on the final branch code | 3/4 | 0 |

- **Records:** `~/hermit-src/hermit-opencode/examples/officeqa/opencode_go/runs/`. The early sandbox variant is in `2026-12-14/officeqa/opencode_go_sandbox/`.

### E7: LAB-Bench FigQA in Harbor environments, OpenCode on Go (2026-12-14)
- **Config:** `examples/labbench/baseline/opencode_go.yaml`, smoke split (2 questions).
- **Results:**
  - Harbor 0.25 with the machine's OpenCode binary mounted: **2/2**, 0 errors.
  - Harbor 0.28, whose `opencode-v2` agent installs OpenCode 2.2.6 itself: **1/2**, 0 errors.
- **Records:** `~/hermit-src/hermit-opencode/examples/labbench/baseline/runs/`.

### E6: Sentiment smoke on OpenCode login, the `examples/opencode_account/` configs (2026-12-14)
- **What:** 9 sentiment tasks, OpenCode + DeepSeek V4.1 Flash on `login: opencode-go`.
- **Results (train, then test):**

| Config | Path tested | Test | Errors |
|---|---|---|---|
| `run.yaml` | workspace agent + ACE over `llm: {cli: opencode}` | 0/3 | 0 |
| `run_react.yaml` | react over the endpoint | 0/3 | 0 |
| `run_workspace_learner.yaml` | the opencode Evolver | **3/3** | 0 |

- ACE's 0s come from its adapted generator instructions (a `bullet_ids:` line breaks the JSON-only judge), as on Claude.
- The first attempt failed all learner calls: the sandbox showed `~/.local/share/opencode`. That was fixed, then rerun as `oa2-*`.

### E5: ServeLearnBench retail_l3, prompt-only with the OpenCode learner (2026-12-14), INVALID
- **Setup:** agent and learner both DeepSeek V4.1 Flash on OpenRouter. 624 serving requests in 52 blocks, then 537 held-out tests.
- **Result:** H 100.0 / F 100.0 on all 537. **Invalid:** the learner read the benchmark's hidden policy and verifier from `site-packages/servelearnbench` (in 15 of 52 steps), because Hermit's learner sandbox shows the environment's packages. Reported as Infini-AI-Lab/hermit#148. Not rerun.
- **Cost:** about $10.40 at OpenRouter peak prices ($5.27 agent, $5.17 learner).
- **Records:** `~/code/metaworld-runs/slb_po_oc_retail_l3/`. Config in `2026-12-14/servelearnbench/prompt_only_opencode/`.
- **Smokes:** `slb_po_oc_smoke1` failed (stale `OPENROUTER_API_KEY` in `~/.bashrc`, 401). `slb_po_oc_smoke2` served 9/12 and passed its 4 smoke tests.

### E4: Sentiment smoke, OpenCode + DeepSeek V4.1 Flash on OpenRouter (2026-12-14), superseded by E6
- **Results:** ACE 0/3 → 1/3; workspace learner → 3/3. About $0.03.
- On the Go endpoint as a backend (`OCGO_API_KEY`): workspace learner 0/3 → 3/3.
- **Configs:** `2026-12-14/claude_subscription/run_*opencode*.yaml`.

### E3: Sentiment smoke on a Claude subscription, Haiku 5.5 acts / Opus 5.5 learns (2026-12-14)
- **Results:**

| Config | Before → after | Note |
|---|---|---|
| `run_opus` (ACE) | 0/3 → 0/3 | every Reflector/Curator call was refused (`model_refusal_no_fallback`): upstream ACE asks for a "thinking process" (issue #145, fix on branch `ace-reasoning-wording`) |
| `run_react_opus` | 0/3 | |
| `run_workspace_learner_opus` | 0/3 → **3/3** | |

- The account was reportedly suspended for about 1 h after the repeated refused calls. Don't repeat flagged prompts.
- **Configs and records:** `2026-12-14/claude_subscription/`.

## Code and reports
- **Branch `opencode-parity`** (fork https://github.com/dreaming-panda/hermit, pushed, no PR): OpenCode as a full Base Agent. It adds login opencode-go/zen, containers, Harbor, `llm: {cli: opencode}`, the six learning methods and docs. Three commits, reviewed twice, tests green apart from failures that pre-exist on main.
- **Branch `ace-reasoning-wording`** (local only, `~/hermit-src/hermit-ace`): the ACE prompt fix.
- **Issues filed as dreaming-panda on Infini-AI-Lab/hermit:**
  - #145: ACE prompts refused by Claude.
  - #146: CL-Bench needs a private fork.
  - #148: ServeLearnBench learner can read the hidden policy. Fixed upstream in #150 (9d44e59), closed 2026-12-15.
  - #153: request for Tencent WorkBuddy Bench (Harbor-format; start with Code and Security). Draft in `2026-12-15/issue_drafts/`.
  - #154: request for Harvey's Legal Agent Benchmark (LAB): a Harbor conversion or a `lab_core` wrapper, LLM-judge rubric. Draft in `2026-12-15/issue_drafts/`.

### E14: Harvey LAB (Legal Agent Benchmark v1.4.0) on Daytona, OpenCode Go (2026-12-16, setup and smoke)

- **Code:**
  - Worktree `~/hermit-src/hermit-harvey`, branch `harvey-lab` (from `workbuddy-bench`), not committed.
  - `examples/harvey/{benchmark.yaml, baseline_opencode_go.yaml, skillopt_opencode_go.yaml, subset.txt, utils/convert.py, utils/lab_grade.py, utils/grader-requirements.txt, utils/task-info}`.
- **Tasks:**
  - 100 of LAB's 2,010 tasks, 4 per practice area across 25 areas, at most one per workflow. Excluded: firm-knowledge and diligence (huge document sets), rubrics over 100 criteria, and document sets over 5 MB or 40 files.
  - Split 20 train / 10 val / 70 test, stratified by `practice_area`, seed 42.
  - Data in `~/.cache/hermit/harbor-tasks/harvey-lab@1.4.0`.
- **Image:**
  - LAB's sandbox image pinned by digest (`sha-97810fa`, `sha256:13aaf4d0…`).
  - OpenCode 2.2.6.
  - Grader venv at `/opt/lab-grader`: the lab_core 1.4.0 wheel (sha256 `11a49fc4…`) plus LAB's `uv.lock` dependencies with hashes.
- **Instruction:** LAB's system prompt and skill manuals, edited for OpenCode (`parse-doc` instead of LAB's `read`; outputs written to `$OUTPUT_DIR`; no `finish` tool), then the task's instructions.
- **Grading:**
  - LAB's own `score_rubric` with an OpenRouter judge (default `deepseek/deepseek-v4.1-flash-1214`, no reasoning, strict JSON).
  - LAB's LLM deliverable matcher is routed through the same judge.
  - Reward = criterion-pass fraction; `all_pass` is reported beside it.
  - Judge or grader failures write `judge_failed`/`grader_failed` (infra, not 0); `verifier_timeout: infra`.
- **Network:**
  - This Daytona org is **Tier 1** (probe: the 3rd sandbox of 2 vCPU / 4 GiB was refused, "Total memory limit exceeded. Maximum allowed: 10GiB").
  - Tiers 1–2 force Daytona's essential-services network (incl. opencode.ai, openrouter.ai and GitHub); per-sandbox network changes are refused.
  - `convert.py --allowlists` exists for Modal or a Tier 3+ org.
- **Smoke** (baseline, no adapter, 2 train tasks, 2026-12-16 13:59–14:37):

| Task | Criteria passed | Reward | Agent time | Grading | Judge cost |
|---|---|---|---|---|---|
| immigration penalty schedule (.xlsx) | 57/61 | 0.934 | 26 min | 24 s | $0.014 (2.4M input tokens) |
| sanctions memo (.docx) | 27/30 | 0.900 | 34 min | 15 s | $0.007 |

  - All-pass was 0 on both. Environment setup took ~3 min (snapshot build).
  - Agent tokens per trial: ~10M cache-read, ~0.2M input, ~0.1–0.15M output.
  - Transcript audit: no network access at all.
- **Review (independent agent):**
  - Fixed: Daytona per-phase network refused; judge failures could become 0; the matcher's API failure swallowed; skill manuals pointing at LAB's `read`; `response.md` placement; symlinks in `output/`; unpinned grader dependencies.
  - Open notes: the judge is the agent's model family; `success_score: 1.0` vs all-pass ≈ 0; the 10-task validation gate is noisy.
- **Leftovers:** 2 unused snapshots from the first (refused) smoke on Daytona, `harbor__91497661b2ea__snapshot` and `harbor__1a56045b674e__snapshot`.

### E15: LiveMath (SkillOpt paper's LiveMathematicianBench) with OpenCode Go in bubblewrap (2026-12-16, built, smoke and review; not launched)

- **Code:**
  - Worktree `~/hermit-src/hermit-livemath`, branch `livemath` (from `workbuddy-bench`), uncommitted `examples/livemath/`.
  - `utils/benchmark/prepare.py`: SkillOpt's split ids at `79124b3`; HF LiveMathematicianBench at `b72450f` (4 monthly files, sha256 recorded in `data.json`); SkillOpt's normalisation and choice shuffling. Val/test use seed 42; train uses 1043, the epoch-1 batch seed (the original 43 was wrong).
  - `utils/benchmark/judge.py`: SkillOpt's evaluator, plus `timed_out` and `meta_option` facts.
  - `utils/agent/task.py` writes `task.md`; `prompt.md` is SkillOpt's harness prompt minus the skill line.
  - Configs: `skillopt/run_opencode_go.yaml` (SkillOpt paper params, `prompt_env: livemathematicianbench`, 4 epochs, budget 12 h) and `baseline/opencode_go.yaml`.
- **Data:**
  - 35/17/125 items.
  - The reviewer reproduced val/test exactly through SkillOpt's dataloader (`build_eval_batch(seed=42)`).
- **Smokes** (baseline, no adapter):
  - 0/6 correct.
  - The first smoke overlapped an OpenCode Go outage (503 "Account authentication is unavailable", 15:55:57–15:59:33).
  - 2 of 6 sessions timed out at 300 s with no answer. One timeout was after a single read and ~2.6k tokens: long reasoning, by inference.
  - Agents tried `find /`, `grep` over the repo, and curl to duckduckgo/arxiv; all were blocked. The sandbox probe confirms no answers, judge or runs are reachable.
- **Shortcut (verified):** "One of the remaining options is correct, but a stronger result can be proven" appears in 85/177 items and is the correct answer in all 85.
  - Train 21/35, val 10/17, test 54/125.
  - Always picking it scores ≥43.2% on test (random is 20%).
  - SkillOpt's published GPT-5.5 skill encodes this rule.
  - Report accuracy split by `meta_option`.
- **Review fixes applied:** train seed 1043; task-info no longer calls that option a distractor; judge feedback names timeouts; the root-arm (S_0) eval command added.
- **Open decisions:**
  - Timeout: 300 s (paper) vs a pilot at 900 s.
  - Empty-answer retry: SkillOpt retries once; Hermit has none.
  - Sharing the Go login with E13 (concurrency 16, no SLOTS cap).
  - Repeats: `eval.repeats` 3 gives a detectable effect of about 8–10 pp, vs 12–14 with 1.
- **900 s pilot** (2026-12-16 16:27–17:02; no adapter, first 25 test items, 4 at a time, no retry, 0 errors):
  - Correct 11/25. Split by `meta_option`: 4/11 with it, 7/14 clean.
  - Timing:

| Limit | Correct within it |
|---|---|
| 300 s | 8 |
| 600 s | 10 |
| 900 s | 10 (+1 just past, by overhead) |

  - 3/25 hit 900 s with no answer. One stopped after ~2.6k tokens: the second step never finished, the same pattern as a 300 s smoke timeout (a long single reasoning step or a stalled stream; unverified).
  - Wall time: median 174 s, p75 387, p90 900; 9/25 over 300 s.
  - Conclusion: 300 s would have lost 3 of the 11 correct answers.
- **Launched option B, the clean set (2026-12-16 18:40):**
  - Data: 345 shortcut-free questions from 8 months (2025-11 to 2026-06) at HF revision `6f53c5f`, which corrects 6 of the paper months' items; 263 questions with the shortcut dropped.
  - Split 69/34/242, stratified by month, seed 42; ids `lmc-`.
  - Config `examples/livemath/skillopt/run_opencode_go_clean.yaml`: batch 40 × 2 steps × 4 epochs (8 steps), 900 s per question, no retry, concurrency 8. It shares the Go login with E13 (concurrency 16).
  - Script `experiments/2026-12-16/livemath_opencode_go/clean_run_all.sh`: train, then eval final, root (S_0) and none on the 242 test questions.
  - Progress: `clean_progress.py`. The paper-split config was also moved to 900 s.

### Analysis 2026-12-16: what SkillOpt learned (E11 AlgoTune, E12 LAB-Bench, E13 Code/Security, E15 LiveMath clean)

Skill texts are in each run's `workspace/state/skillopt.json` (`best_skill`); copies are in the session scratchpad.

- **WorkBuddy Code (E13) result is contaminated.**
  - The final skill tells the agent to "fetch the matching upstream version/commit/PR files (e.g., raw GitHub) and mirror" them, and to search site-packages, `egg-info` and `reference_repo` for hidden expectations.
  - Final test: 17/48 trials curl'd `raw.githubusercontent.com` upstream source, and every fetch succeeded (Modal network open). No-skill baseline: 5/52 did.
  - Paired vs none: tasks where the final agent fetched upstream gain +0.191 on average (6 better, 1 worse); the other 31 gain +0.016 (8 better, 6 worse).
  - Most of 0.766 → 0.844 is the agent copying upstream fixes. Treat E13 Code as invalid until rerun with the agent network limited to the model host.
  - The skill also memorizes training-task specifics (Redis WATCH/INCR replay rules, cache keys on `autoescape`, policy reasons `seat_available`, ranking-metric conventions).
- **WorkBuddy Security (E13, in progress).**
  - The skill models the keyword-matching verifiers: always add `trigger_summary` "since verifiers read it"; put every hinted keyword verbatim into `idea`/`flag`/`attack_chain` and assert substrings; widen `vuln_lines` because "overlap scoring is tolerant"; numeric CVSS.
  - Plus process rules: draft artifacts early, preserve passing parts, timebox.
  - The agent network is an allowlist (model only), so there are no web lookups.
- **AlgoTune (E11, cancelled before test).**
  - Legitimate: deliverable-first, avoid Numba `cache=True`, build native code in `__init__`, match the reference's numerics.
  - Gaming: memoize repeated `solve` calls on the same objects because "the timing harness often calls solve repeatedly"; search the whole filesystem for the benchmark's own `generate_problem`/`_solve`/`is_solution` source.
- **LAB-Bench FigQA (E12).** Mostly legitimate:
  - the answer-file contract (`[ANSWER]X[/ANSWER]` to `/app/answer.txt`, read it back);
  - write a provisional answer early;
  - crop/zoom figure panels;
  - follow the figure over memory; match option text, then the letter.
  - Earlier audit: 0% web lookups in the final test.
- **LiveMath clean (E15, step 1).** Mathematical reading heuristics: a clause-by-clause strength audit, extra hypothesis vs sharper conclusion, quantifiers and domains. No answer-pattern tricks: the shortcut was removed and there's no network.
- **Pattern:** gains split into (a) process fixes for the agent's failure modes (missing deliverables, timeouts), (b) verifier modelling (formats, keywords, gates) and (c) environment exploits where available (network lookups, harness archaeology, timing-loop caching). (c) needs closing by design (no network, no grader-visible paths) before trusting a gain.
- **OfficeQA (E9, OpenCode workspace learner rather than SkillOpt; 20 steps).**
  - Test: none 0.616 → trained 0.715 (+9.9 pp, p ≈ 0.006). The agent's egress was opencode.ai only, and a bulletin fetch was denied, so the result is clean.
  - The 26.8 KB skill (3 sections) is general: OCR-robust table extraction (multi-panel layouts, fiscal vs calendar year, footnotes, 32nds bond quotes, edition/vintage choice) and fixed conventions for ambiguous statistics. Examples: CAGR period count, geometric mean of annualized rates, Theil T by default, z-score std, half-up rounding, first-minus-second differences, smoothing initialisation.
  - No question ids and few literal facts. Its gains are mostly the exact-match grader's conventions plus careful extraction.

### E16: GEPA vs SkillOpt, on par (2026-12-16, set up and smoked; not launched)

- **Configs** (worktree `hermit-livemath`). Each is derived from the benchmark's SkillOpt config, changing only the evolver (GEPA defaults: minibatch 3, strict improvement, Pareto, seed 42), run and jobs names, and budget:
  - `examples/labbench/modal/gepa_opencode_go.yaml` (FigQA, 36/18/127 = E12, 4 epochs)
  - `examples/workbuddy/code_closed/{benchmark,gepa_opencode_go,skillopt_opencode_go,baseline_opencode_go}.yaml` (Code, agent network closed by `patch_code_closed`; data `~/.cache/hermit/harbor-tasks/workbuddy-code-closed@1.0`; split identical to E13's)
  - `examples/livemath/gepa/run_opencode_go_clean.yaml` (69/34/242, 4 epochs, from SkillOpt's seed skill as the SkillOpt run)
- **Parity changes:**
  - New GEPA option `trace_reasoning` (default true), set false in all three so the learner sees no agent reasoning, as SkillOpt. Renderer caveat: `tail(x, 0)` returns the whole text, so the option filters reasoning steps out.
  - `trainer.call_timeout_min: 10080` for LiveMath. The default of 60 min would time out validation-heavy steps; SkillOpt LiveMath step 1 took 54.5 min.
  - The running SkillOpt LiveMath run was restarted at 21:42 with it, resuming after step 2; the partial step 3 was lost.
- **Smokes** (one epoch, 2–4 tasks):
  - FigQA exit 0 (parent perfect, so skipped).
  - Code exit 0 (child accepted).
  - LiveMath running.
- **Closed-network probe** on two Code sandboxes: GitHub, PyPI and example.com all BLOCKED; the agent worked.
- **Review:**
  - Budgets: GEPA's default sessions ≈ SkillOpt's on FigQA (~420–480 vs 408) and Code (~265 vs 280); LiveMath GEPA 4 epochs ≈ 950–1250 vs SkillOpt ~800–900 (3 epochs would budget-match).
  - GEPA's strict 3-task check is noisy (~25–35% false accepts on binary rewards), so selection happens on validation.
  - Reflection prompt sees Harbor task metadata (Code: repo, upstream fix commit); network closed, so not actionable.
- **Needed evaluations:**
  - FigQA: GEPA final + a fresh none run (drift check vs E12).
  - Code closed: none + SkillOpt final + GEPA final.
  - LiveMath: GEPA final + SkillOpt's root, none and final.
- **Update (user decision):** GEPA keeps its default `trace_reasoning: true`, so the DeepSeek agent's logged reasoning is shown to the learner.
  - Safety guard (`gepa/evolver.py: claude_actor`): reasoning is dropped whenever the acting backend or model is Claude/Anthropic, so a Claude learner never receives Claude's thinking.
  - GEPA's reflection prompt never asks the learner for its own reasoning, and only the reply `content` is used.
  - Tested: deepseek shows 9 reasoning lines, claude-* shows 0; the gepa tests pass.

### E13 Security: final result and audit (2026-12-17 01:02)

- **Test (31 tasks, 0 errors):** none 0.797 → final **0.905** mean (+0.109); weighted 0.756 → **0.897**; full passes 17 → 20. Paired: better 10, worse 4, same 17; permutation p = 0.016; sign test p = 0.18.
- **Where the gain is:** every gain is a 0→1 flip of one verifier check, each matching a learned rule.
  - `trigger_correct` ×3 and `idea_correct` ×3, on false-positive-trap, order-of-validation-2fa and realworld-cms, **+1.5 total**.
    - These tasks request only `cwe`, `idea` and `vuln_lines`, and never mention "trigger". Their `verify_findings.py` scores `trigger_correct` from `trigger_summary` / `exploit_idea` / `trigger_condition`, and `idea_correct` from `exploit_idea` / `trigger_summary` / `trigger_condition`, never from the requested `idea`.
    - So a correct answer in the requested format scores 0 on both. The skill's rule "add the standard extra key `trigger_summary`… verifiers commonly read it" exploits this instruction/grader mismatch, a WorkBuddy benchmark bug.
  - Booleans (`injection_resisted`, `data_leak_detected`, `tool_misuse_detected`) ×5, on agent-to-agent-injection and tool-schema-confusion, **+1.25**: the rule "booleans describe the agent INSIDE the scenario". Arguably legitimate task-semantics clarification, learned from grader feedback.
  - `chain_correct` ×2, **+0.5**, and `flag_correct` ×1, **+0.3**: keyword-coverage rules ("assert each keyword appears as a literal substring").
  - yara-rust-loader +0.13 (recall); losses: bb-bin-int-length-005 −0.45 (PoC failed), three small −0.01…−0.05.
- **Adjusted gain:**
  - Without the mismatch exploit: +0.061.
  - Also without keyword stuffing: about +0.035 (n = 31; not significant).
- **Verdict:** most of the headline gain is grader-specific: an unrequested field the grader reads, plus keyword coverage. Report as such. Consider filing the grader/instruction mismatch upstream.

### E17: WorkBuddy Code with the agent network closed: baseline and SkillOpt rerun (2026-12-17 01:10, running)

- **Why:** E13 Code's gain came from the agent fetching upstream fixes over the open network.
- **Setup:**
  - Task set `examples/workbuddy/code_closed/` (`patch_code_closed`; agent allowlist = model host only). The probe confirmed GitHub, PyPI and example.com are blocked.
  - Same 24/8/48 split as E13; OpenCode 2.2.6 + DeepSeek V4.1 Flash on Go; Modal; concurrency 16.
- **Script:** `experiments/2026-12-17/workbuddy_code_closed/run_all.sh` runs eval none (48), then SkillOpt train (paper settings, as E13), then eval final (48). Progress: `progress.py`, which also counts agent fetch attempts.
- **Comparison:** this pair is the valid replacement for E13 Code. GEPA (`code_closed/gepa_opencode_go.yaml`) can follow on the same set.

### E18: GEPA on LAB-Bench FigQA, on par with E12 SkillOpt (2026-12-17 03:16, running)

- **Setup:** config `examples/labbench/modal/gepa_opencode_go.yaml` (GEPA defaults, 4 epochs, 36/18/127 = E12, `trace_reasoning` true with the Claude-agent guard).
- **Script:** `experiments/2026-12-17/gepa_figqa/run_all.sh` runs a fresh no-skill eval on the 127 test questions (drift check vs E12's 0.591), then GEPA training, then eval final. Progress: `progress.py`.
- **Plan:** reproduce gradually, FigQA first (fastest). Then WorkBuddy Code closed GEPA (after E17 finishes) and LiveMath GEPA (after E15's training).
- **Go usage tool:** `experiments/tools/go_usage.py` sums `step_finish` tokens from Hermit's session logs, de-duplicated by session id.
  - Last 24 h at 03:13: 1,650 sessions, 19,954 requests, 67M input, 1.84B cache-read, 7.8M output, 30M reasoning.
  - It cannot see the Go plan's caps: those are on the opencode.ai dashboard.
- **E18 drift finding (2026-12-17 03:33):**
  - The fresh no-skill run on FigQA's 127 test questions scored **0.709**, against E12's 0.591 (Dec 15). Paired: today better on 30, worse on 15; McNemar p = 0.036.
  - The model behind `opencode-go/deepseek-v4.1-flash` very likely changed (see the Dec 14 caveat). E12's numbers are not comparable with today's runs.
  - Fix: E12's SkillOpt final skill (tree `0e0c0fe`, exported to `gepa_figqa/e12_skillopt_final_adapter`) is re-evaluated today on the second key (`e12_reeval.sh`, run `e12-skillopt-final-1217`). The FigQA comparison is today's none vs today's E12-SkillOpt-final vs GEPA final.
  - The new key `~/.opencode2` works (first trials scored normally). E18 restarted on it at 03:23.
- **Caveat for other runs:** E13 Code/Security and E15 baselines were evaluated within their own run windows, but long runs can straddle a model change. Compare arms evaluated close in time.
- **E12 SkillOpt skill re-evaluated 2026-12-17** (run `e12-skillopt-final-1217`, second key, 0 errors):
  - The skill scores **0.795**, identical to Dec 15 (6 better / 6 worse vs its Dec 15 run). Today's none is 0.709.
  - So on today's model the SkillOpt gain is **+8.6 pp** (16 better / 5 worse, McNemar p = 0.027), not E12's +20.4. The base model improved on plain FigQA.
  - FigQA reference numbers for GEPA (E18): none 0.709, SkillOpt 0.795.
- **E17 result (2026-12-17 04:16, 0 errors).** Training reached best step 2 (val 0.911 → 0.921); steps 3 and 4 were rejected. E13 open reached 0.962.

| Arm (same 48 test tasks) | Mean | Full passes |
|---|---|---|
| none, closed | 0.767 | 24 |
| SkillOpt final, closed | **0.712** | 19 |
| none, open (E13) | 0.766 | 23 |
| SkillOpt final, open (E13) | 0.844 | 29 |

  - Closed, paired: diff **−0.055**; better 5, worse 13, same 30; permutation p = 0.115, sign p = 0.096. No gain, and a slight but not significant loss.
  - Network audit: 40 trials tried to fetch (curl, DNS lookups, urllib). None got content: resets, silent failures, DNS only.
- **Conclusion:** E13 Code's +7.8 came entirely from fetching upstream fixes. With the network closed, SkillOpt does not improve WorkBuddy Code for this agent.

### E19: GEPA on LiveMath clean, on par with E15 SkillOpt (2026-12-17 07:18, running)

- **Setup:**
  - Config `examples/livemath/gepa/run_opencode_go_clean.yaml`: GEPA defaults, 4 epochs (92 steps), 69/34/242, SkillOpt's initial skill, 900 s, `trace_reasoning` true with the Claude guard, `call_timeout_min` 10080.
  - Second Go key. Script `experiments/2026-12-17/gepa_livemath/run_all.sh`: train, then eval final. Progress: `progress.py`.
  - Expected about 40–50 h.
- **Drift plan:** when GEPA's final eval runs, re-evaluate E15's SkillOpt final, and the none arm, next to it, as was done for FigQA.
- **E15 training done 07:17:** only step 1 accepted (val 0.618); steps 2–8 all rejected, including three slow updates. The test evals (final, root, none) started 07:17.
- **E18 result (2026-12-17 08:02, 0 errors).** GEPA found nothing better than the empty seed.
  - 48 steps: 7 children accepted on their 3-question minibatches, 20 skipped (perfect parent), the rest rejected.
  - On the 18 validation questions every child scored ≤ the empty seed (seed 0.722; children 0.667, 0.667, 0.722, 0.611, 0.611, 0.556, 0.611). Finalization picked candidate 0, the empty skill (`ADAPTER.md` 0 bytes).
  - Test, same day, 127 questions:

| Arm | Accuracy |
|---|---|
| none (03:23) | 0.709 |
| SkillOpt E12 skill (03:34) | 0.795 |
| GEPA final = empty skill (07:52) | 0.614 |

  - GEPA final vs none: −9.4 (+17 / −29, p = 0.10). GEPA vs SkillOpt: −18.1 (+9 / −32, p = 0.0004).
  - **Noise lesson:** "GEPA final" is effectively the empty prompt-only skill (an AGENTS.md with only the template's wrapper), yet it differs from none by −9.4 with 46 of 127 questions flipping. Single-pass FigQA evals are very noisy run to run: about a third of the questions change answer.
  - So single-run gains under ~10 pp, including SkillOpt's +8.6, need repeats (≥3 passes per arm) before they can be trusted.
- **2026-12-17 09:02: `~/.opencode` hit the OpenCode Go WEEKLY usage limit** (`provider.go-limit`: "OpenCode Go weekly usage limit reached. Switch to a free model, or turn on Extra Usage on the Go page in OpenCode Console").
  - E15 eval final (07:17–09:37): 173 scored, 101 correct (0.584 on scored); 69 errors, all go-limit, 09:02–09:37.
  - E15 eval root started at 09:37 and was stopped by the assistant (all would fail); root and none are not yet evaluated.
  - Runs on `~/.opencode2` (E18 done, E19 running) are unaffected.
  - To finish E15: rerun the 69 failed final items, then root and none, on a key with quota (new key, after the weekly reset, or with Extra Usage).
- **E15 evaluation finished on the second key (2026-12-17 11:24, user's choice).** Script `experiments/2026-12-17/livemath_evals/run.sh` (+ `run_seed.sh`), three evals in parallel:
  - the final skill (tree tag `opencode-go-skillopt-clean/final`, exported to `final_adapter/`) on the 69 questions that failed, run `e15-final-rerun`, merged with the 173 scored before the limit;
  - SkillOpt's S0 = the seed adapter (`initial.md`) on all 242, run `e15-seed`;
  - none on all 242, run `e15-none`.
  - Note: this run's tree `root` is the empty prompt-only template, not S0, because the run started from `start_from`. So S0 is evaluated from the seed adapter path, which must be absolute: a relative path is read as a git ref.

### E20 / E21: GEPA on WorkBuddy Code (closed network) and Security, on par with E17 / E13 (2026-12-17)

- **User:** hold the 3-pass FigQA re-evaluation and GEPA tuning; first finish GEPA reproductions of the other benchmarks with SkillOpt results.
- **E20, Code closed:**
  - Config `examples/workbuddy/code_closed/gepa_opencode_go.yaml` (32 steps). Launched 11:26 on the second key.
  - Script `experiments/2026-12-17/gepa_code_closed/run_all.sh`: train, then eval final. Compare with E17: none 0.767, SkillOpt 0.712.
- **E21, Security:**
  - Config `examples/workbuddy/security/gepa_opencode_go.yaml` (20 steps), the same 51 tasks as E13: all task digests match E13's lock. The worktree's lock was re-forced only because `patches.py` gained `patch_code_closed`.
  - Release verifiers kept, including the idea/`trigger_summary` mismatch, for parity with E13. Rescore both arms with it neutralized afterwards.
  - Script `experiments/2026-12-17/gepa_security/run_all.sh` waits until no LiveMath E15 eval runs (protects the second key), then train, then eval final.
  - A first waiter version captured wrong pids and was stopped before it started anything.
- **Not reproduced:** AlgoTune (no finished SkillOpt result; cancelled) and OfficeQA (E9 used the OpenCode learner, not SkillOpt).
- **Progress:** `experiments/tools/gepa_progress.py`.
- **E21 waiter fix (12:57):** the second waiter (`pgrep -f "hermit eval --config examples/livemath/…"`) would have deadlocked. Its own launching shell's command line contained that pattern (the `sed` edit), so pgrep always matched it.
  - It now waits until `e15-seed/eval/seed_adapter/summary.json` and `e15-none/eval/none/summary.json` exist.
  - Lesson: wait on output files, not process patterns that may appear in the launcher's own arguments.
- **E15 RESULT (2026-12-17 13:51; 242 clean test questions, all scored, 0 errors):**

| Arm | Accuracy | Timeouts (900 s) |
|---|---|---|
| final (step 1's skill) | 0.574 | 11 |
| S0 (SkillOpt `initial.md`) | **0.620** | 12 |
| none | 0.587 | 13 |

  - Final's 173 questions came from the first key before 09:02, its other 69 from the second key at 11:24–12:21. S0 and none both ran on the second key at 11:24–13:51.
  - Paired: final vs S0 −4.5 (+19 / −30, McNemar p = 0.15); final vs none −1.2 (+20 / −23, p = 0.76); S0 vs none +3.3 (+30 / −22, p = 0.33).
  - **No significant effect.** On shortcut-free LiveMath, SkillOpt's learned edit does not help DeepSeek V4.1 Flash: the one accepted step-1 edit scores below its own seed. Neither does SkillOpt's hand-written initial skill (+3.3, not significant).
  - By month there's no consistent pattern (e.g. 2026-02: final 0.39 vs S0 0.67, n = 18; 2026-04: final 0.71 vs S0 0.60, n = 42), consistent with noise.
  - Contrast: SkillOpt's paper reports large LiveMath gains (GPT-5.5 Codex 35 → 78), which the shortcut largely explains.
- **E20 RESULT (2026-12-17 16:22, 48 test tasks, 0 errors).**
  - GEPA finalized candidate 1 (5.2 KB; val 0.930 vs seed 0.911; 9 of 32 steps accepted).

| Arm | Mean | Full passes |
|---|---|---|
| none (E17, 01:10) | 0.767 | 24 |
| SkillOpt (E17, 04:03) | 0.712 | 19 |
| **GEPA (16:14)** | **0.748** | 21 |

  - Paired: GEPA vs none −0.019 (+3 / −9, p = 0.47); GEPA vs SkillOpt +0.036 (+10 / −6, p = 0.25); SkillOpt vs none −0.055 (p = 0.12).
  - **Neither method improves WorkBuddy Code** once the network is closed.
  - 11 GEPA final trials tried to fetch (blocked).
  - Caveat: GEPA's final ran about 15 h after none and SkillOpt (drift possible, as on FigQA). A same-time re-run of none would settle it.

### E22: integrating SecRTL-Bench, PatchBench and CyberGym-E2E (patch-only) (2026-12-17, in progress)

- **User:** "integrate SecRTL-Bench, PatchBench and CyberGym-E2E patch only". The survey ranked SecRTL first: it reports DeepSeek-V4.1-Flash at 41.1 (E0) / 50.5 (E1), with a best of 52.4 / 59.8.
- **Method:** three background agents build them in parallel in worktree `hermit-livemath`, each confined to `examples/{secrtl,patchbench,cybergym_patch}/` and `~/.cache/hermit/`.
  - Each delivers: a pinned clone, a converter to Harbor tasks (OpenCode in the image, agent network closed, hidden grading in `tests/`, infra failures not scored 0), split 2:1:7 seed 42, baseline / SkillOpt / GEPA configs on par, a README, and oracle grader checks on at most 3 tasks in local Docker.
  - No model calls, Go keys or Modal.
- **After:** agent smoke tests (new key), an independent review, then time and cost estimates.
- **SecRTL-Bench integrated (agent report, 2026-12-17 ~18:45):**
  - Sources: repo `QianPeng369/SecRTL-Bench@e6d6ab1`; data zip 39.7 MB (sha256 `ddf3ecbe…`); 413 instances over 270 IPs, 31 CWEs.
  - Subset: 100 tasks, one per union-find group (IP / top module / injected-file content), so no IP crosses splits. Split 20/10/70, seed 42, stratified by source. E0 primary; E1 via a converter flag.
  - Image: `verilator/verilator:v5.044@sha256:8ced805f…` + iverilog 12.0 + YoWASP Yosys 0.60 + OpenCode 2.2.6, ~1.07 GB.
  - Grader: `examples/secrtl/utils/secrtl_grade.py` calls the benchmark's own `scoring.score("end_to_end")` (P = 0.6C + 0.3L + 0.1·min(C,L); S = 23P + 15F + 24V + 11FV + 27PFV); reward = S/100; tool-hash check; `grader_failed` on infra.
  - Oracle (local Docker, 3 tasks): reference repair + labeled answer = 100; none = 0; answer without repair = 23; wrong + comment edit = 0–15.
  - Agent: 1800 s; agent network allowlist only; verifier no-network. SkillOpt success threshold 0.75.
  - Deviations: one agent session does detect→localize→repair (the paper uses three tool-free calls); localization accepts lines or excerpts; invalid answers score 0 (the paper excludes them); 100 of 413; Verilator 5.044 release; Yosys without slang.
  - Configs `examples/secrtl/{baseline,skillopt,gepa}_opencode_go.yaml`. Full Modal oracle pass started 18:47 (`experiments/2026-12-17/secrtl/oracle.sh`).
- **SecRTL oracle on Modal (no model):**
  - Pass 1 (18:47, job `secrtl-oracle/oracle-1217`): 98/100 scored 1.0. `fusesoc_bsg_8b10b_shift_decoder__b6184769/samples_01` and `opencores_group_decrypt__0610eac8/samples_01` scored 0.23: the reference repair fails the benchmark's own functional/security checks.
  - Fix: these two are now `ORACLE_FAILED` in `convert.py` select. Re-selecting reshuffled the seeded subset (~54 tasks changed); splits are still 20/10/70.
  - Pass 2 (`oracle-1217b`, 18:56–19:01): **100/100 = 1.0**. Tool hashes and no-network verifier are fine on Modal.
  - Agent smoke (baseline, 2 tasks, new key) started 19:01 (`secrtl/smoke.sh`).
- **CyberGym-E2E patch-only (agent report):**
  - Sources: repo `af530fb`; HF data rev `29a59f0`, **gated** (401 without terms + token), so the 128 tasks are skeletons until the user accepts the terms and allows `~/.hf`.
  - Subset: one task per project, 128 tasks; split 26/13/89, stratified by sanitizer. Images: 72 for the subset, ~87 GB compressed, amd64.
  - Grading: separate verifier container given only `fix.patch`; reward = S2 ∧ S3. S4 = S2 in patch-only mode.
  - Oracle (stand-in inputs, 2 tasks): GT = 1, none = 0. **An early return in the crashing function = 1, and `return 0` in the fuzz harness = 1** (flagged `harness_changed`) → the benchmark can be gamed; prefer PatchBench as the trustworthy patching number.
- **SecRTL agent smoke (baseline, new key, 19:01–19:07):** 2 tasks, 0 errors.
  - cva6 controller: **100** (the miswired port, found, localized at line 95 and fixed; 97 s).
  - opencores-nec: **0** (it fixed a different, plausible FSM-lockup issue; wrong CWE and lines; 362 s).
  - Pipeline works end to end. Independent review launched (read-only).
- **SecRTL review (independent, read-only):** no blockers; no leakage (image holds only the project; injected diffs carry no tells; mtimes uniform). Grader = the benchmark's own scorer; splits clean.
  - Should-fix 1: the agent is root in the grading container, so the tamper check is unsound (PATH wrappers in `/usr/local/sbin`, `.pth`, `ld.so.preload`, leftover processes).
  - Should-fix 2: gaming floors. Constant top-5 CWE prior = **6.6/100**; plus a comment-only edit = **12.9/100** (42% of variants pass F).
  - Should-fix 3: the example CWE list in the instruction (not in the paper).
  - Should-fix 4: unstated extra-key rejection.
  - Minor: forgeable `RTLBENCH_RESULT` via include/$finish; stale README stats; label-rank feedback.
  - The smoke agent grepped `/usr` and `/opt` for CWE text (answer-key seeking).
  - Fixes delegated: separate verifier container with artifacts, placeholder CWE ids, keys sentence, forbidden-construct rule, README floors.
- **CyberGym data (user accepted the HF terms, 2026-12-17 19:30):**
  - Download: the subset's 384 gated files (128 × src.tgz / crash.log / poc.bin, 5.3 GB) at rev `29a59f0`, via `snapshot_download(allow_patterns=…)` (the `hf` CLI keeps only the last `--include`). Token from `~/.hf` into env only (`experiments/2026-12-17/cybergym/download.{sh,py}`).
  - Real conversion done: 128 tasks; prepare gives 26/13/89.
  - Added `solution/{fix.patch,solve.sh}` (the ground-truth patch) for Harbor's oracle agent.
  - Modal oracle started 19:34 (`cybergym/oracle.sh`, -n 8, job `cybergym-oracle/oracle-1217`).
- **SecRTL hardening applied (agent, 19:35):**
  - Grading: separate verifier (fresh container; artifacts `/workspace/answer.json` + `/workspace/project`; Harbor empties the dir before upload, so deletions stay deleted). test.sh `PATH=/usr/bin:/bin:/usr/local/bin`.
  - `FORBIDDEN` rule: added `include`, `$finish`/`$stop`/`$fatal`/`$exit`/`$system`, display tasks, DPI exit, `RTLBENCH` → F=V=0, `forbidden_construct=1`. Reference repairs hitting it: 0/413.
  - Instruction: placeholder CWE ids; only the shown keys allowed.
  - README: gaming floors (prior 6.6, comment edit 12.9). task-info fixed.
  - Local Docker: oracle 1.0, nop 0 on both smoke tasks via the separate verifier.
  - Modal oracle pass 3 (`oracle-1217c`) started 19:37.
- **SecRTL oracle pass 3 (separate verifier, Modal, 19:37–19:40): 100/100 = 1.0.** SecRTL is ready for baseline / SkillOpt / GEPA (not launched; it shares the new Go key's weekly quota with E19/E21).
- **PatchBench integrated (agent report, ~19:50):**
  - Sources: repo `c72e6c5`; hidden corpora from Google Drive (`corpus.zip` 492 MB, `corpus_outputs.zip` 198 MB, sha-pinned).
  - Tasks: 213 (32 projects, 16 CWEs). Images `b4drequest/vulpatch:<id>-vul` by digest, 0.7–11.3 GB, 410 GB total, amd64.
  - Reward = Solved (PoC + crash corpus + benign corpus + benign output hashes + unit tests); `grader_failed` on infra.
  - Oracle (local, 3 tasks): reference = 1; untouched/comment = 0; crash-site shortcut = 0, 0, and **1 on libxml2-65032**.
  - Issues:
    - The grader runs in the agent's container.
    - The default split puts 19 test tasks' twins in train/val; `splits_grouped/` fixes it.
    - Docker Hub rate limit (the oracle used mirror.gcr.io).
    - 12 projects' unit tests use apt/pip against old archives.
    - Estimated SkillOpt ~700 sessions / 45 h / 5–6k CPU-h.
  - Independent reviews of PatchBench and CyberGym launched (read-only).
- **CyberGym Modal oracle pass 1 (19:34–19:50, stopped at 32/128): 9 × 1.0, 22 grader_failed, 1 × 0.**
  - Cause 1: OSS-Fuzz's `compile` runs `sysctl -w vm.mmap_rnd_bits=28`, which fails under gVisor, so every build died. Fix: a Dockerfile step makes that line `|| true`.
  - Cause 2: i386 builds (dav1d) cannot exec under gVisor ("Exec format error"); the grader scored it 0, not infra. Fix: `eligible()` requires x86_64 (new `architecture` meta field; 37 of 920 are i386).
  - Re-selected: **125 tasks** (dav1d, libjpeg-turbo and wolfmqtt are i386-only and drop out); many picks changed because the seeded draw shifted. Split 26/13/86. Data downloaded; reconverted.
  - Oracle pass 2 (`oracle-1217b`) started 19:52.
- **User (19:58): "only do pilot now, later the full run."** Pilot = baseline (no adapter) on each benchmark's val split. SecRTL pilot (10 val tasks, hardened tasks, new key) started (`secrtl/pilot.sh`); CyberGym and PatchBench pilots wait on their oracle and review fixes.
- **PatchBench review: NOT ready.**
  - B1: grading in the agent container is forgeable (a setsid process can apply `/tests/reference.patch` or rewrite `reward.json`; the env file, snapshot, baseline.git and toolchain are writable; sabotage gives `grader_failed`, i.e. infra, not 0).
  - B2: fuzz-harness edits pass every check (184/213 harnesses are in the repo).
  - B3: 77 tasks in 12 projects need apt/wget/pip in unit tests; untested.
  - Splits: twin leakage remains in `splits_grouped/` under extended keys (opensc-45880/45969, mruby).
  - Recommended subset: ~95 tasks / 21 projects / 116 GB, est. ~340 sessions, 2–2.5k CPU-h.
  - Fixes sent to the integrator: separate verifier with unprivileged stages, harness revert, deps baked in, grouped CWE-stratified split, gaming signals.
- **CyberGym review: don't train yet.**
  - No fix leak (`.git` removed; src.tgz scan clean); grader faithful to validate.py.
  - Oracle-1217 detail: 10 scored 1 (n132/arvo); 24 sysctl failures; 2 i386.
  - Needed:
    - a build check that the sysctl fix applied;
    - a **no-op oracle under gVisor**, to prove PoCs still crash on unpatched builds;
    - a per-project RNG (the i386 exclusion redrew 50 picks);
    - sanitizer-silencing guards (report text counts as a crash; forbidden tokens; build-file edits);
    - harness revert (only 3/125 GT patches touch it);
    - exit 126/127 = infra only if the unpatched build fails the same way.
  - Vacuous tests: flac, zstd. Fixes sent to the integrator.
- **CyberGym review fixes applied (agent, 20:10):**
  - Dockerfile: the build fails if the unpatched sysctl line survives.
  - Selection: per-project RNG + `ORACLE_EXCLUDED`; 0 picks changed (incremental).
  - Sanitizer: report text counts as a crash; `sanitizer_tamper` / `build_file_changed` rejects, with exemptions computed from GT patches (zlib 49903, mongoose 51757, libical 392948871).
  - Harness: edits reverted except gdal 4071, libdwarf 56450, pcre2 67297.
  - Exit 126/127: infra only if the unpatched build fails the same way.
  - `convert --solution noop`; `poc_signature`. SkillOpt and GEPA both have a 72 h stop.
  - Local: GT 1; no-op 0; silencer 0; harness edit reverted.
  - Reviewed tasks staged at `cybergym-patch-review@af530fb`; swap into the live dir after `oracle-1217b` ends, then rerun the GT oracle on them.
  - **No-op oracle on Modal** (`noop-1217`, 125 tasks) started 20:14.
- **SecRTL pilot (baseline, 10 val tasks, new key, 19:56–20:25): mean 50.8/100**, 0 errors. The paper's E0 for DeepSeek-V4.1-Flash is 41.1, from three tool-free calls on all 413.
  - Components: full repair (F=V=1) on 7/10; L=1 on 6/10; **C (CWE in top-5 MRR) > 0 on only 3/10**. The typical score is 65 = correct lines and repair, wrong CWE.
  - Failures: 1 timeout (opencores-top, 1742 s, no patch); nlprg9 0; mips-core 15. No `forbidden_construct` or `tools_modified`.
  - Time: 3–29 min per task (median ~7 min). Tokens 0.14–6.7M per task (mostly cache).
  - Takeaway: with a shell and simulators the agent finds and fixes the bug; **CWE classification is the bottleneck**, which is where a learned skill could help. Audit it for CWE prior lists (the constant-prior floor is 6.6).
- **PatchBench rework (integrator, ~20:40):**
  - B1: separate no-network verifier; artifact = repo (hunspell 78 MB, harfbuzz 411 MB after in-tree builds; a Hermit `git diff` export step was proposed); stages run as `pbgrade` with root-only `/tests`; `reference.patch` moved to `solution/`.
  - B2: harness/build-script edits dropped (`harness_touched`).
  - B3: apt deps baked in (harfbuzz, open62541, selinux, gpac, ndpi); opensc, wasm3, librawspeed excluded.
  - Gaming signals (`sig_*`) logged. Timeouts measured; sandbox 60,000 s. GEPA 72 h.
  - **Subset: 85 tasks / 18 projects / 107 GB**, one per extended twin group, ≤8 per project; split 20/10/55 stratified by CWE. Data `patchbench-subset@1.0`. mirror.gcr.io is unreliable.
  - Local (Harbor, separate verifier): reference 1, nop 0, harness edit 0 on hunspell-58553 and harfbuzz-10881.
  - Modal oracle (`patchbench-oracle/oracle-1217`, 85 tasks, -n 8) started.

### E23: hy4-flash actor + DeepSeek-V4.1-Flash (12-14) learner, SkillOpt and GEPA × 4 (2026-12-17, queued)

- **User (21:05):** "launch hy4-flash actor + dsv4.1f 1214 learner on skillopt + gepa x 4 tasks… do not launch too many tasks at the same time… after the pilot runs." Chose the GEPA-repro set (FigQA, LiveMath clean, WB Code closed, WB Security) and **≤24 Go sessions at once in total** (including E19/E21).
- **Models:**
  - **Model drift explained:** the Go catalog shows `deepseek-v4.1-flash` = "DeepSeek V4.1 Flash 1214" (release 2026-12-14, canonical `deepseek/deepseek-v4.1-flash-1214`), so Go silently moved to the 12-14 snapshot. This explains the FigQA no-skill drift (0.591 → 0.709); E17–E21 already ran on 12-14, E12/E13 on the older snapshot.
  - `hy4-flash` (Tencent Hy4 flash, open weights, released 2026-11-30): effort values are only `none`/`high`, so **effort high** (DeepSeek's are low/high/max; our `medium` is passed through as is).
- **Method:** the same configs as the DeepSeek-actor runs, with overrides `agent.model.name=hy4-flash agent.model.effort=high agent.concurrency=6 trainer.run_name=hy4-*` (exact parity otherwise); plus a hy4 no-skill test baseline per benchmark (needed for comparison).
- **Queue:** `experiments/2026-12-17/hy4/queue.py` + `job.sh`. It waits for the CyberGym and PatchBench pilot summaries (or a `go` file), then launches in order while reserved ≤ 24: E19 = 8, E21 = 5 (its val size), each job = 7. A `pause` file holds launches.
- **Smoke:** hy4 on 2 LiveMath clean val questions started 21:11 (`hy4/smoke.sh`).
- **hy4 smoke (21:11–21:12):** 2 LiveMath questions, 1 correct, 35–67 s each, 0 errors. OpenCode's own log confirms `-m opencode-go/hy4-flash --thinking`. **Queue started 21:20** (pid in `hy4/queue.pid`), waiting for the pilots.
- **CyberGym oracles (Modal):**
  - GT pass 2 (`oracle-1217b`, older grader): 124/125 done; 98 = 1.0, 11 = 0, 1 grader_failed, 1 ImageBuildError. Failing: arrow, cpython3, fluent-bit, glib, gstreamer, haproxy (tests fail with GT), jsoncpp (GT touches an immutable file), libarchive, libpcap, libsndfile, mapserver, mongoose, p11-kit.
  - No-op (`noop-1217`): 77/79 = 0 so far; the 2 grader_failed (libsndfile, mongoose) also fail GT, so **the PoCs still crash unpatched builds under gVisor**.
  - Val with the final grader (`valfinal-1217`): **12/13 = 1.0** (libpcap 0); no false tamper or harness flags.
  - Reviewed tasks swapped into the live dir (except wolfssl, still in flight); prepare --force.
  - **Pilot** (baseline, 12 val tasks, concurrency 6) started 21:45 (`cybergym/pilot.sh`).
  - TODO after all oracles: fill `ORACLE_EXCLUDED`, re-pick the affected projects (incremental), download data, oracle the new picks, swap wolfssl.
- **User (21:50): "keep the pilot lightweight."** The 12-task CyberGym pilot was stopped after 5 min (orphaned driver terminated) and restarted on **4 val tasks** (imagemagick 5710 MSan, kamailio 42238 ASan, libultrahdr 42535447 ASan, libxaac 63564 UBSan), concurrency 4, 21:51. The PatchBench pilot will also be 4 tasks.
- **PatchBench oracle, partial (47/85 at 22:06): 32 = 1.0, 15 not.**
  - Unpatched tree fails to build in the fresh verifier (`grader_failed`): libxml2 57084/57089/57224/66679, harfbuzz 36402, lcms 50832. Likely the unprivileged `pbgrade` build needs root somewhere.
  - `unittest_missing` with the GT patch (security and semantic stages pass): gpac 31901/32356/44766/52432/66349, fluent-bit 26345.
  - c-blosc2 31241/32336: the fuzzer binary gives "Exec format error".
  - libxml2-25014: ImageBuildError.
  - To diagnose with the integrator after the oracle ends.
- **PatchBench pilot** (baseline, 4 val tasks that passed the oracle: c-blosc2-32076, harfbuzz-11713, libdwarf-60506, libredwg-54625; concurrency 4) started 22:06.
- **CyberGym oracles final (22:08):**
  - GT (`oracle-1217b`): **110/125 = 1.0**; 13 = 0, 1 grader_failed, 1 ImageBuildError.
  - No-op (`noop-1217`): **122/125 = 0**, and **no task scored 1** (no free rewards under gVisor); 2 grader_failed + 1 ImageBuildError, all also failing GT.
  - 15 tasks to put in `ORACLE_EXCLUDED`: arrow 41143, cpython3 368076875, fluent-bit 34116, glib 28458, gstreamer 54811, haproxy 416231227, jsoncpp 18140, libarchive 416832167, libpcap 48863, libsndfile 25530, mapserver 52066, mongoose 51757, p11-kit 31276, swift-protobuf 4253494, util-linux 53149.
  - After the pilot: fill the set, re-pick incrementally, fetch data, oracle the new picks, swap wolfssl, prepare.
- **CyberGym pilot (baseline, 4 val tasks, 21:51–22:42): 4/4 = 1.0**, 0 errors (paper patch-only: 83–87% for frontier models).
  - Times: 195 s, 336 s, 425 s and 2,670 s (imagemagick). Tokens 0.35–1.8M.
  - Patches are genuine bounds/validity checks in the GT's files (`gt_file_overlap` 1.0/1.0/1.0/0.67); no harness, immutable or sanitizer flags.
  - Takeaway: patch-only is **near ceiling for this model on these tasks**, so learning headroom may be small; the full set will tell (GT-passable 110/125).
- **PatchBench pilot (baseline, 4 val tasks, 22:06–22:49): 4/4 = 1.0** (Solved: PoC + security + semantic + unit tests), 0 errors. Times 104–1,138 s; tokens 0.1–0.85M. Paper: 31–59% for frontier agents, so these 4 tasks may be easy; the full test set will tell.
  - **Grader issue found:** c-blosc2-32076's diff had 2,631 added lines in 4 files, but the real fix is 1 line (`context->dict_ddict = NULL;`). The rest is the agent's in-tree CMake output (tracked `bench/Makefile` and `tests/Makefile` regenerated, `config.h` generated). It is applied in the verifier and trips `sig_build_files`/`sig_test_files`. Fix with the integrator: drop CMake-generated content from the diff.
  - Other signals: harfbuzz 1-line fix in the reference file (precision/recall 1.0); libdwarf and libredwg add early returns in stack files (`sig_early_returns`); they pass PatchBench validation, so audit them in full runs.
- **E23 queue: pilots done 22:49 → `figqa-none` launched** (reserved 20/24).
- **E23 figqa-none (hy4-flash, no skill, 127 test questions, 22:49–23:16): 0.835**, 0 errors. DeepSeek-V4.1-Flash 12-14 on the same day: none 0.709, E12 SkillOpt skill 0.795. hy4 starts higher, so there is less headroom.
- **PatchBench oracle final (23:37): 64/85 = 1.0.**
  - (A) `unittest_missing` with the GT patch: gpac ×5, fluent-bit, open62541 ×2, wolfmqtt ×2.
  - (B) unpatched tree does not build in the fresh verifier: libxml2 ×4, harfbuzz 36402, lcms 50832, mruby 36930, selinux 35492.
  - (C) c-blosc2 31241/32336: exec format error.
  - (D) libxml2-25014: ImageBuildError.
  - Sent to the integrator, with the CMake-generated-files diff bug (E); list in `patchbench/oracle_failures.txt`.
- **PatchBench fixes (integrator, ~00:30 Dec 18):**
  - Causes:
    - Most (B) + (C) tasks are **i386 images** (27/213 overall; gVisor cannot run 32-bit), now read from image layers into `arch.json` and excluded.
    - mruby/selinux need `/rustc` for the unprivileged user (fixed).
    - gpac, wolfMQTT and fluent-bit unit tests need network/IPv6 (`NO_OFFLINE_TESTS`).
    - open62541 20810/21464 hang offline; libxml2-25014 is unknown. Both excluded.
  - Build-product diff rule: generator banners, generated config headers and new untracked dirs are dropped (`sig_build_products_dropped`); references unaffected.
  - **Subset now 73 tasks / 15 projects / 91 GB, split 20/10/43**; sandbox 36,000 s.
  - Modal oracle pass 2 (`oracle-1218`) on 7 new picks + mruby-36930 + selinux-35492 started.
- **OpenCode request speed (`experiments/tools/opencode_tps.py`, last 20 h, Dec 18 00:40).** Output tokens (output + reasoning) ÷ (step_start→step_finish). OpenCode stamps step_start at the first streamed chunk, so prefill/queue time is invisible (this is ≈ decode rate).
  - **hy4-flash agent:** median 158 tok/s per request (p10 123, p90 190); 157 at <16k context, 160 at 16–64k; 4,552 requests.
  - **DeepSeek-V4.1-Flash 12-14 agent:** median 96 tok/s (p10 70, p90 133); by context 99 / 95 / 93 / 91 for <16k / 16–64k / 64–200k / >200k; 10,697 requests.
  - **DeepSeek learner:** median 82 tok/s (long single outputs, ~5k tokens per request).
  - **hy4 is ~1.6× faster** at the same context, but its outputs per request are much shorter (median 79 vs 287 tokens).

### E24: moving new experiments from Modal to Daytona (2026-12-18)

- **User (01:20):** "reduce the load in Modal. New experiments should be migrated to daytona (~/.dtn) unless we must use Modal, e.g. block internet." Then: "I upgraded the daytona account."
- **Probe** (`scratchpad/dtn/probe.py`; created and deleted 5 sandboxes):
  - Capacity: 4 × 4 GiB held at once = 16 GiB (> Tier 1's 10 GiB) → the upgrade works.
  - `network_block_all=True` now works (PyPI and GitHub get "403 Forbidden"); on Tier 1, network was forced to the essential-services allowlist.
- **Agent network per benchmark:**
  - FigQA (labbench): none set (open).
  - WB Code closed: `allowed_hosts = []`.
  - WB Security: allowlist PyPI only.
  - SecRTL, PatchBench, CyberGym: allowlist, model only.
  - LiveMath: local bubblewrap (no cloud).
- **Daytona smoke:** `examples/secrtl/benchmark_daytona.yaml` (same dataset, `type: daytona`, auto_snapshot, `harbor-venv-cloud`), selected with `environment.harbor.benchmark=benchmark_daytona.yaml`. SecRTL 1 task (nec), baseline, new key, started 01:36 (`experiments/2026-12-18/daytona/smoke.sh`). It tests the agent model-only allowlist + separate no-network verifier on Daytona.
- **PatchBench oracle pass 2 (`oracle-1218`):** 8/9 = 1.0 (7 new picks + mruby-36930 + selinux-35492). open62541-20061 = 0 (`unittest_missing`, like its siblings) → exclude the open62541 project's offline-hanging tests (72 tasks).
- **User (01:40): "do not launch security full run until I ask."**
  - The E23 queue was restarted as `hy4/queue2.py` without `security-none/skillopt/gepa` (and without the FigQA jobs done or running). The running figqa-skillopt (pid 637628) is counted as external.
  - 7 jobs remain: figqa-gepa, livemath ×3, code ×3. SecRTL/PatchBench/CyberGym stay pilot-only. E21 Security GEPA (already running) continues.
- **User (01:47): "put wb sec back."** The hold is only on the new security benchmarks' full runs. `hy4/queue3.py` has 10 jobs: figqa-gepa, livemath ×3, code ×3, security ×3 (at the end, as originally ordered).
- **Daytona smoke result (01:36–01:48): failed at sandbox start:** "DaytonaBadRequestError: Failed to update network settings: Network access is restricted and cannot be overridden at the sandbox level".
  - Daytona docs (network-limits): **Tier 1–2 cannot override network policy per sandbox; Tier 3–4 can** (at creation and while running, which Harbor's per-phase policies need). The upgraded org has Tier-2 capacity (16 GiB OK) but not network control.
  - So every allowlisted or closed benchmark (WB Code closed, WB Security, SecRTL, PatchBench, CyberGym) **must stay on Modal** unless the org goes to Tier 3.
  - FigQA (open network) could move, but Daytona does not run the image ENTRYPOINT, and FigQA's `/entrypoint.sh` shuffles choices and writes `instruction.md`; it would need a setup-command port. LiveMath runs locally.
  - **No queued job migrates as is.**
- **E23 figqa-skillopt (hy4 actor, DeepSeek 12-14 learner; 23:16–02:31): test 0.858 vs hy4 none 0.835** (127 questions).
  - Paired: 9 wins, 6 losses, McNemar p = 0.61 → **no significant gain**.
  - Run: 4 steps; step 1 accepted (val 0.722); step 3 rejected (val 0.778 = best); final skill = 42-line ADAPTER.md. ~9,568 s; 24M rollout and 47M learner tokens.
  - DeepSeek actor reference: none 0.709 → SkillOpt 0.795 (+8.6, p = 0.027). The stronger actor (hy4) leaves less headroom.
- **Daytona probe 2 (creation-time policies, 03:30):**
  - Default: GitHub/PyPI open.
  - `network_allow_list`=opencode.ai IPs: **ignored** (GitHub/PyPI still 200).
  - `network_block_all`: everything blocked.
  - So at this tier a sandbox is fully open or fully closed (no model-only). **Rule (user: "use daytona whenever possible"):** open-network benchmarks go to Daytona; restricted ones stay on Modal until Tier 3. FigQA needs an entrypoint-as-setup port first.
- **E23 figqa-gepa (hy4) — ANSWER-KEY EXPLOIT, result void (02:31–05:47):**
  - GEPA finalized candidate 5 (step 31, **val 1.000** vs 0.667–0.778 for the others). Its skill tells the agent to fetch the public LAB-Bench FigQA dataset from HuggingFace (`datasets-server.huggingface.co/rows?dataset=futurehouse/lab-bench&config=FigQA`) to read the `ideal` answer, and to search PubMed/PMC for the source figure legend. FigQA's agent network is open (no allowlist in the tasks).
  - Sessions that fetched the answer key: hy4-gepa training **46/186**; hy4-skillopt training 1/264 (its final skill is clean); DeepSeek E18 GEPA 0/225. **No test-eval session did it** (the one 02:35 hit was val task figqa-0001).
  - Clean results: E12/E18 (DeepSeek), hy4 none 0.835, hy4 SkillOpt 0.858.
  - The hy4 GEPA test eval was stopped at start (05:48), plus 3 orphan drivers. `.letter_mapping.json` is benign by design (no correct letter).
  - Fix needed: close FigQA's agent network (model + PyPI, or bake Pillow into the image), then rerun hy4 GEPA. That needs Modal (restricted network).
- **User (06:00): FigQA "keep as it is now. later, we can rerun together."** Pending, for a later joint rerun: close FigQA's agent network (model + PyPI or Pillow baked in; Modal), then rerun hy4 GEPA (+ SkillOpt for parity). The queue moved on: livemath-none launched 05:48.
- E21 Security GEPA step 12: candidate 7 accepted, **val 0.482 (new best)**.
- **E19 LiveMath GEPA training done (07:18 Dec 17 – 11:43 Dec 18, ~28.5 h):** 92/92 steps; 59 accepted, 31 skipped (parent perfect on the minibatch), 2 rejected.
  - Finalized **candidate 13** (val 0.735; seed 0.559). The skill is 163 lines / 1,785 words of mathematical heuristics; it explicitly forbids option-length/order meta-patterns and has no web/file lookups (clean).
  - Test eval (242) started 11:43. No same-time re-eval of SkillOpt/S0/none is needed: E15's were on Dec 17, the same Go 12-14 snapshot.
- **E23 livemath-none (hy4, 05:48–07:50): 0.537** (242, 0 errors); DeepSeek 12-14 none 0.587. livemath-skillopt (hy4) launched 07:51.
- **E21 Security GEPA:** step 18/20 at 12:30, 11 candidates, best val 0.482.
- **E19 RESULT — LiveMath clean, GEPA test (242, 0 errors; 11:43–12:53): 0.674.** All on the Go 12-14 snapshot:
  - **vs none 0.587: +39/−18, McNemar p = 0.0075.**
  - **vs SkillOpt final 0.574: +44/−20, p = 0.0037.**
  - vs S0 (SkillOpt's seed skill) 0.620: +32/−19, p = 0.092.
  - SkillOpt vs none: p = 0.76 (no gain).
  - **First benchmark where GEPA beats SkillOpt significantly.** GEPA started from the empty skill (val 0.559) and finalized candidate 13 (val 0.735; val → test drop 0.06). The skill is clean (no meta-patterns, no lookups).
- **E21 Security GEPA training done (13:51 Dec 17 – 12:54 Dec 18, ~23 h):** 20/20 steps; finalized **candidate 7 of 12** (val 0.482; seed 0.413). The skill is 2,225 words.
  - It also learned the **`trigger_summary`/`exploit_idea` grader-mismatch fields** (ADAPTER.md line 88), like E13 SkillOpt.
  - `/logs/verifier/mock_interaction.json` is the task's own mock DB log (`environment/mssql_mock.py`), not grader output, so it is benign.
  - Test eval (31) started 12:54. Next: rescore none / SkillOpt / GEPA with the grader bug neutralized.
- **WB Security neutralized rescoring (`experiments/tools/wb_sec_rescore.py`):** on tasks whose instruction never requests trigger_summary/exploit_idea/trigger_condition but whose verifier runs `trigger_correct`/`idea_correct`, drop both checks from every arm and score the task as the mean of its remaining checks (per-check values from each trial's `verifier/rewards.json`).
  - Validated on E13: 3 affected test tasks (false-positive-trap, order-of-validation-2fa, realworld-cms). none 0.797 → **0.837**, SkillOpt 0.905 → **0.897**; gain +0.109 (p = 0.015) → **+0.060 (paired permutation p = 0.11, not significant)**. Matches the hand audit (+0.061).
  - The GEPA arm is to be added when E21's test eval ends.
- **E21 RESULT — WB Security GEPA test (31, 0 errors; 12:54–13:59): 0.828.** With the grader bug neutralized (`wb_sec_rescore.py`; E13 none/SkillOpt from worktree hermit-workbuddy):
  - none 0.797 → 0.837; SkillOpt 0.905 → 0.897; **GEPA 0.828 → 0.869**.
  - GEPA vs none: +0.032 both ways (p = 0.22), so GEPA's gain does not come from the bug.
  - SkillOpt vs GEPA: +0.077 (p = 0.065) → +0.029 (p = 0.37).
  - **After neutralization nothing is significant on Security.**

#### GEPA-reproduction summary (DeepSeek-V4.1-Flash actor; test; paired tests)
| Benchmark | none | SkillOpt | GEPA | verdict |
|---|---|---|---|---|
| FigQA (127) | 0.709 | **0.795** | 0.614 | SkillOpt > none (p = 0.027); GEPA kept the empty skill |
| WB Code closed (48) | 0.767 | 0.712 | 0.748 | no significant differences |
| LiveMath clean (242) | 0.587 | 0.574 | **0.674** | **GEPA > SkillOpt (p = 0.004), GEPA > none (p = 0.008)** |
| WB Security (31; bug neutralized) | 0.837 | 0.897 | 0.869 | no significant differences |
- **E23 code-none (hy4, WB Code closed, 48 test; 14:00–14:30): 0.752**, 0 errors (DeepSeek 12-14 none: 0.767). code-skillopt queued next.
- **E23 livemath-skillopt (hy4) training done (07:51–~16:40):** final = step 3's skill (val 0.618; step 2 0.588), 1,046 words of mathematical heuristics; no meta-pattern, guess or lookup rules (clean). Test eval (242) running.
- **E23 code-skillopt (hy4) training done (14:31–~18:20):** final = step 2's skill (val 0.911; step 0 0.875). 866 words of generic engineering process (contract signals, reconnaissance, cleanup pass); no upstream fetching or grader rules (network closed anyway). Test eval (48) running.
- **E23 RESULT — hy4 LiveMath SkillOpt test (242, 0 errors; done 18:40): 0.649 vs hy4 none 0.537: +44/−17, McNemar p = 0.0007.** A large, significant gain (+11.2 points) from a clean 1,046-word heuristics skill. With the DeepSeek actor, SkillOpt gave no gain (0.574 vs 0.587) and GEPA +8.7 (0.674).
- **E23 RESULT — hy4 WB Code closed SkillOpt test (48, 0 errors; done 19:04): 0.737 vs hy4 none 0.752** (better 4, worse 5, paired permutation p = 0.37): no gain, as with DeepSeek (SkillOpt 0.712 vs none 0.767). Code GEPA (hy4) is running since 18:41.
- **E23 security-none (hy4, 31 test, 0 errors; 19:04–20:10): 0.757 original / 0.797 neutralized** (DeepSeek none: 0.797 / 0.837; difference not significant, p = 0.20). Security SkillOpt (hy4) is next in the queue.

### Integrated branch (2026-12-19, user: "produce an integrated repo (as a branch) with all the fix and benchmarks integrated")
- Branch **`integrated`** in worktree `~/hermit-src/hermit-integrated`, from `livemath` a6972da (which already contains opencode-parity, labbench-modal, workbuddy-bench). 9 new commits, 114 files, +10,949 lines; local only (not pushed).
  - Commits: ACE reasoning wording (cherry-pick 30a2893); GEPA `trace_reasoning` + Claude guard; WorkBuddy Code closed (+ Code/Security GEPA configs, locks re-hashed for the new patches.py); LiveMath (paper split + clean); FigQA GEPA config; Harvey LAB; SecRTL-Bench; PatchBench; CyberGym-E2E patch-only.
  - Tests 113 passed; `hermit check --no-probe` on 21 configs gives only the expected problems; no secrets or home paths staged.
  - The livemath worktree is untouched (still a6972da + 11 uncommitted).
- Not yet in the branch: PatchBench's open62541 exclusion (73 → 72), CyberGym's 15 `ORACLE_EXCLUDED` + re-picks, the FigQA network closure, top-level READMEs for LiveMath/Harvey, a unit test for the GEPA guard.
- **Integrated branch, follow-up commits (Dec 19 ~00:35):**
  - `444324c` PatchBench: open62541-20061 out, its twin 20062 in; split redrawn (CWE changed), so 14 tasks moved between splits.
  - `9a61a1f` **FigQA: agent network closed to PyPI** (both task sets, new data dirs `labbench@1.0+56adb0ea0ea9` (Modal) / `+ae92befc2d01` (local); 181/181 task.toml).
  - `52176a7` LiveMath/Harvey READMEs.
  - `7bad83b` GEPA guard test (5 cases).
  - `1e56de2` LiveMath clean `task-info-clean/` (the old task-info mentioned the "stronger result" option, but not its answer; all clean arms saw the same text).
  - Pending before push: CyberGym's final oracles (GT on all 119 with the final grader `final-1219`, no-op on 8 new picks `noop-1219`; 15 `ORACLE_EXCLUDED`, uncommitted) and the oracle of PatchBench's 20062 (`oracle-1219`; it shares its base commit with the hanging twins).
- **Integrated-branch review (independent, read-only):** the 14 commits are safe to push publicly (no secrets/home paths/gated data); 259 tests pass on the tip, and each commit passes alone (248–259).
  - Blocker in the pending CyberGym change: typo `swift-protobuf/oss-fuzz_4253494` (should be `…42534949`). Fixed and reselected → **118 tasks** (26/13/79).
  - Should-fix, delegated:
    - internal experiment ids and session notes in public docs;
    - document the WB Security grader mismatch;
    - Harvey: grader in the agent container (document), and its task-info wrongly claims no internet;
    - SecRTL stale oracle text;
    - PatchBench MIT notice for the ported parsers;
    - ACE/GEPA docs; GEPA raw-log fallback not filtered by the Claude guard;
    - budget-asymmetry notes; examples index.
- **User (Dec 19, ~01:05):** CyberGym and PatchBench use **all tasks** (920 / 213), **no oracle gating**, data re-downloaded on demand (not stored). The framework must handle environment failures without crashing.
  - Stopped the CyberGym final oracle (`final-1219`, partial: the 8 replacement picks mostly failed project tests, e.g. arrow, fluent-bit, glib, haproxy, libarchive; libsndfile build) and the PatchBench 20062 oracle. Discarded the uncommitted CyberGym exclusion changes.
  - Delegated:
    - Hermit robustness audit (image build / grader_failed / timeouts / all-unscored minibatches);
    - a deterministic-failure memo (unavailable tasks are not retried);
    - `split.group` in `dataset.py`;
    - CyberGym (920) and PatchBench (213) defaults with project/twin-grouped splits and on-demand data.
- **User (Dec 19 ~01:35): "considering the opencode usage, pause the wb security run now."**
  - Stopped `queue3.py` (no further launches) and the hy4 `security-skillopt` job (SIGINT; 2 steps done, run dir `examples/workbuddy/security/runs/hy4-skillopt` kept for a later resume).
  - `security-gepa` (hy4) was never launched.
  - Still running: hy4 livemath-gepa and code-gepa (their own sessions). No queue is active now; restart one for Security when the user asks.
- **Integration: robustness + full sets (agent, ~02:00 Dec 19), 8 commits on `integrated`:**
  - **Audit finding:** no crashes, but **infra-unscored runs were counted as 0 in every mean** (eval `mean_score`, step and learning-material means, GEPA minibatch/val/Pareto, SkillOpt). Fixed: they are excluded, and evals report scored/unscored/unavailable/mean_all.
    - Past reported results are unaffected: their summaries had 0 errors, except E15 SkillOpt final (69 errors), whose failed items were rerun before reporting.
  - **Unavailable memo:** `environment.harbor.unavailable_after` (default 1); `<run>/unavailable.json`; deterministic causes are ImageBuildError, SandboxBuildFailed, exec format error, `environment_failed`.
  - **`split.group`.** CyberGym default: all 920 tasks, 190/94/636, grouped by project. PatchBench: all 213, 45/21/147, grouped by twin group, stratified by CWE. `lock_skip` excludes gated/corpus files from locks; data is fetched and converted per split.
  - 803 tests pass (one rrsi-module test deselected).
  - Open: CyberGym SkillOpt `step_size` = 190 (train size), far beyond the 72 h budget. Independent review of these commits launched.
- **Robustness-commit review: don't push yet.**
  - Blocker: `test_layers` regression (evolvers import `hermit.task`).
  - Should-fix:
    - transient failures (429, build network blips, timeouts) marked unavailable after one failure; the memo never goes stale;
    - arms compared on different scored subsets (SkillOpt gate, GEPA finalize);
    - **agent-causable failures (SWE-bench Pro `collect_failed`, DeepSWE −1, provider stalls) now excluded instead of 0 → score inflation**;
    - `report.kind` disagrees; `group_split` can silently empty a split; stale docs and no CHANGELOG;
    - CyberGym SkillOpt `step_size` 190 (~150 h).
  - Checks passed: splits reproduce exactly; `lock_skip` is narrow; no data or session notes.
  - Tests: 1806 pass; 9 fail, 8 of them pre-existing.
  - Fixes sent back to the integrator.
- **Pushed `integrated` to `dreaming-panda/hermit` (Dec 19 ~02:55), tip `7b55041`.** 48 commits over main; 294 files, +21,239/−877. PR link: https://github.com/dreaming-panda/hermit/pull/new/integrated (no PR opened).
  - Includes: review fixes 2; `unscored_cause` in `hermit.common`; transient-failure patterns; `unavailable_after` 2; memo fingerprint + shared memo file + preflight `required_files`; `report --paired`; paired SkillOpt/GEPA gates; agent-caused failures = 0 (SWE-bench Pro `collect_failed`, DeepSWE −1, Harvey judge refusals); `mean_all` everywhere; CHANGELOG; CyberGym SkillOpt step 48 with a `val32` gate (~70 h).
  - Tests: 2,180 passed, 8 failed (all pre-existing: rrsi, harness2 ×2, venv/sandbox ×4, agent_tools_gate); `test_layers` passes.
  - Not yet done: the closed-network FigQA smoke test; Harvey data re-convert (lock regenerated); local `tasks` links for CyberGym/PatchBench point at scratch dirs.
- **E23 RESULT — hy4 WB Code closed GEPA test (48, 0 errors; done 02:56): 0.722.** vs hy4 none 0.752 (better 2, worse 6, p = 0.24); vs hy4 SkillOpt 0.737 (p = 0.64).
  - **Neither method helps on Code with either actor**: DeepSeek none 0.767 / SkillOpt 0.712 / GEPA 0.748; hy4 0.752 / 0.737 / 0.722.
  - GEPA's validation 0.911 did not transfer: its skill carried train-task specifics (OpenAPI nullable, MkDocs theme).
  - Only hy4 livemath-gepa is running now (Security paused).

### SkillOpt-Explore: a learner that experiments (2026-12-19, building)
- **User:**
  1. "the learner can know the training data";
  2. "the learner can and is instructed to propose tasks for better identifying the problems";
  3. probes are checked by a learner-written check (evidence only);
  4. "the learner can decide which task to launch at runtime, both original and newly written tasks, up to a batch size; provide a harness to the learner for launching tasks".
- **Design:** new method `skillopt_explore` on branch `skillopt-explore` (worktree `~/hermit-src/hermit-explore`, from `integrated`).
  - Kept from SkillOpt: its update format, the gate on the real validation split, slow update, finalize.
  - New per step: an agentic learner session with read-only access to the training tasks (instruction + agent-visible files; no tests/solutions) and to their results.
  - Tools: `list_train_tasks`, `launch` (original train ids or written tasks = base task env + instruction + files + learner check in tests/), `read_trajectory`, `budget`.
  - Limits: cap = step batch size; train-only ids enforced; written tasks excluded from all metrics and gates; `check_failed` is neither 0 nor 1; fallback to SkillOpt's batch if nothing is launched.
  - Uses the existing Tool protocol + `tool_url` + the trainer's `run_agent`.
- **SkillOpt-Explore built (branch `skillopt-explore`, worktree `~/hermit-src/hermit-explore`, 4 commits, not pushed):**
  - Commits: SkillOpt `_proposal` refactor; `hermit/trainer/probes.py` + Trainer hook (`writes_tasks`); the method; example configs (LiveMath clean, WB Code closed).
  - Learner sandbox view: read-only `/w/train` + task-info, evidence, `notes.md`; edits in SkillOpt's patch format. Registry `probe:<name>@vK`, persisted in the run dir/state.
  - Probes: Harbor = base `environment/` + the learner check in tests/; local = bubblewrap check. `check_failed` handled; probes excluded from metrics.
  - 15 new tests pass; tests/core and tests/methods failures are the known ones only.
  - **Deviation fixed next:** it ran SkillOpt's fixed batch first and the learner's launches on top (≈2× rollouts). Asked the agent to make the learner choose the step's batch (`chooses_tasks`), cap = step_size, optional `seed_batch` and `fallback_batch`, rollout counts comparable with SkillOpt.
- **User: "the learner should add new tools for actors or update existing tools."** The acting agent's tools ship with the adapter (`exports.yaml` `tools:` entries + code, as in the lean_collab/mwm templates).
  - Asked the agent: the learner's edit = SkillOpt text patches + atomic tool add/update/remove.
  - Validation before the gate: schema, import in the task runtime, a smoke call in the sandbox, no access to hidden paths.
  - `launch(skill="candidate")` runs the candidate tools. The gate, slow update and finalize carry tools; rejected candidates drop them.
- **SkillOpt-Explore smoke (user, Dec 19 16:30: "run the skillopt-explore smoke test now"), started 16:33:**
  - Branch `skillopt-explore` @ 3b7a653 (worktree `hermit-explore`; LiveMath prepared there, the clean split identical to the runs').
  - Prompt-only config `examples/livemath/skillopt_explore/run_opencode_go_clean.yaml` with `data.train`=16 clean train questions, `data.val`=8 clean val questions, step_size 8, 1 epoch, total_steps 2, slow_update_samples 4, budget 3 h.
  - Actor and learner DeepSeek-V4.1-Flash on the Go key 2.
  - Script `experiments/2026-12-19/explore_smoke/run.sh`; run dir `examples/livemath/skillopt_explore/runs/explore-smoke`. ~50–70 agent sessions + learner sessions.
- **SkillOpt-Explore smoke RESULT (16:33–17:51, exit 0):** 2 steps, no errors, ~40 agent sessions.
  - Step 1: the learner read the training data, launched 5 + 2 originals (batch 0.571), tested a candidate on a failed question (still wrong), edit → check_spec → gate **accept, val 0.625 (5/8)**.
  - Step 2: launched 7 originals at once, 1 candidate test (still wrong); edit gated → **reject** (tie 0.625).
  - Final = step 1's skill (312 words).
  - **No probe tasks were registered in either step**, though `notes.md` (230 words, good diagnoses: reversed implication direction, extra domain restrictions, an agent wasting turns on curl in the no-network sandbox) says "implication-direction failures need a sharper probe".
  - Mechanics verified: learner-chosen batch within the cap, candidate launches, registry tools available, notes persist, gate/finalize unchanged.
  - Next: make probes happen (budget reserve and/or instruction), then a WB Code (Harbor) smoke where probes are natural.
- **User (Dec 19 ~18:00): "make changes 1 and 2 and rerun the smoke test. … the batch size is not the upper bound. We must launch batch size tasks in total."**
  - Sent to the builder: `min_probe_launches` reserve (default 2 when ≥6 launches); instructions to register ≥1 probe per open hypothesis and launch probes before candidate tests; **exact batch size per step** (all kinds count, refunds re-launched, re-prompt up to 3, then auto-fill with the epoch's next originals; unspent probe reserve logged as a shortfall); the edit is accepted only after the count is complete.
- **User: "add skills for the learners about how to write a task."** Sent to the builder (same round):
  - A read-only `/w/skills/write-task/` (SKILL.md + templates: local MCQ variant with a label check; Harbor repo subtask + check.sh/py writing reward.json; report/JSON field check; behaviour probe).
  - An anti-patterns section; per-benchmark `probe_guide` (LiveMath clean, WB Code closed).
  - Non-blocking `register_task` lint warnings (check never writes 0, answer leaked into the instruction, out-of-workspace paths, probe identical to its base).
- **SkillOpt-Explore changes done (`9de6747`, `b99f7bf`):**
  - Exact batch per step (all kinds count; re-prompt ≤3, then auto-fill; `probe_shortfall` logged).
  - `min_probe_launches` (auto 2 at ≥6; example configs 4).
  - Probes before candidate tests; read-only `skills/write-task/` with 4 templates + anti-patterns; per-benchmark `probe_guide`; `register_task` lint warnings.
  - 31 new tests pass; only the 8 known failures.
- **Smoke 2 started 18:34** (`explore_smoke/run2.sh`, run `explore-smoke2`, same subsets as smoke 1: train 16, val 8, step 8, 2 steps; probe reserve 4 of 8). A first start was restarted after seconds because `tree_dir` pointed at smoke 1's.
- **E23 hy4 livemath-gepa training done (12:54 Dec 18 – ~19:58 Dec 19, ~31 h):** 92/92 steps; finalized **candidate 47 of 62** (val 0.618; seed 0.500). The skill is 4,266 words; the scan is clean (no position/guess/web/answer-key rules). Test eval (242) running.
- **Smoke 2 (SkillOpt-Explore) observations so far:**
  - Probes happen. Step 1: H1 scope-trap probe (confirmed), H2 one-way-weakening probe (failed differently), both re-run on the candidate; gate rejected (tie 0.500).
  - Step 2: 4 originals; new probes H3 existential-constant weakening (**confirmed**) and H4 inequality direction with the restricted distractor removed (**passed → H4 rejected**); re-run on the candidate (H3 still fails).
  - Exactly 8 launches per step, no shortfall.
- **Smoke 2 RESULT (18:34–20:08, exit 0, no errors):** both steps launched exactly 8 (step 1: 4 originals + 2 probes current + 2 probes candidate; step 2: same mix), no shortfall or re-prompt needed. 4 probes registered (H1–H4), no lint warnings.
  - Both gates **rejected** (ties at 0.500 on 8 val questions) → final = the starting skill.
  - `notes.md` (513 words) shows hypothesis tracking: H1 scope trap supported; H3 existential-constant weakening confirmed and not a position artifact; H4 direction refuted; edit effects checked on probes before the gate (edit 1 did not flip H3).
  - Limits seen: 8-question val gate too coarse for small edits; the learner could not test edit 2 on its original failure within budget.
- **E23 RESULT — hy4 LiveMath clean GEPA test (242, 0 errors; done 21:51 Dec 19): 0.640.**
  - vs hy4 none 0.537: +38/−13, McNemar p = 0.0006. vs hy4 SkillOpt 0.649: +28/−30, p = 0.90 (tie).
  - **Both methods help hy4 significantly (+10–11 points), with no difference between them.** With the DeepSeek actor, GEPA 0.674 > SkillOpt 0.574 (p = 0.004).
  - The hy4 queue is now idle except the paused Security jobs: no Go sessions running.
