"""Progress of E18 (GEPA on LAB-Bench FigQA): stage, the fresh none run, GEPA's steps, the final eval."""
import json, pathlib, datetime
X = pathlib.Path('/home/zhuominc/hermit-src/experiments/2026-12-17/gepa_figqa')
E = pathlib.Path('/home/zhuominc/hermit-src/hermit-livemath/examples/labbench/modal/runs')
st = [l for l in (X / 'stages.log').read_text().splitlines() if l.startswith('===')]
out = [f"FIGQA-GEPA {datetime.datetime.now():%m-%d %H:%M} | stage: {st[-1][4:] if st else '?'}"]
for name, p in (('none', 'opencode-go-baseline-1217b/eval/none'), ('gepa final', 'modal-opencode-go-gepa/eval/final')):
    f = E / p / 'results.jsonl'
    if f.is_file() and f.stat().st_size:
        rows = [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
        s = [float((r.get('judge') or {}).get('score') or 0) for r in rows]
        out.append(f"  eval {name}: {sum(s)/len(s):.3f} over {len(s)}, errors {sum(r.get('status') != 'ok' for r in rows)}")
steps = E / 'modal-opencode-go-gepa' / 'steps.jsonl'
if steps.is_file():
    S = [json.loads(l) for l in steps.read_text().splitlines() if l.strip()]
    acc = [s['step'] for s in S if 'accepted' in str((s.get('evolver') or {}).get('summary', ''))]
    skip = sum('skipped' in str((s.get('evolver') or {}).get('summary', '')) for s in S)
    if S:
        out.append(f"  GEPA steps {len(S)}/48: accepted {len(acc)} {acc[-5:]}, skipped (perfect parent) {skip}; last: "
                   f"{str((S[-1].get('evolver') or {}).get('summary', ''))[:110]}")
print("\n".join(out))
