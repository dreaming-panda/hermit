"""Per-model OpenCode request speed from session logs (agent-opencode.jsonl / *-opencode.jsonl): each step_start ->
step_finish pair is one model request. Reports output tokens (output + reasoning) per second of request time
(throughput), per second after the first streamed part (decode), and time to first part (TTFT, includes prefill and
queueing). Sessions are de-duplicated by sessionID; the model is told by the path (hy4 runs) or the label."""
import argparse, collections, glob, json, os, statistics, time

ap = argparse.ArgumentParser()
ap.add_argument('--hours', type=float, default=24)
ap.add_argument('--by-context', action='store_true', help='also split by context size')
ap.add_argument('--since', help='local time "YYYY-mm-dd HH:MM" instead of --hours')
ap.add_argument('--hy4-labbench-after', default='2026-12-17 22:49', help='FigQA (labbench) agents after this ran hy4-flash')
a = ap.parse_args()
since = time.mktime(time.strptime(a.since, '%Y-%m-%d %H:%M')) if a.since else time.time() - a.hours * 3600
HY4_LAB = time.mktime(time.strptime(a.hy4_labbench_after, '%Y-%m-%d %H:%M'))
R = os.path.expanduser('~/hermit-src/hermit-livemath/examples')
pats = [f'{R}/**/agent-opencode.jsonl', f'{R}/**/llm_sessions/*opencode*.jsonl', f'{R}/**/*-opencode.jsonl',
        os.path.expanduser('~/.cache/hermit/harbor/jobs/**/agent-opencode.jsonl')]
files = {f for p in pats for f in glob.glob(p, recursive=True) if os.path.getmtime(f) >= since}

def label(f):
    if 'llm_sessions' in f or 'learner' in os.path.basename(f):
        return 'deepseek-v4.1-flash [learner]'                       # every config's learner (E23's too)
    hy4 = '/hy4-' in f or ('labbench' in f and os.path.getmtime(f) >= HY4_LAB)
    return f'{"hy4-flash" if hy4 else "deepseek-v4.1-flash"} [agent]'

seen, rows = set(), collections.defaultdict(list)
for f in files:
    starts, first = {}, {}
    try:
        lines = open(f).read().splitlines()
    except OSError:
        continue
    for l in lines:
        try: d = json.loads(l)
        except ValueError: continue
        p = d.get('part') or {}; mid = p.get('messageID'); sid = d.get('sessionID')
        if d.get('type') == 'step_start':
            starts[mid] = d['timestamp']
        elif d.get('type') in ('reasoning', 'text', 'tool_use') and mid in starts and mid not in first:
            t = (p.get('time') or {}).get('start') or ((p.get('state') or {}).get('time') or {}).get('start')
            if t: first[mid] = t
        elif d.get('type') == 'step_finish' and mid in starts:
            key = (sid, mid)
            if key in seen: continue
            seen.add(key)
            tk = p.get('tokens') or {}
            out = (tk.get('output') or 0) + (tk.get('reasoning') or 0)
            dur = (d['timestamp'] - starts[mid]) / 1000
            fs = first.get(mid)
            ttft = (fs - starts[mid]) / 1000 if fs else None
            dec = (d['timestamp'] - fs) / 1000 if fs else None
            rows[label(f)].append((out, dur, ttft, dec, (tk.get('input') or 0) + ((tk.get('cache') or {}).get('read') or 0)))

print(f'{"model [role]":32s} {"requests":>8s} {"out tok":>10s} {"tok/s":>7s} {"med req tok/s":>13s} {"p10":>6s} {"p90":>6s} {"med out/req":>11s} {"med ctx":>8s}')
for k, v in sorted(rows.items()):
    v = [r for r in v if r[1] > 0.05]
    if not v: continue
    out = sum(r[0] for r in v); dur = sum(r[1] for r in v)
    per = sorted(r[0] / r[1] for r in v if r[0] >= 100)              # per-request rates, requests with real output
    q = lambda x: per[int(x * (len(per) - 1))] if per else float('nan')
    print(f'{k:32s} {len(v):8d} {out:10d} {out / dur:7.1f} {q(0.5):13.1f} {q(0.1):6.1f} {q(0.9):6.1f} '
          f'{int(statistics.median(r[0] for r in v)):11d} {int(statistics.median(r[4] for r in v)):8d}')

if a.by_context:
    B = [(0, 16e3, '<16k'), (16e3, 64e3, '16-64k'), (64e3, 200e3, '64-200k'), (200e3, 1e9, '>200k')]
    print(f'\n{"model [role]":32s} ' + ' '.join(f'{n:>17s}' for _, _, n in B) + '   (median per-request tok/s, n)')
    for k, v in sorted(rows.items()):
        cells = []
        for lo, hi, _ in B:
            per = sorted(r[0] / r[1] for r in v if lo <= r[4] < hi and r[0] >= 100 and r[1] > 0.05)
            cells.append(f'{per[len(per) // 2]:9.1f} (n={len(per):4d})' if per else f'{"-":>17s}')
        print(f'{k:32s} ' + ' '.join(cells))
