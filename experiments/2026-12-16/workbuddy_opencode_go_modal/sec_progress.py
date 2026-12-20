"""One progress line for WorkBuddy Security on Modal (E13): trials since launch, steps, evals."""
import json, glob, os, time, subprocess
X = "/home/zhuominc/hermit-src/experiments/2026-12-16/workbuddy_opencode_go_modal"
W = "/home/zhuominc/hermit-src/hermit-workbuddy/examples/workbuddy/security"
since = time.mktime(time.strptime("2026-12-16 04:42", "%Y-%m-%d %H:%M"))
done = exc = run = 0; rw = []
for d in glob.glob(os.path.expanduser("~/.cache/hermit/harbor/jobs/workbuddy-security-opencode-go/*")):
    t = os.path.basename(d)
    if t == "tmp" or os.path.getmtime(d) < since: continue
    f = f"{d}/{t}/result.json"
    if not os.path.exists(f): run += 1; continue
    r = json.load(open(f)); done += 1; exc += bool(r.get("exception_info"))
    v = (r.get("verifier_result") or {}).get("rewards", {}).get("reward")
    if v is not None: rw.append(v)
def stage(f):
    try: return [l.strip()[4:] for l in open(f) if l.startswith("===")][-1]
    except Exception: return "?"
steps = []
p = f"{W}/runs/opencode-go-skillopt/steps.jsonl"
if os.path.exists(p):
    for l in open(p):
        s = json.loads(l); steps.append(f"step {s.get('step')}: {str(s.get('evolver', {}).get('summary', ''))[:70]}")
print(f"WB-SEC {time.strftime('%m-%d %H:%M')} | skillopt: {stage(X + '/sec_stages.log')} | baseline: {stage(X + '/sec_baseline_stages.log')}")
print(f"  trials since launch: {done} done, {run} running, {exc} exceptions" + (f", mean reward {sum(rw)/len(rw):.3f} over {len(rw)}, full passes {sum(v >= 1 for v in rw)}" if rw else ""))
print(f"  steps: {len(steps)}" + (f"; last {steps[-1]}" if steps else ""))
for name, a in (("opencode-go-baseline", "none"), ("opencode-go-skillopt", "final")):
    sm = f"{W}/runs/{name}/eval/{a}/summary.json"
    if os.path.exists(sm):
        s = json.load(open(sm)); print(f"  eval {name}/{a}: mean {s.get('mean_score'):.3f} over {s.get('tasks')} tasks, {s.get('errors')} errors, wall {s.get('wall_s')}s")
