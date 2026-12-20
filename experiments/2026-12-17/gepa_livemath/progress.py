"""Progress of E19 (GEPA on LiveMath clean): stage, GEPA's steps (accepted, skipped, rejected), the final eval."""
import json, pathlib, datetime
X = pathlib.Path('/home/zhuominc/hermit-src/experiments/2026-12-17/gepa_livemath')
R = pathlib.Path('/home/zhuominc/hermit-src/hermit-livemath/examples/livemath/gepa/runs/opencode-go-gepa-clean')
st = [l for l in (X / 'stages.log').read_text().splitlines() if l.startswith('===')]
out = [f"LIVEMATH-GEPA {datetime.datetime.now():%m-%d %H:%M} | stage: {st[-1][4:] if st else '?'}"]
steps = R / 'steps.jsonl'
if steps.is_file():
    S = [json.loads(l) for l in steps.read_text().splitlines() if l.strip()]
    summ = [str((s.get('evolver') or {}).get('summary', '')) for s in S]
    acc = [s['step'] for s, m in zip(S, summ) if m.startswith('accepted')]
    if S:
        out.append(f"  GEPA steps {len(S)}/92: accepted {len(acc)} {acc[-5:]}, skipped {sum(m.startswith('skipped') for m in summ)}, "
                   f"rejected {sum(m.startswith('rejected') for m in summ)}; last: {summ[-1][:110]}")
f = R / 'eval' / 'final' / 'results.jsonl'
if f.is_file() and f.stat().st_size:
    rows = [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
    s = [float((r.get('judge') or {}).get('score') or 0) for r in rows]
    out.append(f"  eval final: {sum(s)/len(s):.3f} over {len(s)}, errors {sum(r.get('status') != 'ok' for r in rows)}")
print("\n".join(out))
