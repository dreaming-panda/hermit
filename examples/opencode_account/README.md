# Acting and learning on an OpenCode account

The nine sentiment tasks of [`claude_subscription/`](../claude_subscription/), run on your own OpenCode account through
the OpenCode CLI: its Go subscription (`login: opencode-go`), DeepSeek V4.1 Flash at low effort. The configs reuse that
folder's `utils/` (the task directories, the splits, the judge and `task-info/`); only the agent and the learner
differ. The acting agent is not told the answer's form, so an adapter has something to learn: the judge wants a JSON
object with one key, `label`. This is an integration smoke test, and it promises no gain.

| Config | Acting | Learning | Route it shows |
|---|---|---|---|
| `run.yaml` | OpenCode in a workspace (`agent.base: opencode`) | ACE, chat calls through `llm: {cli: opencode}` | The workspace agent and a text-reply Evolver |
| `run_react.yaml` | `react`, whose model is the endpoint (`agent.model: {cli: opencode}`) | ACE, the same | A pipeline that takes a model instead of a workspace |
| `run_workspace_learner.yaml` | OpenCode in a workspace | The `opencode` Evolver edits the adapter | The learner's Base Agent path: tools, files, sessions |

The [guide](../../docs/guides/opencode-account.md) has the sign-in, the boundaries, the plan, what a failed session
becomes and which methods go which way.

```bash
python -m pip install -e .
read -r -s OPENCODE_API_KEY           # paste the key from the OpenCode console: stays out of your shell's history
export OPENCODE_API_KEY
hermit check --config examples/opencode_account/run.yaml --no-probe
hermit eval  --config examples/opencode_account/run.yaml --adapter none
hermit train --config examples/opencode_account/run.yaml
hermit eval  --config examples/opencode_account/run.yaml --adapter final
```

`OPENCODE_API_KEY` is the only credential: `hermit check` and `hermit train` refuse a config on the login without it.
On the command line, `agent.model.name=<model> llm.model=<model>` changes the model for `run.yaml`,
`agent.model.model=... llm.model=...` for `run_react.yaml` (its acting model is a `{cli: opencode, ...}` spec), and
`agent.model.name=... evolver.model.name=...` for `run_workspace_learner.yaml` (it has no `llm`); `opencode models`
lists the names. With `login: opencode-zen` and a Zen model, the configs run on the workspace's Zen balance.

Every session runs in a bubblewrap sandbox that reaches `opencode.ai` and nothing else: the acting agent in the task
sandbox (`run_react.yaml`'s `react` there too, its model's sessions each in a sandbox of their own outside it), the
learner's chat calls each in a sandbox of their own, and `run_workspace_learner.yaml`'s learner in the evolver
sandbox. OpenCode has no sandbox of its own for a session's commands, so that sandbox is all that keeps the key in:
leave `environment.network` at `no-network`. Sessions on the login share its plan under
`~/.cache/hermit/opencode-login/plan/` (`PAUSE`, `SLOTS`); OpenCode reports no usage window, so watch the allowance in
the OpenCode console.

## Real subscription smoke

2026-12-14, on a Go subscription: OpenCode 2.2.6 on Linux with bubblewrap, each config as it is (DeepSeek V4.1 Flash at
low effort, the sandboxes on), `train` (one step, all epochs completed) then `eval --adapter final`, each under a run
name of its own: 0 errors on each. Test (3 tasks): `run.yaml` final 0/3, `run_react.yaml` final 0/3,
`run_workspace_learner.yaml` final 3/3. No cost is recorded on the login (`cost_usd` unknown).
