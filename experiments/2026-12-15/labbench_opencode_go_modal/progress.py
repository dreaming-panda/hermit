"""One progress line for LAB-Bench on Modal (E12): the SkillOpt run, the baseline, trials and Modal containers."""
import json, glob, os, time, subprocess
X = "/home/zhuominc/hermit-src/experiments/2026-12-15/labbench_opencode_go_modal"
M = "/home/zhuominc/hermit-src/hermit-modal/examples/labbench/modal/runs"
since = time.mktime(time.strptime("2026-12-15 22:18", "%Y-%m-%d %H:%M"))
done = exc = run = 0; rw = []
for d in glob.glob(os.path.expanduser("~/.cache/hermit/harbor/jobs/labbench-modal-opencode-go/figqa-*")):
    if os.path.getmtime(d) < since: continue
    t = os.path.basename(d); f = f"{d}/{t}/result.json"
    if not os.path.exists(f): run += 1; continue
    r = json.load(open(f)); done += 1; exc += bool(r.get("exception_info"))
    v = (r.get("verifier_result") or {}).get("rewards", {}).get("reward")
    if v is not None: rw.append(v)
def stage(f):
    try: return [l.strip()[4:] for l in open(f) if l.startswith("===")][-1]
    except Exception: return "?"
def evals(name):
    out = []
    for f in sorted(glob.glob(f"{M}/{name}/eval/*/summary.json")):
        s = json.load(open(f)); out.append(f"{f.split('/')[-2]} {s.get('mean_score'):.3f} ({s.get('tasks')} tasks, {s.get('errors')} errors)")
    return "; ".join(out)
steps = []
p = f"{M}/modal-opencode-go-skillopt/steps.jsonl"
if os.path.exists(p):
    for l in open(p):
        s = json.loads(l); steps.append(f"step {s.get('step')}: {str(s.get('evolver', {}).get('summary', ''))[:70]}")
try:
    out = subprocess.run(["bash", "-c", f". {X}/modal_env.sh; ~/.cache/hermit/harbor-venv-modal/bin/modal container list --json"],
                         capture_output=True, text=True, timeout=60).stdout
    containers = len(json.loads(out))
except Exception:
    containers = "?"
print(f"LABBENCH {time.strftime('%m-%d %H:%M')} | skillopt: {stage(X + '/stages.log')} | baseline: {stage(X + '/baseline_stages.log')}")
print(f"  modal trials since 22:18: {done} done, {run} running, {exc} exceptions, mean reward {sum(rw)/len(rw):.3f} over {len(rw)}" if rw else f"  modal trials: {done} done, {run} running")
print(f"  steps: {len(steps)}" + (f"; last {steps[-1]}" if steps else "") + f" | modal containers now: {containers}")
for name in ("modal-opencode-go-baseline", "modal-opencode-go-skillopt"):
    e = evals(name)
    if e: print(f"  eval {name}: {e}")
