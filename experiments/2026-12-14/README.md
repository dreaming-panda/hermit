# Experiments of 2026-12-14 (moved out of ~/hermit-src/hermit)

Configs and records of that day's runs, moved out of the main checkout so that it matches `main`. A config reads its
tasks by paths relative to its own folder: copy it back to the folder named below to run it again.

| Here | Was | What |
|---|---|---|
| `claude_subscription/run_opus.yaml`, `run_react_opus.yaml`, `run_workspace_learner_opus.yaml`, `run_opus_smoke.sh` | `examples/claude_subscription/` | Haiku 5.5 acts, Opus 5.5 learns, on a Claude subscription (ACE's learner was refused: issue #145; the fix is branch `ace-reasoning-wording`) |
| `claude_subscription/run_opencode.yaml`, `run_workspace_learner_opencode.yaml` | `examples/claude_subscription/` | OpenCode + DeepSeek V4.1 Flash through OpenRouter (ACE 0/3 -> 1/3; workspace learner 3/3) |
| `claude_subscription/run_workspace_learner_opencode_go.yaml` | `examples/claude_subscription/` | the same on the Go endpoint as a backend of its own (superseded: `examples/opencode_account/` on branch `opencode-parity`, `login: opencode-go`) |
| `claude_subscription/runs/`, `.logs/` | `examples/claude_subscription/` | those runs' records |
| `officeqa/opencode_go_sandbox/` | `examples/officeqa/opencode_go/` | OfficeQA prompt-only with OpenCode acting in the bubblewrap sandbox, on the Go endpoint as a backend (superseded: `examples/officeqa/opencode_go/` on branch `opencode-parity`, containers and `login: opencode-go`); its smoke's records |
| `servelearnbench/prompt_only_opencode/` | `examples/servelearnbench/prompt_only_opencode/` | ServeLearnBench retail_l3, prompt-only with the OpenCode learner, host and learner DeepSeek V4.1 Flash on OpenRouter (launch.sh, retail_l3.yaml, backends.yaml); the full run's records are in ~/code/metaworld-runs/slb_po_oc_retail_l3/ |

**The ServeLearnBench run's score (H 100.0, F 100.0 on all 537 tests) is not valid.** The OpenCode learner read the
benchmark's own source from its sandbox (`site-packages/servelearnbench/domains/retail/l3/rules.py`, `world.py`,
`taskgen.py`, `engine/verifier.py`: the hidden policy), so the adapter encodes the answers. Hermit's learner sandbox
shows the run's `environment.packages` to every learner (`hermit/agent/evolver/agent.py`), and the ServeLearnBench
configs (`examples/servelearnbench/{prompt_only,mwm}/retail_l3.yaml`) list `servelearnbench` there: any learner with a
shell (Codex too) can read it. Not rerun.
