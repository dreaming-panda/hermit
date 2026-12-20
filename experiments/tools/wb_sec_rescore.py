"""WorkBuddy Security: rescore eval arms with the idea/trigger_summary grader mismatch neutralized.
Several tasks request `idea` (never trigger_summary / exploit_idea / trigger_condition), but their verify_findings.py
scores trigger_correct and idea_correct only from those unrequested fields. For such a task, both checks are dropped
from every arm's score, and the task is scored as the mean of its remaining checks. Usage:
  wb_sec_rescore.py <tasks dir> name=<results.jsonl> [name=<results.jsonl> ...]"""
import ast, itertools, json, pathlib, random, re, sys

tasks = pathlib.Path(sys.argv[1])
arms = dict(a.split('=', 1) for a in sys.argv[2:])
BUG = ('trigger_correct', 'idea_correct')

def mismatch(task):
    ins = (tasks / task / 'instruction.md').read_text()
    return not re.search(r'trigger_summary|exploit_idea|trigger_condition', ins)

def load(path):
    out = {}
    for l in open(path):
        d = json.loads(l); j = d.get('judge')
        try: j = ast.literal_eval(j) if isinstance(j, str) else j
        except Exception: j = {}
        extra = (j or {}).get('extra') or {}
        task = d['id'].split('#')[0]
        orig = (j or {}).get('score')
        rj = pathlib.Path(extra.get('trial_dir') or '/nonexistent') / 'verifier' / 'rewards.json'
        if orig is None or not rj.is_file():                      # unscored (infra) or no per-check record
            out[task] = (orig, orig, False); continue
        checks = {k: v for k, v in json.loads(rj.read_text()).items() if isinstance(v, (int, float)) and k != 'reward'}
        hit = mismatch(task) and any(k in checks for k in BUG)
        if hit:
            kept = [v for k, v in checks.items() if k not in BUG]
            fixed = sum(kept) / len(kept) if kept else None
        else:
            fixed = orig
        out[task] = (orig, fixed, hit)
    return out

data = {n: load(p) for n, p in arms.items()}
common = sorted(set.intersection(*(set(t for t, v in d.items() if v[0] is not None) for d in data.values())))
hits = sorted({t for d in data.values() for t, v in d.items() if v[2]})
print(f'{len(common)} tasks scored in every arm; mismatch tasks with bugged checks: {len(hits)}: {", ".join(hits)}')
mean = lambda xs: sum(xs) / len(xs)
for n, d in data.items():
    o = [d[t][0] for t in common]; f = [d[t][1] if d[t][1] is not None else d[t][0] for t in common]
    print(f'  {n:10s} original {mean(o):.3f}   neutralized {mean(f):.3f}')
def perm(a, b, n=20000):
    diffs = [x - y for x, y in zip(a, b)]; obs = abs(sum(diffs)); rng = random.Random(0)
    return sum(abs(sum(d if rng.random() < .5 else -d for d in diffs)) >= obs - 1e-12 for _ in range(n)) / n
names = list(data)
for x, y in itertools.combinations(names, 2):
    for label, i in (('original', 0), ('neutralized', 1)):
        a = [data[x][t][i] if data[x][t][i] is not None else data[x][t][0] for t in common]
        b = [data[y][t][i] if data[y][t][i] is not None else data[y][t][0] for t in common]
        print(f'  {x} vs {y} [{label}]: diff {mean(a) - mean(b):+.3f}, paired permutation p={perm(a, b):.3f}, better {sum(p > q for p, q in zip(a, b))} worse {sum(p < q for p, q in zip(a, b))}')
