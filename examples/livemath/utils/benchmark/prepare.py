#!/usr/bin/env python3
"""Write the SkillOpt paper's LiveMath split (arXiv 2605.23904: LiveMathematicianBench, arXiv 2604.01754; 35 train,
17 validation, 125 test) for this example.

    python prepare.py [--data DIR]              # the paper's split, here
    python prepare.py --variant clean          # the shortcut-free set, in clean/

The clean variant. In this dataset the choice "One of the remaining options is correct, but a stronger result can be
proven" is offered only where the theorem itself is withheld, and is then always the correct choice (85 of the
paper's 177 items; the same in every later month): offered, it gives the answer away. The clean set is every item of
the dataset's eight months (2025-11 to 2026-06) at CLEAN_REVISION that does not offer it (345), split 2:1:7 within
each month with seed 42 (the counts by largest remainder) and shuffled as above (val and test with 42, train with
1043). Its ids are `lmc-<month>-<no>`, so they never meet the paper split's `lmb-` ones (the same question has another
choice order there). Written to clean/: tasks.jsonl, splits/, data.json, .private/answers.jsonl.

The split's ids come from github.com/microsoft/SkillOpt at SKILLOPT_COMMIT (data/livemathematicianbench_id_split), the
items from the Hugging Face dataset LiveMathematicianBench/LiveMathematicianBench at its revision HF_REVISION (the
split manifest's source_revision): its four monthly files, downloaded into --data (default
~/.cache/hermit/livemath/<revision>) unless they are there. Each item is read as SkillOpt reads it
(skillopt.envs.livemathematicianbench.dataloader._normalize_item: five choices, the correct one added back as A) and
its choices shuffled as SkillOpt shuffles them (LiveMathematicianBenchDataLoader._shuffle_item_choices, per item from
sha256 of "<seed>:<id>"): validation and test with the run's seed (42), as SkillOpt evaluates them (build_eval_batch);
training with 1043, the seed of SkillOpt's first training batch (seed + epoch * 1000 + batch + 1, its epochs counted
from 1: engine/trainer.py), which SkillOpt draws again every epoch (2043, 3043, 4043; here the same order every
epoch).

Writes here (utils/benchmark/): tasks.jsonl (one row a question: id, question, the text of SkillOpt's task.md for it,
`## Question` and `## Choices`, and task_type, its theorem type; every field public), splits/ (train, val, test and
smoke_*), seed_adapter/ (SkillOpt's initial LiveMath skill as a prompt-only adapter) and data.json; the correct
choices to .private/answers.jsonl.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import urllib.request

HERE = Path(__file__).resolve().parent
SKILLOPT_COMMIT = "79124b37e9a6371e13b753f8bcd7adb1e493ade1"   # the commit Hermit's skillopt dependency pins
HF_REPO = "LiveMathematicianBench/LiveMathematicianBench"
HF_REVISION = "b72450f6ce96c26158d64d945a5d31ef7727be41"
EVAL_SEED, TRAIN_SEED = 42, 1043
CLEAN_REVISION = "6f53c5ff7227633ea954b2847cd590314d582047"   # main on 2026-08-05: eight months
CLEAN_MONTHS = ["202511", "202512", "202601", "202602", "202603", "202604", "202605", "202606"]
CLEAN_SHARES = {"train": 0.2, "val": 0.1}                       # test: the rest
SHORTCUT = "stronger result can be proven"


def fetch(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=120) as response:
        return response.read()


def split_items(name: str) -> list[dict]:
    return json.loads(fetch(f"https://raw.githubusercontent.com/microsoft/SkillOpt/{SKILLOPT_COMMIT}/data/"
                            f"livemathematicianbench_id_split/{name}/items.json"))


def monthly_file(data: Path, source_file: str, revision: str = HF_REVISION) -> Path:
    """The dataset's file at `revision`, downloaded once into `data`."""
    path = data / source_file
    if not path.is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        body = fetch(f"https://huggingface.co/datasets/{HF_REPO}/resolve/{revision}/{source_file}")
        path.with_suffix(".partial").write_bytes(body)
        path.with_suffix(".partial").rename(path)
    return path


def task_id(item_id: str) -> str:
    month, no = item_id.split(":")
    return f"lmb-{month}-{no}"


def write_set(out: Path, rows: list, answers: list, splits: dict, meta: dict) -> None:
    """tasks.jsonl, splits/ (with smoke_*), .private/answers.jsonl and data.json in `out`."""
    out.mkdir(exist_ok=True)
    with open(out / "tasks.jsonl", "w", encoding="utf-8") as f:
        f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    private = out / ".private"
    private.mkdir(mode=0o700, exist_ok=True)
    with open(private / "answers.jsonl", "w", encoding="utf-8") as f:
        f.writelines(json.dumps(a, ensure_ascii=False) + "\n" for a in answers)
    (private / "answers.jsonl").chmod(0o600)
    (out / "splits").mkdir(exist_ok=True)
    for name, ids in splits.items():
        (out / "splits" / f"{name}.txt").write_text("\n".join(ids) + "\n")
    (out / "splits" / "smoke_train.txt").write_text("\n".join(splits["train"][:4]) + "\n")
    (out / "splits" / "smoke_val.txt").write_text("\n".join(splits["val"][:2]) + "\n")
    (out / "splits" / "smoke_test.txt").write_text("\n".join(splits["test"][:2]) + "\n")
    labels = [a["correct_choice"]["label"] for a in answers]
    (out / "data.json").write_text(json.dumps({"answers": str(private / "answers.jsonl"), **meta,
                                               "correct_label_counts": {k: labels.count(k) for k in sorted(set(labels))}},
                                              indent=1))
    print(out.name, {name: len(ids) for name, ids in splits.items()}, "correct labels:",
          {k: labels.count(k) for k in sorted(set(labels))})


def clean(data: Path) -> None:
    """The shortcut-free set (module docstring), in clean/."""
    import random
    from skillopt.envs.livemathematicianbench.dataloader import LiveMathematicianBenchDataLoader, _normalize_item
    from skillopt.envs.livemathematicianbench.rollout import _build_user
    shuffler = LiveMathematicianBenchDataLoader(shuffle_choices=True)
    by_month, digests, dropped = {}, {}, 0
    for month in CLEAN_MONTHS:
        source = f"data/{month}/qa_{month}_final.json"
        path = monthly_file(data, source, CLEAN_REVISION)
        digests[source] = hashlib.sha256(path.read_bytes()).hexdigest()
        items = [_normalize_item(x, row_idx=i, source_path=source)
                 for i, x in enumerate(json.loads(path.read_text(encoding="utf-8")))]
        items = [it for it in items if it["question"] and it["choices"] and it["correct_choice"]["label"]]
        keep = [it for it in items if not any(SHORTCUT in c["text"].lower() for c in it["choices"])]
        dropped += len(items) - len(keep)
        by_month[month] = sorted(keep, key=lambda it: int(it["no"]))
    total = sum(len(v) for v in by_month.values())
    want = {name: round(total * share) for name, share in CLEAN_SHARES.items()}
    rng = random.Random(EVAL_SEED)
    counts = {m: {} for m in by_month}
    for name, n in want.items():                         # largest remainder over the months
        ideal = {m: len(v) * CLEAN_SHARES[name] for m, v in by_month.items()}
        share = {m: int(x) for m, x in ideal.items()}
        for m in sorted(ideal, key=lambda m: (-(ideal[m] - int(ideal[m])), rng.random()))[:n - sum(share.values())]:
            share[m] += 1
        for m in by_month:
            counts[m][name] = share[m]
    rows, answers, splits = [], [], {"train": [], "val": [], "test": []}
    for month, items in by_month.items():
        order = list(items)
        random.Random(f"{EVAL_SEED}:{month}").shuffle(order)
        n_train, n_val = counts[month]["train"], counts[month]["val"]
        for k, item in enumerate(order):
            name = "train" if k < n_train else "val" if k < n_train + n_val else "test"
            item = shuffler._shuffle_item_choices(item, TRAIN_SEED if name == "train" else EVAL_SEED)
            tid = f"lmc-{month}-{item['no']}"
            splits[name].append(tid)
            rows.append({"id": tid, "question": _build_user(item), "task_type": ", ".join(item["theorem_type"]) or
                         "math", "month": month})
            answers.append({"id": tid, "source_id": item["id"], "correct_choice": item["correct_choice"],
                            "choices": item["choices"], "paper_link": item["paper_link"]})
    write_set(HERE / "clean", rows, answers, splits, {
        "data": str(data), "hf_repo": HF_REPO, "hf_revision": CLEAN_REVISION, "months": CLEAN_MONTHS,
        "dropped_with_shortcut": dropped, "split_counts_by_month": counts, "files_sha256": digests})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", type=Path)
    parser.add_argument("--variant", choices=["paper", "clean"], default="paper")
    args = parser.parse_args()
    if args.variant == "clean":
        clean((args.data or Path(f"~/.cache/hermit/livemath/{CLEAN_REVISION}")).expanduser())
        return
    args.data = args.data or Path(f"~/.cache/hermit/livemath/{HF_REVISION}")
    from skillopt.envs.livemathematicianbench.dataloader import LiveMathematicianBenchDataLoader, _normalize_item
    from skillopt.envs.livemathematicianbench.rollout import _build_user

    data = args.data.expanduser()
    shuffler = LiveMathematicianBenchDataLoader(shuffle_choices=True)
    rows, answers, splits, sources = [], [], {}, {}
    for name, seed in (("train", TRAIN_SEED), ("val", EVAL_SEED), ("test", EVAL_SEED)):
        splits[name] = []
        for ref in split_items(name):
            path = monthly_file(data, ref["source_file"])
            if str(path) not in sources:
                raw = json.loads(path.read_text(encoding="utf-8"))
                sources[str(path)] = {
                    (n := _normalize_item(item, row_idx=i, source_path=ref["source_file"]))["id"]: n
                    for i, item in enumerate(raw)}
            item = sources[str(path)].get(ref["id"])
            if item is None or not (item["question"] and item["choices"] and item["correct_choice"]["label"]):
                raise SystemExit(f"{ref['id']} is not a whole item in {ref['source_file']} at {HF_REVISION}")
            item = shuffler._shuffle_item_choices(item, seed)
            tid = task_id(item["id"])
            splits[name].append(tid)
            rows.append({"id": tid, "question": _build_user(item), "task_type": ", ".join(item["theorem_type"]) or
                         "math", "month": item["month"]})
            answers.append({"id": tid, "source_id": item["id"], "correct_choice": item["correct_choice"],
                            "choices": item["choices"], "paper_link": item["paper_link"]})
    with open(HERE / "tasks.jsonl", "w", encoding="utf-8") as f:
        f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    private = HERE / ".private"
    private.mkdir(mode=0o700, exist_ok=True)
    with open(private / "answers.jsonl", "w", encoding="utf-8") as f:
        f.writelines(json.dumps(a, ensure_ascii=False) + "\n" for a in answers)
    (private / "answers.jsonl").chmod(0o600)
    (HERE / "splits").mkdir(exist_ok=True)
    for name, ids in splits.items():
        (HERE / "splits" / f"{name}.txt").write_text("\n".join(ids) + "\n")
    (HERE / "splits" / "smoke_train.txt").write_text("\n".join(splits["train"][:4]) + "\n")
    (HERE / "splits" / "smoke_val.txt").write_text("\n".join(splits["val"][:2]) + "\n")
    (HERE / "splits" / "smoke_test.txt").write_text("\n".join(splits["test"][:2]) + "\n")
    labels = [a["correct_choice"]["label"] for a in answers]
    digests = {p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in sorted(sources)}
    (HERE / "data.json").write_text(json.dumps({
        "answers": str(private / "answers.jsonl"), "data": str(data), "hf_repo": HF_REPO,
        "hf_revision": HF_REVISION, "skillopt_commit": SKILLOPT_COMMIT,
        "files_sha256": {str(Path(p).relative_to(data)): d for p, d in digests.items()},
        "correct_label_counts": {k: labels.count(k) for k in sorted(set(labels))}}, indent=1))

    # SkillOpt's starting skill for LiveMath, as a prompt-only adapter (start_from in the configs)
    import hermit
    import skillopt
    seed = HERE / "seed_adapter"
    if seed.exists():
        shutil.rmtree(seed)
    shutil.copytree(Path(hermit.__file__).parent / "adapter" / "templates" / "prompt_only", seed)
    (seed / "ADAPTER.md").write_text((Path(skillopt.__file__).parent / "envs" / "livemathematicianbench" / "skills" /
                                      "initial.md").read_text())
    print({name: len(ids) for name, ids in splits.items()}, "correct labels:",
          {k: labels.count(k) for k in sorted(set(labels))})


if __name__ == "__main__":
    main()
