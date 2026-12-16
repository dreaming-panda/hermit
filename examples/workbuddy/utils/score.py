"""A WorkBuddy eval's scores, as Hermit reports them and as the release does: the plain mean of the tasks' rewards, and
for Security the release's difficulty-weighted mean (wb-bench-sec-v1.0/README.md: easy 1.0, medium 1.5, hard 3.0,
expert 6.0). Code's per-task score is the fraction of the task's checks that pass, and its mean is plain.

    python examples/workbuddy/utils/score.py examples/workbuddy/security/runs/opencode-go-baseline/eval/none
"""
from __future__ import annotations

import json
import sys
import tomllib
from pathlib import Path

WEIGHTS = {"easy": 1.0, "medium": 1.5, "hard": 3.0, "expert": 6.0}


def main(eval_dir: str) -> None:
    eval_dir = Path(eval_dir)
    folder = next(p for p in eval_dir.parents if (p / "benchmark.yaml").exists())
    tasks = (folder / "tasks").resolve()
    rows = [json.loads(line) for line in (eval_dir / "results.jsonl").read_text().splitlines() if line.strip()]
    scored = []
    for row in rows:
        judge = row.get("judge") if isinstance(row.get("judge"), dict) else {}
        score = judge.get("score", row.get("score"))
        if score is None:
            continue
        task = str(row["id"]).split("#")[0]
        meta = tomllib.loads((tasks / task / "task.toml").read_text()).get("metadata", {})
        scored.append((float(score), WEIGHTS.get(str(meta.get("difficulty", "")).lower(), 1.0)))
    if not scored:
        sys.exit(f"no scored rows in {eval_dir}/results.jsonl")
    plain = sum(s for s, _ in scored) / len(scored)
    weighted = sum(s * w for s, w in scored) / sum(w for _, w in scored)
    print(json.dumps({"tasks": len(scored), "of_rows": len(rows), "mean": round(plain, 4),
                      "difficulty_weighted_mean": round(weighted, 4)}, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
