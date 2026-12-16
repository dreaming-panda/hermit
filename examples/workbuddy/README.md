# WorkBuddy Bench (Code, Security) in Modal CPU sandboxes

[WorkBuddy Bench](https://github.com/Tencent/workbuddy-bench) ([arXiv 2607.20911](https://arxiv.org/abs/2607.20911))
reconstructs professional tasks from real work. Two of its four subsets are here. Both are graded deterministically,
with no LLM judge, and each subset runs separately:

| Folder | Tasks | Graded by | Split (2:1:7, seed 42) |
|---|---|---|---|
| `code/` | 80 repo-level Python tasks (bug fixes, features, refactors, ...) | the fraction of the task's hidden checks that pass (WorkBuddy's own verifier commands) | 24 / 8 / 48 |
| `security/` | 51 of its 60 tasks (black-box and white-box testing, exploitation, security operations, malware analysis, agent security; the 9 multi-step tasks set aside: Hermit's Harbor driver serves none) | the task's own grader (`tests/test.sh`) | 15 / 5 / 31 |

The acting agent is OpenCode 2.2.6 in each task's Modal sandbox. Each folder has a `baseline_opencode_go.yaml` (no
adapter) and a `skillopt_opencode_go.yaml` (SkillOpt, as `../labbench/modal/`). `utils/patches.py` explains what is
changed in the tasks, and why:

- OpenCode in each image;
- Code's `test.sh` rebuilt from WorkBuddy's own verifier, whose release ships only a stub;
- Security's reward named `reward` for Harbor.

## Data

The tasks come from the release on Hugging Face (`tencent/workbuddy-bench`, v1.0). Check the archives against its
`SHA256SUMS`. The release's license is "tencent" (`license: other`).

```bash
# wb-bench-code-v1.0.tar.gz (sha256 f60394e4...) and wb-bench-sec-v1.0.tar.gz (sha256 f615f55b...)
tar -xzf wb-bench-code-v1.0.tar.gz && tar -xzf wb-bench-sec-v1.0.tar.gz
mkdir -p ~/.cache/hermit/harbor-tasks/workbuddy-code@1.0 ~/.cache/hermit/harbor-tasks/workbuddy-sec@1.0
cp -a wb-bench-code-v1.0/tasks ~/.cache/hermit/harbor-tasks/workbuddy-code@1.0/workbuddy-code
cp -a wb-bench-code-v1.0/shared ~/.cache/hermit/harbor-tasks/workbuddy-code@1.0/shared
cp -a wb-bench-sec-v1.0/tasks ~/.cache/hermit/harbor-tasks/workbuddy-sec@1.0/workbuddy-sec
python -m hermit.harbor.dataset prepare examples/workbuddy/code/benchmark.yaml
python -m hermit.harbor.dataset prepare examples/workbuddy/security/benchmark.yaml
```

The Modal Harbor venv and the credentials are as in `../labbench/modal/` (`MODAL_TOKEN_ID`, `MODAL_TOKEN_SECRET`,
`OPENCODE_API_KEY`).

## Notes

- The Security tasks include offensive work (exploit PoCs, malware analysis), run in sandboxes as the release intends.
  The network is as each task sets it: public to build, an allowlist for the agent, none for the verifier.
- Harbor's keepalive replaces an image's CMD, as in WorkBuddy's own Harbor runs. One task starts its service through
  its compose command, which runs in Docker-in-Docker on Modal.
- Smoke runs (2 tasks per subset), all with 0 errors:

| Subset | Task | Reward |
|---|---|---|
| Code | `bug_fix-easy-a_crash_in_local` (pytest_injected) | 0.333 (1 of 3 tests) |
| Code | `product_policy-medium-coupon_eligibility` (script_verifier) | 0.77–0.85 |
| Security | `linux-ld-preload-investigation` | 0.79–0.82 |
| Security | `bb-bin-oob-read-003` | 1.0 |
