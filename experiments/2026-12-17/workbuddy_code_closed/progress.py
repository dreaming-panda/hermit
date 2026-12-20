"""Progress of E17 (WorkBuddy Code, agent network closed): stage, baseline and final scores, SkillOpt steps, trials,
and any web-fetch attempts by the agent (all of which should fail)."""
import json, pathlib, re, datetime
X = pathlib.Path('/home/zhuominc/hermit-src/experiments/2026-12-17/workbuddy_code_closed')
E = pathlib.Path('/home/zhuominc/hermit-src/hermit-livemath/examples/workbuddy/code_closed/runs')
J = pathlib.Path.home() / '.cache/hermit/harbor/jobs/workbuddy-code-closed-opencode-go'
st = [l for l in (X / 'stages.log').read_text().splitlines() if l.startswith('===')]
out = [f"WB-CODE-CLOSED {datetime.datetime.now():%m-%d %H:%M} | stage: {st[-1][4:] if st else '?'}"]
for name, p in (('none', 'opencode-go-baseline/eval/none'), ('final', 'opencode-go-skillopt/eval/final')):
    f = E / p / 'results.jsonl'
    if f.is_file() and f.stat().st_size:
        rows = [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
        s = [float((r.get('judge') or {}).get('score') or 0) for r in rows]
        out.append(f"  eval {name}: mean {sum(s)/len(s):.3f} over {len(s)}, full {sum(x >= 1 for x in s)}, errors {sum(r.get('status') != 'ok' for r in rows)}")
steps = E / 'opencode-go-skillopt' / 'steps.jsonl'
if steps.is_file():
    S = [json.loads(l) for l in steps.read_text().splitlines() if l.strip()]
    if S:
        s = S[-1]; sc = (s.get('rollout') or {}).get('scores') or {}
        out.append(f"  steps {len(S)}; last {s['step']} (epoch {s['epoch']}): rollout {sum(sc.values())/max(1,len(sc)):.3f}/{len(sc)} | "
                   f"{str((s.get('evolver') or {}).get('summary',''))[:120]}")
t0 = datetime.datetime(2026, 12, 17, 1, 10).timestamp()
trials = [t for t in J.glob('*__*/*__*') if t.stat().st_mtime >= t0]
done = [t for t in trials if (t / 'result.json').is_file()]
exc = sum(1 for t in done if (json.loads((t / 'result.json').read_text()).get('exception_info') or {}))
pat_unused = re.compile(r'githubusercontent|github\.com|pypi\.org|curl\s+\S*https?://|wget\s+https?://|urllib\.request', re.I)
pat = re.compile(r'githubusercontent|github\.com|pypi\.org|curl\s+\S*https?://|wget\s+https?://|urllib\.request', re.I)
fetch = 0
for t in done:                         # commands the agent ran (tool inputs), not URLs in tool output
    log = t / 'agent' / 'agent-opencode.jsonl'
    if not log.is_file(): continue
    for line in log.read_text(errors='replace').splitlines():
        try: e = json.loads(line)
        except Exception: continue
        p = e.get('part') or {}
        if p.get('type') == 'tool' and pat.search(json.dumps((p.get('state') or {}).get('input') or {})):
            fetch += 1; break
out.append(f"  trials since 01:10: {len(done)} done, {len(trials) - len(done)} running, {exc} exceptions; trials with fetch attempts: {fetch}")
print("\n".join(out))
