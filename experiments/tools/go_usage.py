"""OpenCode Go usage from Hermit's own session logs (no call to OpenCode's API: the Go key is used only by sessions).

Every OpenCode session Hermit runs writes its event stream (agent-opencode.jsonl for acting agents, in Harbor trial
dirs and in bubblewrap .logs dirs; llm_sessions/*-opencode.jsonl for learners). Each `step_finish` event is one model
request, with its tokens. This sums them by hour, by experiment and by role.

    python go_usage.py [--hours 24] [--json]
"""
import argparse, collections, datetime, glob, json, os, pathlib

HOME = pathlib.Path.home()
ROOTS = [(str(HOME / ".cache/hermit/harbor/jobs/*/*/*/agent/agent-opencode.jsonl"), "agent"),
         (str(HOME / "hermit-src/*/examples/**/.logs/**/agent-opencode.jsonl"), "agent"),
         (str(HOME / "hermit-src/*/examples/**/runs/*/llm_sessions/*opencode*.jsonl"), "learner")]


def experiment(path: str) -> str:
    p = path.replace(str(HOME) + "/", "")
    if p.startswith(".cache/hermit/harbor/jobs/"):
        return p.split("/")[4]                               # the jobs dir name
    parts = p.split("/")
    ex = parts[parts.index("examples") + 1: parts.index("examples") + 3] if "examples" in parts else parts[:2]
    return "/".join(x for x in ex if x not in (".logs", "runs"))


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--hours", type=float, default=24); ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    since = datetime.datetime.now().timestamp() - a.hours * 3600
    by_hour = collections.defaultdict(lambda: collections.Counter())
    by_exp = collections.defaultdict(lambda: collections.Counter())
    seen = set()        # a Harbor session is logged twice (the trial dir and Hermit's .logs copy): count it once
    for pattern, role in ROOTS:
        for f in glob.glob(pattern, recursive=True):
            try:
                if os.path.getmtime(f) < since: continue
                lines = open(f, errors="replace").read().splitlines()
            except OSError:
                continue
            sessions_counted = False
            sid = None
            for line in lines[:50]:
                if '"sessionID"' in line:
                    try: sid = json.loads(line).get("sessionID")
                    except ValueError: pass
                    if sid: break
            if sid and sid in seen: continue
            if sid: seen.add(sid)
            for line in lines:
                if '"step_finish"' not in line and '"step-finish"' not in line: continue
                try: e = json.loads(line)
                except ValueError: continue
                p = e.get("part") or {}
                if p.get("type") != "step-finish": continue
                ts = (e.get("timestamp") or 0) / 1000
                if ts < since: continue
                t = p.get("tokens") or {}; c = t.get("cache") or {}
                row = collections.Counter(requests=1, input=t.get("input", 0), output=t.get("output", 0),
                                          reasoning=t.get("reasoning", 0), cache_read=c.get("read", 0), cache_write=c.get("write", 0))
                if not sessions_counted: row["sessions"] = 1; sessions_counted = True
                hour = datetime.datetime.fromtimestamp(ts).strftime("%m-%d %H:00")
                by_hour[hour].update(row); by_exp[(experiment(f), role)].update(row)
    if a.json:
        print(json.dumps({"by_hour": by_hour, "by_experiment": {f"{k[0]} [{k[1]}]": v for k, v in by_exp.items()}}, indent=1, default=dict)); return
    M = lambda n: f"{n/1e6:8.2f}M"
    print(f"OpenCode Go usage from Hermit logs, last {a.hours:g} h")
    print(f"{'hour':12s} {'sessions':>8s} {'requests':>9s} {'input':>9s} {'cache rd':>9s} {'output':>9s} {'reason':>9s}")
    tot = collections.Counter()
    for h in sorted(by_hour):
        r = by_hour[h]; tot.update(r)
        print(f"{h:12s} {r['sessions']:8d} {r['requests']:9d} {M(r['input'])} {M(r['cache_read'])} {M(r['output'])} {M(r['reasoning'])}")
    print(f"{'TOTAL':12s} {tot['sessions']:8d} {tot['requests']:9d} {M(tot['input'])} {M(tot['cache_read'])} {M(tot['output'])} {M(tot['reasoning'])}")
    print("\nby experiment [role]:")
    for (ex, role), r in sorted(by_exp.items(), key=lambda kv: -kv[1]["requests"]):
        print(f"  {ex[:52]:52s} [{role:7s}] sessions {r['sessions']:5d} requests {r['requests']:6d} in {M(r['input'])} cache {M(r['cache_read'])} out {M(r['output'])}")

if __name__ == "__main__":
    main()
