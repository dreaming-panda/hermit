# Acting and learning on an OpenCode account

Run an acting agent and a learner on your own OpenCode account through the OpenCode CLI: the **Go** subscription
(`login: opencode-go`, open models such as DeepSeek V4.1 Flash, GLM 5.3 and Kimi K3 for a monthly fee) or the **Zen**
balance (`login: opencode-zen`, pay as you go). The same Base Agent does both: `agent.base: opencode` and
`evolver.base: opencode` work in a workspace, and `llm: {cli: opencode, ...}` makes it the model of code that only
calls a chat API (GEPA, SkillOpt, ACE, OPRO, ...). It runs where Codex and Claude Code run: on this machine in the run's
bubblewrap sandbox, in a Docker container of its own, and in a task's own Harbor environment.

Who may use the account this way is OpenCode's to say. Its [Go
terms](https://opencode.ai/docs/console/go/#where-can-i-use-it) say Go "is designed for OpenCode and other coding agents
that produce similar types of requests", that traffic is monitored for abuse, and that a client should send typical
coding-agent traffic with a user agent of its own and a stable session id (`x-opencode-session`). Every request Hermit
makes on the login is the OpenCode CLI's own, as installed: OpenCode sends its user agent and its session headers
itself. Hermit never calls the account's endpoint any other way: do not give the account's key to a chat backend of your
own (`backends:`), whose raw requests carry neither (Go answers them with `MissingSessionID`, and Cloudflare refuses
Python's default client outright: HTTP 403, error code 1010, observed 2026-12-14). The plan's limits are for one
person's use, and a training run is many sessions: start small ([The plan](#the-plan)). This page is no legal advice;
the terms decide.

## Sign in

Create an API key in the [OpenCode console](https://opencode.ai) (your workspace, API keys), then in your own
terminal:

```bash
read -r -s OPENCODE_API_KEY           # paste it: stays out of your shell's history
export OPENCODE_API_KEY
```

`OPENCODE_API_KEY` is OpenCode's own variable for its hosted providers. `hermit check` and `hermit train` refuse a run
on the login when it is not set, and a session started without it is not run. The key pays for both logins: on
`opencode-go` the subscription's allowance, on `opencode-zen` the workspace's balance (a Zen model on an empty balance
is refused: `Your balance is empty`). Some Go models (DeepSeek's, LongCat) need the workspace's privacy settings to
allow the Global region, which an owner or admin sets ([Go](https://opencode.ai/docs/console/go/), as read
2026-12-14); a model the workspace has not enabled is refused by the provider.

## Configure

An acting agent on the login (Layer 1: the model's name as OpenCode names it, the login, the effort):

```yaml
agent:
  base: opencode
  model: {name: deepseek-v4.1-flash, login: opencode-go, effort: medium}
  opencode: {web_search: false}
```

A learner on the login, for an Evolver that runs an agent (the `opencode` Evolver, Meta-Harness Adapter, ...):

```yaml
evolver:
  name: opencode
  base: opencode
  model: {name: deepseek-v4.1-flash, login: opencode-go}
  opencode: {web_search: false}
```

For an Evolver that decides each step in its own code and calls the run's model (GEPA, SkillOpt, ACE, OPRO),
`evolver.base: opencode` makes that model OpenCode: each chat call is one text-only OpenCode session (`llm: {cli:
opencode, model: ..., login: opencode-go}`, which can be written directly too). A text-only session has every tool
and skill denied, and one that ran a tool anyway is no answer.

The model's name is OpenCode's: `opencode models` lists them once the key is set (`opencode-go/deepseek-v4.1-flash`
is written `deepseek-v4.1-flash` here, the login naming the provider). A `<backend>/<model>` reference still works
without a login, paid by that backend's key.

Where the session runs is the run's, as for Codex and Claude Code:

| Where | How | OpenCode there |
|---|---|---|
| This machine, in the run's sandbox | the default | the machine's `opencode` (2.2.6 or later) |
| A Docker container of its own | `environment.image` (acting), `isolation: container` (`llm`) | the image `docker/opencode/` builds |
| A task's Harbor environment | `environment.harbor` | the machine's binary mounted there (`agent.opencode.bin`), or Harbor's `opencode-v2` agent (Harbor 0.28 or later) |

The container image carries the machine's own OpenCode, and an egress proxy lets the containers reach `opencode.ai`
only:

```bash
cp "$(command -v opencode)" docker/opencode/opencode
docker build --build-context codex=docker/codex -t hermit-opencode:2.2.6 docker/opencode
docker network create --internal hermit-sandbox          # once, if Codex's or Claude Code's setup has not
docker run -d --name hermit-egress-opencode --restart unless-stopped --read-only --network bridge \
  hermit-opencode:2.2.6 python3 -u /opt/egress_proxy.py 3128 opencode.ai:443
docker network connect hermit-sandbox hermit-egress-opencode
```

In a task's Harbor environment, Harbor 0.25 (the version Hermit's Harbor setup installs) has no installer for OpenCode
2: mount the machine's binary from a folder that holds only it, and name it (LAB-Bench's
[`opencode_go.yaml`](../../examples/labbench/baseline/opencode_go.yaml)):

```yaml
agent:
  base: opencode
  model: {name: deepseek-v4.1-flash, login: opencode-go, effort: medium}
  opencode: {web_search: false, bin: /opt/hermit-opencode/opencode}
environment:
  harbor:
    environment:
      mounts:
        - {type: bind, source: $HERMIT_OPENCODE_BIN, target: /opt/hermit-opencode, read_only: true}
```

With Harbor 0.28 or later, leave the mount and `bin` out and Harbor's `opencode-v2` agent installs OpenCode 2 in the
task's environment (`agent.opencode.version` pins it).

OpenCode 2.2.6's server hangs at its start, and the session prints nothing, when its file watcher gets no inotify
instance. The limit (`fs.inotify.max_user_instances`, often 128) is counted per user across the whole machine, and
every container's root is the same user, so on a shared host other containers can use them all up (AlgoTune's Harbor
trials). Hermit turns the watcher off (`OPENCODE_DISABLE_FILEWATCHER=1`); a session reloads nothing. In a task's
Harbor environment a watchdog stays as well: a start that prints nothing within `start_grace_s` (60 s by default,
`agent.opencode.start_grace_s`; a healthy start prints within seconds) is stopped, its server with it, and started
again in the same environment, up to 5 times; then the session ends as an outage (`provider.transport`), which the run
runs again.

## Execution boundaries

- The key passes by name only: to the session as `HERMIT_OPENCODE_KEY`, which the session's inline config reads for
  OpenCode's own provider (`opencode-go`, or `opencode` for Zen). The caller's own `OPENCODE_*` variables never reach a
  session, and no file of your OpenCode data folder (its sign-ins, sessions) is copied or read. In a Harbor
  environment the variable is scrubbed by name from what the session leaves.
- OpenCode has no sandbox of its own for the session's commands, unlike Codex's and Claude Code's: a command the session
  runs can read the key from its environment. The boundary is the run's: the bubblewrap sandbox (its workspace, what
  the run shows it, no network but `opencode.ai`), or its container (no `SYS_ADMIN`, Docker's own seccomp and AppArmor
  profiles, no new privileges, an egress proxy to `opencode.ai` only). In a task's Harbor environment the network is
  the task's own setting: a task that gives the agent the public network lets a command send the key out.
- Every session denies OpenCode's tools that reach past the sandbox or the session (web fetch and search, questions,
  sub-agents, code mode, its `opencode_*` tools), and loads only the skills its deployment names. One stays: with code
  mode off, OpenCode 2.2.6 offers `opencode_worktree_remove` under the `edit` permission, which no key of its own takes
  away; it removes Git worktrees, within what the session may write anyway.

## The plan

Sessions on a login share a plan directory, as Codex's and Claude Code's do (`~/.cache/hermit/opencode-login/plan/`,
`plan_dir` to name another), read again before each session: `PAUSE` holds new sessions back while it exists, and
`SLOTS` caps how many run at once on this machine. OpenCode's event stream reports no usage window, so `MAX_USED` has
nothing to compare and holds nothing, and no `plan.json` is written: watch the allowance in the OpenCode console (Go
caps a 5-hour window at 20% of the monthly allowance and a week, from Monday 00:00 UTC, at 50%:
[Go](https://opencode.ai/docs/console/go/), as read 2026-12-14). A request past the allowance is refused by the
provider and the session is `rejected`, not held and run again: lower `SLOTS`, or `PAUSE` until the window resets.

## When a session fails

OpenCode reports a failed session in its own event stream: an `error` event, with its `type` and HTTP status, after the
retries it made itself (`retry` events), or a last step that finished with no answer. It is read from those fields
(`OpenCode.outcome`), never from what the session's text says, and is never a reply:

| What happened | How it is read | A chat call | An acting task |
|---|---|---|---|
| No key: `OPENCODE_API_KEY` is not set | before the session, which is not run (`login_failed`) | 401 with the code `hermit_login_failed` | the run stops |
| The provider could not serve: a rate limit, a server error, no connection, a timeout (OpenCode retried first) | `provider.rate-limit`, `provider.internal`, `provider.transport`, `provider.timeout`, or a 429 or 5xx status (`unavailable`) | 503 (the client retries) | runs again (`retries`, `retry_wait_s`), then an error record |
| The request refused: the key, the allowance or balance, the request itself, a content filter | `provider.auth`, `provider.quota`, `provider.invalid-request`, `provider.content-filter`, `provider.unsupported-operation`, or a 400, 401, 403 or 404 status (`rejected`) | 400, not retried | an error record |
| No answer: a reply cut at its output limit, a last step that ended on a tool call, an error or a content filter, a text-only session that ran a tool | the last `step_finish`'s reason (`length`, `tool-calls`, `error`, `content-filter`), none at all; a `tool_use` event in a `text_only` session | 502 | an error record |
| Past `timeout_s` | the Base Agent's clock | 504, not retried (`x-should-retry: false`) | an attempt with no answer (`fail_reason`), as for Codex |

Only a missing key ends the run: a key the provider refuses (`provider.auth`) and a spent allowance
(`provider.quota`) are `rejected`, so each task becomes an error record (`status: error`, score 0.0, no judge call)
and the run goes on. `hermit check` sees only that the key is set, not that the provider takes it: run one session
first ([Sign in](#sign-in)). A learner's session with no key stops the run unfinished, as an acting one does, a
method role's included; set the key and `hermit train` resumes after the last finished step. An agent Evolver's
session that ended without an answer fails its step and commits no half-finished edit. In a task's Harbor environment
a session the provider could not serve runs again in a fresh environment.

Usage: the tokens come from each `step_finish`, with OpenCode's compactions added from its session's own totals. On a
login OpenCode's own cost figure is not kept, so `cost_usd` is unknown unless `price` gives one: a `budget.usd` bounds
nothing there, so set `tokens` or `hours`. Each text session's event stream is under the run's `llm_sessions/`.

## Methods and roles

| Method | Role | Route | On OpenCode |
|---|---|---|---|
| GEPA | reflection | `ctx.agent` through `llm` | `evolver.base: opencode` (or `llm: {cli: opencode}`): each call one text-only session; no `temperature` unless `unapplied` |
| SkillOpt | analyst, merge, rank, slow update, meta skill | `ctx.agent` through `llm` | the same |
| ACE | Reflector, Curator | `ctx.agent` through `llm` | the same; `use_bulletpoint_analyzer` sends a temperature, so it needs `unapplied: [temperature]` |
| OPRO | optimizer | `ctx.agent` through `llm` | the same |
| ReHarness | revision, reflection | `ctx.agent` through `llm` | the same; embeddings need their own endpoint or BM25 |
| Continual Harness | Refiner passes | `ctx.agent` through `llm` | the same |
| `opencode` Evolver | learner | a Base Agent session in a workspace | `evolver.name: opencode` |
| Meta-Harness Adapter | proposer | a Base Agent session in a workspace | `evolver.base: opencode` |
| ASPIRE | coordinator | a Base Agent session in a workspace | `evolver.base: opencode`, which its agent Evolver accepts; not run on OpenCode |
| RRSI Adapter | proposer; analyst, digesters, critic | Base Agent sessions | `evolver.base: opencode`: the roles follow it. The analyst and the critic have no tools, a digester `read`, and `glob` and `grep` only where the machine has `rg` on the system paths (OpenCode would download it) |
| AHE Adapter | Evolve Agent, Agent Debugger | Base Agent sessions | `evolver.base: opencode`: both follow it |
| MWM | learner | a Base Agent session in its view of the evolver sandbox (`/w`, `/evidence`, ...) | `evolver.base: opencode` |
| EvoSafeHarness | proposer; Designer, Criticizer, Analyzer | `llm`, or a session per role | `evolver.base: opencode`: each role a session with none of OpenCode's own tools, the TRAIN readers over MCP |
| SHE | diagnosis and proposal | `llm`, or a session per call | `evolver.base: opencode`: EvoSafe's role sessions |
| Harness² | editors, composer, reflection, selector | Base Agent sessions | `evolver.params.backend: opencode` on the bound model, or with `login: opencode-go` or `opencode-zen` and a model name; OpenCode's own tools (`tools` does not apply) |

A chat call through `llm` takes text and gives text, under [the model
contract](claude-subscription.md#the-model-contract): tool calls, sampling fields and structured output are refused.
OpenCode takes no roles: a session given an adapter's sub-agents is refused (`opencode takes no roles`), so they stay
files the adapter's `AGENTS.md` names, and OpenCode's own sub-agents are denied. It runs no hook file either: an AHE
adapter deployed for OpenCode lists its hook commands in `AGENTS.md`, as Pi's does, and run so, with no event's payload,
only `session_start` has something to do. AHE Adapter, EvoSafe, Harness², MWM and RRSI Adapter each have a test that
runs their sessions on a stand-in `opencode` replaying a stream the real CLI printed
(`tests/methods/*/test_*_on_opencode.py`).

## What was checked, and how

On Linux with OpenCode 2.2.6 (release binary), bubblewrap, Docker and Harbor 0.25.0, on 2026-12-14, with a Go
subscription:

- A session on `login: opencode-go` through the Base Agent, on this machine and in the `docker/opencode/` container
  (the egress proxy's log: one `CONNECT opencode.ai:443`, nothing else).
- LAB-Bench FigQA's two smoke questions in their own Harbor environments, OpenCode mounted, `login: opencode-go`:
  both scored 1 by Harbor's verifier.
- OfficeQA's prompt-only smoke as shipped (`examples/officeqa/opencode_go/smoke.yaml`): OpenCode acting in the
  `docker/opencode/` containers and learning, both on `login: opencode-go`; 0 errors.
- The same LAB-Bench smoke with Harbor 0.28 installing OpenCode 2.2.6 itself (its `opencode-v2` agent, no mount).
- `examples/opencode_account/`: the workspace agent in the bubblewrap sandbox, ACE's chat calls as text-only OpenCode
  sessions (`llm: {cli: opencode}`), a `react` agent whose model is OpenCode, and the `opencode` Evolver, all on
  `login: opencode-go`; 0 errors.
- What OpenCode 2.2.6 offers the model under each permission set, read from its requests to a local stand-in server
  (`test_with_the_opencode_cli_the_permissions_decide_what_the_model_is_offered`): `text_only`, `allowed_tools`, and
  the one `opencode_*` tool no permission removes.
- `tests/core/test_opencode_agent.py`: the login's provider and key, `text_only` and `allowed_tools`, the container's
  profile, the chat route, `evolver.base: opencode`, the remote program's path.

Not checked: a Go refusal past the allowance.
