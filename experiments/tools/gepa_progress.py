"""One line of GEPA progress for a run: python gepa_progress.py <label> <run dir> <stages.log> [total steps]."""
import json, pathlib, sys, datetime
label, run, stages = sys.argv[1], pathlib.Path(sys.argv[2]), pathlib.Path(sys.argv[3])
total = sys.argv[4] if len(sys.argv) > 4 else '?'
st = [l for l in stages.read_text().splitlines() if l.startswith('===')] if stages.is_file() else []
out = [f"{label} {datetime.datetime.now():%m-%d %H:%M} | stage: {st[-1][4:] if st else 'waiting'}"]
f = run / 'steps.jsonl'
if f.is_file():
    S = [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
    m = [str((s.get('evolver') or {}).get('summary', '')) for s in S]
    if S:
        out.append(f"  steps {len(S)}/{total}: accepted {sum(x.startswith('accepted') for x in m)}, skipped {sum(x.startswith('skipped') for x in m)}, "
                   f"rejected {sum(x.startswith('rejected') for x in m)}; last: {m[-1][:100]}")
e = run / 'eval' / 'final' / 'results.jsonl'
if e.is_file() and e.stat().st_size:
    rows = [json.loads(l) for l in e.read_text().splitlines() if l.strip()]
    s = [float((r.get('judge') or {}).get('score') or 0) for r in rows]
    out.append(f"  eval final: {sum(s)/len(s):.3f} over {len(s)}, errors {sum(r.get('status') != 'ok' for r in rows)}")
print("\n".join(out))
