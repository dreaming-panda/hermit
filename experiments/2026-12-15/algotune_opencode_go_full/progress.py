"""One progress line for the AlgoTune full run (E11): trials, scores, steps, stage, resources."""
import json, glob, os, csv, statistics, time
X = "/home/zhuominc/hermit-src/experiments/2026-12-15/algotune_opencode_go_full"
R = "/home/zhuominc/hermit-src/hermit-opencode/examples/algotune/skillopt/runs/opencode-go-skillopt"
def jobs(name, since=None):
    done = exc = running = 0; rw = []
    for d in glob.glob(os.path.expanduser(f"~/.cache/hermit/harbor/jobs/{name}/algotune-*")):
        t = os.path.basename(d); f = f"{d}/{t}/result.json"
        if since and os.path.getmtime(d) < since: continue
        if not os.path.exists(f): running += 1; continue
        r = json.load(open(f)); done += 1; exc += bool(r.get("exception_info"))
        v = (r.get("verifier_result") or {}).get("rewards", {}).get("reward")
        if v is not None: rw.append(v)
    hm = len(rw) / sum(1 / v for v in rw) if rw and all(v > 0 for v in rw) else None
    pos = [v for v in rw if v > 0]
    return (f"{done} done, {running} running, {exc} exceptions, {sum(v == 0 for v in rw)} zero-reward"
            + (f", median {statistics.median(rw):.2f}x" if rw else "")
            + (f", harmonic mean of nonzero {len(pos) / sum(1 / v for v in pos):.2f}x" if pos else ""))
steps = []
if os.path.exists(f"{R}/steps.jsonl"):
    for l in open(f"{R}/steps.jsonl"):
        s = json.loads(l); steps.append(f"step {s.get('step')} (epoch {s.get('epoch')}): {str(s.get('evolver', {}).get('summary', ''))[:60]}")
stage = [l.strip() for l in open(f"{X}/stages.log") if l.startswith("===")][-1][4:]
bstage = [l.strip() for l in open(f"{X}/baseline_stages.log") if l.startswith("===")]
rows = list(csv.DictReader(open(f"{X}/resources.csv")))[-30:]
mn = lambda k: min(float(r[k]) for r in rows); mx = lambda k: max(float(r[k]) for r in rows)
start = time.mktime(time.strptime("2026-12-15 10:57", "%Y-%m-%d %H:%M"))
print(f"PROGRESS {time.strftime('%m-%d %H:%M')} | stage: {stage} | baseline: {bstage[-1][4:] if bstage else 'waiting for the run'}")
print(f"  run trials: {jobs('algotune-opencode-go')}")
if bstage: print(f"  baseline trials: {jobs('algotune-opencode-go-baseline', since=start)}")
print(f"  steps: {len(steps)}" + ("; last " + steps[-1] if steps else ""))
print(f"  resources (last 30 min): RAM avail {mn('mem_avail_gb'):g}-{mx('mem_avail_gb'):g} GB, CPU {mn('cpu_busy_pct'):g}-{mx('cpu_busy_pct'):g}%, "
      f"load {mn('load1'):g}-{mx('load1'):g}, D-state max {mx('d_state'):g}, free docker {mn('docker_free_gb'):g} GB / tmp {mn('tmp_free_gb'):g} / home {mn('home_free_gb'):g}, our containers {mx('algotune_containers'):g}")
