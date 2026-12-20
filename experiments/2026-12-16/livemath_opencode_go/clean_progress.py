"""A one-paragraph progress line for the LiveMath clean run (E15): stage, steps, sessions, errors, eval scores."""
import json, pathlib, re, datetime, collections
X = pathlib.Path('/home/zhuominc/hermit-src/experiments/2026-12-16/livemath_opencode_go')
R = pathlib.Path('/home/zhuominc/hermit-src/hermit-livemath/examples/livemath/skillopt/runs/opencode-go-skillopt-clean')
stages = [l for l in (X / 'clean_stages.log').read_text().splitlines() if l.startswith('===')]
out = [f"LIVEMATH {datetime.datetime.now():%m-%d %H:%M} | stage: {stages[-1][4:] if stages else '?'}"]
steps = R / 'steps.jsonl'
if steps.is_file():
    S = [json.loads(l) for l in steps.read_text().splitlines() if l.strip()]
    if S:
        s = S[-1]; sc = (s.get('rollout') or {}).get('scores') or {}
        out.append(f"  steps: {len(S)}; last step {s.get('step')} (epoch {s.get('epoch')}): rollout mean "
                    f"{sum(sc.values())/max(1,len(sc)):.3f} over {len(sc)} | {(s.get('evolver') or {}).get('status')}: "
                    f"{str((s.get('evolver') or {}).get('summary',''))[:140]}")
logs = R.parent.parent / '.logs' / 'rollout'           # skillopt/.logs/rollout: one folder a training session
t0 = (X / 'clean_stages.log').stat().st_mtime if False else datetime.datetime(2026, 12, 16, 18, 40).timestamp()
done = [f for f in logs.rglob('last_message.txt') if f.stat().st_mtime >= t0] if logs.is_dir() else []
answered = sum(1 for f in done if '<answer>' in f.read_text(errors='replace'))
out.append(f"  training sessions finished: {len(done)} ({answered} with an <answer>)")
log = (X / 'clean_train.log').read_text(errors='replace') if (X / 'clean_train.log').is_file() else ''
errs = collections.Counter(m for m in re.findall(r"(Traceback|model_provider_failed|provider\.quota|provider\.rate-limit|"
                                                 r"not the agent's result|authentication is unavailable)", log))
out.append(f"  train-log signals: {dict(errs) or 'none'}")
for a in ('final', 'root', 'none'):
    f = R / 'eval' / a / 'results.jsonl'
    if f.is_file() and f.stat().st_size:
        rows = [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
        J = [r.get('judge') or {} for r in rows]
        out.append(f"  eval {a}: {sum(1 for j in J if j.get('score') == 1)}/{len(rows)} correct, "
                   f"timed out {sum(1 for j in J if j.get('timed_out'))}, errors {sum(1 for r in rows if r.get('status') != 'ok')}")
print("\n".join(out))
