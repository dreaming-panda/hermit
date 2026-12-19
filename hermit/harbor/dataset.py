"""A benchmark's task set (Harbor's format) as Hermit data: the rows of `tasks.jsonl`, a lock of the tasks' contents, splits, a download.

A Harbor task is a directory: `task.toml`, `instruction.md`, `environment/` (a Dockerfile or a prebuilt
`docker_image`), `tests/test.sh` writing `/logs/verifier/reward.txt`. A multi-step task adds `[[steps]]` to task.toml
and `steps/<name>/{instruction.md, tests/}`: one environment that lives through every step (a stream).

    python -m hermit.harbor.dataset prepare utils/benchmark.yaml [--force]   # its `dataset:` block, below
    python -m hermit.harbor.dataset download terminal-bench@2.0 --output ~/.cache/hermit/harbor/datasets
    python -m hermit.harbor.dataset index <tasks dir> --out utils/tasks.jsonl [--rollouts 2]
    python -m hermit.harbor.dataset lock <tasks dir> --out utils/dataset.lock [--source terminal-bench@2.0]
    python -m hermit.harbor.dataset check <tasks dir> --lock utils/dataset.lock [--benchmark utils/benchmark.yaml]
    python -m hermit.harbor.dataset splits <tasks dir> --out-dir utils/splits --train 50 --test 39 --seed 0

The rows: one per task, or one per (task, rollout) when `--rollouts k` asks for k independent attempts
(`<task>#<k>`), or one per (task, step) for a multi-step task (`<task>:<step>`); every row carries the task's
directory name as `harbor_task`, its instruction, its timeouts and metadata, and a step row its `step`,
`step_index` (from 1) and `steps` (how many), and the task's resources (`cpus`, `memory_mb`, `storage_mb`, `gpus`)
and network modes (`network`: the agent phase's and the verifier's, as Harbor resolves them: `network_modes`). The
lock records the sha256 of every task directory's contents, so a run can tell that the tasks it scores are the ones
it was prepared with.

`prepare` makes an example's data from the `dataset:` block of its benchmark file (the runner's shared params ignore
the block), everything written beside that file:

    dataset:
      ref: labbench@1.0            # required, name@version: the Harbor registry's (a bare name would be @head)
      data: null                   # where the tasks go (relative to this file; not `tasks`, the link below, nor in
                                   # it); default <root>/<name>@<version> (+<hash> of repo, registry_url,
                                   # registry_path and patch when set), the root $HERMIT_HARBOR_TASKS (a relative
                                   # one under the working directory) or ~/.cache/hermit/harbor-tasks (outside the
                                   # checkout)
      repo: null                   # a git registry's dataset (registry_url, registry_path: Harbor's options too;
                                   # a relative registry_path outside a repo is this file's folder's, as data is);
                                   # with the ref, the tasks' source, recorded in the lock and in the download
      rollouts: 1                  # k > 1: rows <task>#1..k, a task's rows together
      split: {train: 50, val: 31, test: rest, seed: 0}   # task counts (test: rest = what train and val leave), or
                                   # in_sample: train and test are every row; stratify: a task.toml [metadata]
                                   # field (each group's share in every split, largest remainders); group: a
                                   # [metadata] field whose tasks go to one split together (a project, a shared
                                   # fix: whole groups fill train, then val, the rest test; stratified by each
                                   # group's majority stratum with stratify; the sizes approximate, the actual
                                   # ones printed and in splits/)
      smoke: [figqa-0001]          # rows <task>#0 (splits/smoke.txt, in tasks.jsonl too): a smoke trial is never an
                                   # eval trial's row
      view: fields.py:public_task  # optional public row projection for tasks.jsonl, including smoke rows
      patch: patches.py:drop_seed  # fn(tasks_dir) run on the download in its own folder, before it is moved into
                                   # place (and on a reuse: it must be idempotent); it and its file's digest
                                   # recorded in the download and in the lock (with what it returns): a patched set
                                   # is its patch's own
      image_sizes: false           # true: image_sizes.json, the registry's compressed size of each task's prebuilt
                                   # image (`docker manifest inspect`), for the runner's disk gate
      lock_skip: [environment/data/*]   # globs of task files the lock leaves out of every digest (recorded in it):
                                   # data fetched on demand, so the tasks converted without it and with it have the
                                   # same lock (a skeleton checkout's prepare, then a split's tasks with their data)

It writes `tasks` (a link to the task directories), `tasks.jsonl`, `dataset.lock`, `splits/{all,train,val,test,
smoke}.txt` and, with `image_sizes: true`, `image_sizes.json`. Tasks already in the data directory are reused, unless
the `.hermit-source.json` a download leaves there names another source (ref, repo, registry_url, registry_path) or
another patch (its hook and its file's digest; or none where the block has one, or one where it has none), which is
refused before the patch runs on them (tasks put there otherwise are taken as they are); a download is made, and
patched, in a folder of its own, `.<name>.partial` in the data directory when that is there (else `<data>.partial`
beside it), and moved into place once it is whole and patched, so one that stopped part of the way, or whose patch
failed, is never taken for the set (the next prepare removes it), and a second prepare downloading there at the same
time is refused (on a filesystem that keeps file locks). So a patch runs only on a download of its own (and on tasks
put there otherwise): a benchmark of the ref whose patch differs (none, another function, its file edited) has a
default data directory of its own, and a changed patch's set is downloaded anew (the old one is left where it is, for
whatever still names it). The tasks, reused or downloaded, must match the lock beside the benchmark file when there
is one (`check_lock`, and the lock's source and patch): a mismatch is an error unless `--force`. The lock names no
path of this machine, and a prepare that finds the tasks and their source as locked leaves it as it is.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import errno
import fcntl
import fnmatch
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import random
import tomllib
import re
import shutil
import stat
import subprocess
import sys

from hermit.common import load_callable
from hermit.task.directory import (TASK_FILE, is_task, network_modes, resources,  # noqa: F401
                                    rows_of, step_names, task_config, task_dirs)
from hermit.task.task import Task

SKIP_DIRS = {".git", "__pycache__"}
LOCK_SCHEMA = 1
TASKS_ROOT_ENV = "HERMIT_HARBOR_TASKS"                  # the root of every prepared task set (prepare's data default)
TASKS_ROOT = "~/.cache/hermit/harbor-tasks"
HARBOR = "~/.cache/hermit/harbor-venv/bin/harbor"
SPLITS = ("all", "train", "val", "test", "smoke")
DATASET_KEYS = {"ref", "data", "repo", "registry_url", "registry_path", "rollouts", "split", "smoke", "patch", "view",
                "image_sizes", "lock_skip"}
SOURCE_KEYS = ("repo", "registry_url", "registry_path")  # Harbor's options that pick a ref's tasks, besides the ref
SOURCE_FILE = ".hermit-source.json"                      # in a data directory: its download's source and patch


def index(tasks_dir: Path, *, rollouts: int = 1, include: list[str] | None = None) -> list[dict]:
    """The rows of every task under `tasks_dir` (or of those named in `include`)."""
    wanted = set(include) if include else None
    out = []
    for task_dir in task_dirs(tasks_dir):
        if wanted is not None and task_dir.name not in wanted:
            continue
        out.extend(rows_of(task_dir, rollouts=rollouts))
    if wanted is not None:
        missing = wanted - {r["harbor_task"] for r in out}
        if missing:
            raise ValueError(f"not under {tasks_dir}: {sorted(missing)[:5]}")
    return out


# what str.splitlines() ends a line at that JSON leaves unescaped (ensure_ascii=False): hermit.task reads tasks.jsonl
# so, and a raw one in an instruction would split its row
LINE_BREAKS = {"\x85": "\\u0085", "\u2028": "\\u2028", "\u2029": "\\u2029"}


def jsonl_line(row: dict) -> str:
    """One row of a JSONL file Hermit reads with str.splitlines(): JSON with its text as is (ensure_ascii=False), but
    for the characters that end a line there (LINE_BREAKS), escaped, which only a string can hold."""
    text = json.dumps(row, ensure_ascii=False)
    for raw, escaped in LINE_BREAKS.items():
        text = text.replace(raw, escaped)
    return text


def write_jsonl(rows: list[dict], out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(jsonl_line(r) + "\n" for r in rows), encoding="utf-8")


# ---- the lock ----------------------------------------------------------------------------------------------------

def skipped(rel: str, skip=()) -> bool:
    """Whether a task's file (its path relative to the task, posix) is one the lock leaves out (`skip`: globs,
    fnmatch's, matched against that path)."""
    return any(fnmatch.fnmatchcase(rel, str(pattern)) for pattern in skip or ())


def digest(task_dir: Path, skip=()) -> str:
    """sha256 of the task directory's contents: every file's relative path, mode and bytes, in path order (what
    RSIHub's dataset manifests hash too); of the mode only whether the file is executable, as git keeps it (755 or
    644): the group's and others' bits are the umask's at download, not the task's. A link is hashed by its own text,
    as git keeps it, never by what it leads to (a file or a folder outside the task, or none). A file whose relative
    path matches one of `skip`'s globs (dataset.lock_skip: data fetched on demand, which a task converted without it
    lacks) is left out, there or not."""
    task_dir = Path(task_dir)
    h = hashlib.sha256()
    for top, dirs, names in os.walk(task_dir):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in [d for d in dirs if (Path(top) / d).is_symlink()]:   # a link to a folder (os.walk never enters
            rel = (Path(top) / name).relative_to(task_dir).as_posix()      # it)
            h.update(f"{rel}\0link\0{os.readlink(Path(top) / name)}\0".encode())
        for name in sorted(names):
            path = Path(top) / name
            if name.endswith(".pyc"):
                continue
            rel = path.relative_to(task_dir).as_posix()
            if skip and skipped(rel, skip):
                continue
            if path.is_symlink():                                          # a link to a file, or to nothing
                h.update(f"{rel}\0link\0{os.readlink(path)}\0".encode())
                continue
            mode = 0o755 if path.stat().st_mode & stat.S_IXUSR else 0o644
            h.update(f"{rel}\0{mode:o}\0".encode())
            h.update(path.read_bytes())
            h.update(b"\0")
    return h.hexdigest()


def lock_of(tasks_dir: Path, *, source: dict | None = None, skip=()) -> dict:
    """The lock of the tasks under `tasks_dir`: each one's digest, their source and when they were locked; no path of
    this machine (a lock is committed beside its benchmark file). With `skip` (globs of files left out of each
    digest), the lock records them, and check_lock leaves the same files out."""
    skip = sorted({str(p) for p in skip or ()})
    tasks = {t.name: digest(t, skip) for t in task_dirs(tasks_dir)}
    return {"schema": LOCK_SCHEMA, "source": source or {},
            "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            **({"skip": skip} if skip else {}), "tasks": tasks}


def _locked_as(lock) -> dict | None:
    """What a lock says of its tasks and their source: all of it but when it was made and what the patch said on its
    run (an idempotent patch run again on a reuse says it changed nothing)."""
    if not isinstance(lock, dict):
        return None
    out = {k: v for k, v in lock.items() if k != "created"}
    source = out.get("source")
    if isinstance(source, dict) and isinstance(source.get("patch"), dict):
        out["source"] = {**source, "patch": {k: v for k, v in source["patch"].items() if k != "said"}}
    return out


def check_lock(tasks_dir: Path, lock_path: Path, skip=None) -> list[str]:
    """What differs between the tasks on disk and the lock: missing, added and changed tasks; or that the lock is
    unreadable (a file that cannot be read, JSON nested past the parser's depth, JSON too that is no object with the
    tasks' digests). `skip`: the benchmark's lock_skip, the files left out of each digest; the lock's own skip list is
    never taken on trust: one that is not `skip` is a problem (None: a lock that skips nothing)."""
    try:
        lock = json.loads(Path(lock_path).read_text())
        if not isinstance(lock, dict) or not isinstance(lock.get("tasks") or {}, dict):
            raise ValueError("not an object with the tasks' digests")
    except (OSError, ValueError, RecursionError) as exc:
        return [f"lock unreadable: {exc}"]
    recorded = lock.get("tasks") or {}
    locked_skip = lock.get("skip") or []
    if not isinstance(locked_skip, list):
        return ["lock unreadable: its skip is not a list of globs"]
    skip = sorted({str(g) for g in skip or ()})
    problems = []
    if sorted({str(g) for g in locked_skip}) != skip:
        problems.append(f"the lock leaves {sorted(locked_skip)} out of its digests, the benchmark's lock_skip {skip}")
    present = {t.name: t for t in task_dirs(tasks_dir)}
    problems += [f"task missing on disk: {n}" for n in sorted(set(recorded) - set(present))]
    problems += [f"task not in the lock: {n}" for n in sorted(set(present) - set(recorded))]
    for name in sorted(set(recorded) & set(present)):
        if digest(present[name], skip) != recorded[name]:
            problems.append(f"task changed since the lock: {name}")
    return problems


# ---- splits ------------------------------------------------------------------------------------------------------

def split(tasks_dir: Path, *, train: int, test, seed: int = 0, val: int = 0,
          stratify: str | None = None, group: str | None = None) -> dict[str, list[str]]:
    """A deterministic split of the task names: shuffled with `seed`, the first `train` for training, then `val`,
    then `test` (a number, or "rest": every task train and val leave). Rows of one task (its rollouts, its steps) go
    together; `index` expands names to rows. With `stratify`, a field of task.toml's [metadata] (a category): each
    group of tasks that share its value gives train and val their share of it (largest remainders, the same totals),
    so that no group is left out of a split by chance. With `group`, another [metadata] field (a project, a shared
    fix): the tasks that share its value go to one split together (group_split); the sizes are then approximate."""
    names = [t.name for t in task_dirs(tasks_dir)]
    train, val = _count(train, "train"), _count(val or 0, "val")
    test = len(names) - train - val if str(test) == "rest" else _count(test, "test")
    if test < 0 or train < 0 or val < 0 or train + val + test > len(names):
        raise ValueError(f"{train}+{val}+{test} tasks asked for, {len(names)} present")
    if group:
        meta = {name: _metadata(Path(tasks_dir) / name) for name in names}
        return group_split(names, {n: m.get(group) for n, m in meta.items()},
                           {n: m.get(stratify) for n, m in meta.items()} if stratify else None,
                           train=train, val=val, test=None if str(test) == "rest" else test, seed=seed)
    rng = random.Random(seed)
    if not stratify:
        rng.shuffle(names)
        return {"train": sorted(names[:train]), "val": sorted(names[train:train + val]),
                "test": sorted(names[train + val:train + val + test])}
    groups: dict[str, list[str]] = {}
    for name in sorted(names):
        groups.setdefault(str(_metadata(Path(tasks_dir) / name).get(stratify, "")), []).append(name)
    for key in sorted(groups):
        rng.shuffle(groups[key])
    total = len(names)
    taken = {key: 0 for key in groups}
    parts = {}
    for part, want in (("train", train), ("val", val), ("test", test)):
        share = _shares({k: len(v) - taken[k] for k, v in groups.items()},
                        {k: len(v) * want / total for k, v in groups.items()}, want, rng)
        parts[part] = sorted(n for k, v in groups.items() for n in v[taken[k]:taken[k] + share[k]])
        for k in groups:
            taken[k] += share[k]
    return parts


def group_split(names: list[str], groups: dict, strata: dict | None, *, train: int, val: int, test: int | None,
                seed: int = 0) -> dict[str, list[str]]:
    """Whole groups to splits: the tasks whose `groups` value (a [metadata] field: a project, a shared fix) is the same
    go to one split together (values compared as text: 1 and "1" are one group); a task with no value (missing or
    empty) is a group of its own. The groups, in a seeded
    order (sorted by value, then shuffled with `seed`), fill train, then val, and the rest go to test (`test` None),
    or to test up to its count (a number; the groups left over are in no split). A group is taken by a split while
    taking it leaves the split's count no farther from its target than not taking it, so the sizes are approximate:
    off by less than the largest group's size at most, and the caller reports the actual ones. With `strata` (each
    task's [metadata] stratum, as `stratify`), a group's stratum is its tasks' most common one (a tie: the smallest
    value), and each stratum fills its own share of every target (its tasks' share of all, largest remainders), so
    that every stratum is in every split it is large enough for. A split with a positive target that no stratum's
    groups fit (each group over twice its stratum's share) is filled again without strata; one still empty raises
    ValueError. Deterministic: the same tasks, values and seed give the same split."""
    members: dict[str, list[str]] = {}
    for name in sorted(names):
        value = groups.get(name)
        key = f"group:{value}" if value not in (None, "") else f"task:{name}"
        members.setdefault(key, []).append(name)
    rng = random.Random(seed)
    order = sorted(members)
    rng.shuffle(order)
    if strata is None:
        by_stratum = {"": order}
    else:
        by_stratum = {}
        for key in order:
            counts: dict[str, int] = {}
            for name in members[key]:
                value = str(strata.get(name) if strata.get(name) is not None else "")
                counts[value] = counts.get(value, 0) + 1
            top = min(counts, key=lambda v: (-counts[v], v))
            by_stratum.setdefault(top, []).append(key)
    wants = {"train": train, "val": val, "test": test}
    parts = _fill_groups(members, by_stratum, wants, len(names), rng)
    empty = [k for k, want in wants.items() if want and not parts[k]]
    if empty and strata is not None:                     # a stratum's share too small for any of its groups
        parts = _fill_groups(members, {"": order}, wants, len(names), random.Random(seed))
        empty = [k for k, want in wants.items() if want and not parts[k]]
    if empty:
        largest = max(len(v) for v in members.values())
        raise ValueError(f"the grouped split leaves {', '.join(empty)} empty: no group fits its target "
                         f"({', '.join(f'{k} {wants[k]}' for k in empty)}; the largest group has {largest} tasks): "
                         "ask for more tasks there, or group by a finer field")
    return {k: sorted(v) for k, v in parts.items()}


def _fill_groups(members: dict, by_stratum: dict, wants: dict, total: int, rng) -> dict[str, list[str]]:
    """group_split's fill: each stratum's groups, in order, to train, then val, then test (each its share of the
    targets; test None: the rest), a group taken while it leaves the split no farther from its share's target."""
    sizes = {s: sum(len(members[k]) for k in keys) for s, keys in by_stratum.items()}
    targets = {}
    for part, want in wants.items():
        if want is None:
            continue
        targets[part] = _shares(dict(sizes), {s: n * want / total for s, n in sizes.items()}, want, rng) \
            if total else {s: 0 for s in sizes}
    parts: dict[str, list[str]] = {"train": [], "val": [], "test": []}
    for stratum in sorted(by_stratum):
        taken = {"train": 0, "val": 0, "test": 0}
        for key in by_stratum[stratum]:
            size = len(members[key])
            for part in ("train", "val", "test"):
                if part not in targets:                  # test: rest, what train and val leave
                    parts[part].extend(members[key])
                    break
                target = targets[part][stratum]
                if abs(taken[part] + size - target) <= abs(taken[part] - target) and taken[part] < target:
                    parts[part].extend(members[key])
                    taken[part] += size
                    break
    return parts


def _metadata(task: Path) -> dict:
    """A task's task.toml [metadata] ({} when it has none)."""
    try:
        return tomllib.loads((task / "task.toml").read_text(encoding="utf-8")).get("metadata") or {}
    except (OSError, tomllib.TOMLDecodeError):
        return {}


def _shares(left: dict, ideal: dict, want: int, rng) -> dict:
    """`want` tasks over the groups: each its ideal share's whole part (no more than it has left), then one more to the
    largest remainders (ties in a seeded order) until `want` is reached."""
    share = {k: min(left[k], int(ideal[k])) for k in left}
    order = sorted(left, key=lambda k: (-(ideal[k] - int(ideal[k])), rng.random()))
    while sum(share.values()) < want:
        grew = False
        for k in order:
            if sum(share.values()) >= want:
                break
            if share[k] < left[k]:
                share[k] += 1
                grew = True
        if not grew:
            break
    return share


def _count(value, what: str) -> int:
    """A split's number of tasks, a whole one: a fraction (0.8) would be cut to a whole number, unsaid."""
    whole = isinstance(value, int) or isinstance(value, float) and value.is_integer() or \
        isinstance(value, str) and value.strip().isdigit()
    if isinstance(value, bool) or not whole:
        raise ValueError(f"dataset.split's {what} is a whole number of tasks, not {value!r}")
    return int(value)


def ids_for(rows: list[dict], names: list[str]) -> list[str]:
    """The row ids of the named tasks, in the rows' order (a stream's steps stay in order)."""
    wanted = set(names)
    return [r["id"] for r in rows if r["harbor_task"] in wanted]


# ---- download ----------------------------------------------------------------------------------------------------

def download(ref: str, output: Path, *, harbor: str, repo: str | None = None, registry_url: str | None = None,
             registry_path: str | None = None, overwrite: bool = False) -> Path:
    """`harbor datasets download <ref>` into `output` (export mode: `<output>/<dataset name>/<task>/`); the dataset
    directory. `ref` is `name@version` of the legacy registry, or with `repo` a git registry's dataset."""
    output = Path(output).expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)
    cmd = [harbor, "datasets", "download", ref, "-o", str(output), "--export"]
    if repo:
        cmd += ["--repo", repo]
    if registry_url:
        cmd += ["--registry-url", registry_url]
    if registry_path:
        cmd += ["--registry-path", registry_path]
    if overwrite:
        cmd.append("--overwrite")
    before = {p.name for p in output.iterdir() if p.is_dir()}
    run = subprocess.run(cmd, capture_output=True, text=True)
    if run.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd)} failed ({run.returncode}): {(run.stderr or run.stdout).strip()[-2000:]}")
    name = ref.partition("@")[0].rsplit("/", 1)[-1]
    candidates = [output / name] + [p for p in output.iterdir() if p.is_dir() and p.name not in before]
    for candidate in candidates:
        if candidate.is_dir() and task_dirs(candidate):
            return candidate
    raise RuntimeError(f"harbor downloaded nothing recognisable into {output}: {run.stdout.strip()[-800:]}")


# ---- prepare: an example's data from its benchmark file -------------------------------------------------------------

def smoke_rows(tasks_dir: Path, names: list[str]) -> list[dict]:
    """The smoke rows of the named tasks: each task's rows (a multi-step task's steps) as rollout 0, `<id>#0`. An
    unknown name is an error (a smoke run of nothing would pass)."""
    present = {t.name: t for t in task_dirs(tasks_dir)}
    unknown = [n for n in names if n not in present]
    if unknown:
        raise ValueError(f"smoke names tasks not under {tasks_dir}: {unknown}")
    twice = sorted({n for n in names if names.count(n) > 1})
    if twice:
        raise ValueError(f"smoke names each task once, and {twice} more than once (its rows would be written twice)")
    out = []
    for name in names:
        for row in rows_of(present[name]):
            out.append({**row, "id": f"{row['id']}#0", "rollout": 0})
    return out


def manifest_size(text: str, *, os_name: str = "linux", arch: str = "amd64") -> int | None:
    """An image's compressed size (its layers' bytes) from `docker manifest inspect -v`: one manifest, or a list of
    one per platform (this machine's, linux/amd64, taken)."""
    try:
        data = json.loads(text)
    except ValueError:
        return None
    entries = data if isinstance(data, list) else [data]

    def platform(entry):
        p = (entry.get("Descriptor") or {}).get("platform") or {}
        return p.get("os"), p.get("architecture")
    chosen = next((e for e in entries if isinstance(e, dict) and platform(e) == (os_name, arch)), None)
    if chosen is None and len(entries) == 1 and isinstance(entries[0], dict):
        chosen = entries[0]
    if chosen is None:
        return None
    manifest = chosen.get("SchemaV2Manifest") or chosen.get("OCIManifest") or chosen
    layers = manifest.get("layers") if isinstance(manifest, dict) else None
    if not isinstance(layers, list) or not layers:
        return None
    return sum(int(layer.get("size") or 0) for layer in layers if isinstance(layer, dict))


def docker_manifest(image: str) -> str:
    """`docker manifest inspect -v <image>`'s output (the registry's manifest; nothing is pulled)."""
    run = subprocess.run(["docker", "manifest", "inspect", "-v", image], capture_output=True, text=True, timeout=120)
    if run.returncode != 0:
        raise RuntimeError((run.stderr or run.stdout).strip()[-300:])
    return run.stdout


def image_sizes(tasks_dir: Path, *, inspect=docker_manifest, log=None, known: dict | None = None) -> dict:
    """{image: compressed bytes} of every task's prebuilt image (task.toml's docker_image), from the registry's
    manifest (`inspect`: image -> `docker manifest inspect -v`'s text); an image whose manifest cannot be read keeps
    its size in `known` (the file written before), else is left out, and said."""
    say = log or (lambda m: print(m, file=sys.stderr))
    out: dict = {"_comment": "compressed bytes of each task's prebuilt image (docker manifest inspect -v, "
                             "linux/amd64): the runner's disk gate keeps 2.5x this free for an image not pulled yet"}
    images = sorted({str(img) for img in ((task_config(t).get("environment") or {}).get("docker_image")
                                           for t in task_dirs(tasks_dir)) if img})
    for image in images:
        try:
            size = manifest_size(inspect(image))
            why = None if size is not None else "no linux/amd64 layers in its manifest"
        except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
            size, why = None, str(exc)
        if size is None:
            earlier = (known or {}).get(image)
            kept = isinstance(earlier, int) and not isinstance(earlier, bool)
            say(f"image_sizes: {image}: {why}" + ("; its earlier size kept" if kept else ""))
            if not kept:
                continue
            size = earlier
        out[image] = size
    return out


def load_patch(spec: str, base: Path):
    """The function `file.py:fn` names (the file relative to `base`, the benchmark file's directory), and the file's
    sha256."""
    file, sep, name = str(spec).rpartition(":")
    if not sep or not file.endswith(".py") or not name.isidentifier():
        raise ValueError(f"dataset.patch is file.py:function, not {spec!r}")
    path = (Path(base) / file).resolve()
    module_spec = importlib.util.spec_from_file_location(f"hermit_dataset_patch_{path.stem}", path)
    if module_spec is None or not path.is_file():
        raise ValueError(f"dataset.patch: no file {path}")
    module = importlib.util.module_from_spec(module_spec)
    written, sys.dont_write_bytecode = sys.dont_write_bytecode, True     # no __pycache__ beside the benchmark file
    try:
        module_spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = written
    fn = getattr(module, name, None)
    if not callable(fn):
        raise ValueError(f"dataset.patch: {path} has no function {name}")
    return fn, hashlib.sha256(path.read_bytes()).hexdigest()


def dataset_block(benchmark: Path) -> dict:
    """The `dataset:` block of a benchmark file, checked: its keys known, its ref name@version."""
    import yaml
    data = yaml.safe_load(Path(benchmark).read_text()) or {}
    block = data.get("dataset") if isinstance(data, dict) else None
    if not isinstance(block, dict):
        raise ValueError(f"{benchmark} has no dataset: block")
    unknown = set(block) - DATASET_KEYS
    if unknown:
        raise ValueError(f"dataset: unknown keys {sorted(unknown)}; known: {sorted(DATASET_KEYS)}")
    ref = str(block.get("ref") or "")
    name, _, version = ref.partition("@")
    if not name or not version or version in ("head", "latest"):
        raise ValueError(f"dataset.ref is name@version, a version the registry keeps, not {ref!r} (a bare name is "
                         "the registry's @head, which moves)")
    split_spec = block.get("split", "in_sample")
    if split_spec != "in_sample" and not (isinstance(split_spec, dict) and set(split_spec) <= {"train", "val", "test",
                                                                                                   "seed", "stratify",
                                                                                                   "group"}
                                          and "train" in split_spec and "test" in split_spec):
        raise ValueError("dataset.split is in_sample or {train, val, test (a number or rest), seed, stratify (a "
                         "task.toml [metadata] field), group (a [metadata] field whose tasks stay in one split)}")
    _lock_skip(block)
    return block


def data_dir(ref: str, data=None, base: Path | None = None, *, follow: bool = True, source: dict | None = None) -> Path:
    """Where a task set is kept: `data` (a relative one under `base`, the benchmark file's folder for the block's own,
    else under the working directory), else <root>/<name>@<version> under $HERMIT_HARBOR_TASKS (or TASKS_ROOT), with
    `+<hash>` of the `source`'s registry options and patch when it names any (another registry's set of the ref is not
    this one, nor is a set another patch, or none, was run on); its links followed, or with `follow` false as it is
    spelled (made absolute)."""
    if data:
        filled = os.path.expandvars(str(data))
        left = re.search(r"\$(?:\{\w+\}|\w+)", filled)          # expandvars leaves one unset as it is spelled
        if left:
            raise ValueError(f"the data directory {data} names {left.group(0)}, which is not set")
        path = Path(filled).expanduser()
        path = Path(base) / path if base is not None else path
    else:
        name = re.sub(r"[^A-Za-z0-9_.@-]", "_", ref)
        options = {k: str(v) for k, v in (source or {}).items() if k in SOURCE_KEYS and v}
        if (source or {}).get("patch"):                  # its hook and its file's digest; an unpatched set's name stays
            options["patch"] = source["patch"]
        if options:
            name += "+" + hashlib.sha256(json.dumps(options, sort_keys=True).encode()).hexdigest()[:12]
        path = Path(os.environ.get(TASKS_ROOT_ENV) or TASKS_ROOT).expanduser() / name
    return path.resolve() if follow else path.absolute()


def source_of(block: dict) -> dict:
    """Where a benchmark's tasks come from: its ref and the registry options that pick them, each when set."""
    return {"ref": str(block["ref"]), **{k: str(block[k]) for k in SOURCE_KEYS if block.get(k)}}


def registry_path(block: dict, base: Path) -> str | None:
    """The block's registry_path as Harbor is given it: a relative one outside a git registry (no `repo`) is `base`'s,
    the benchmark file's folder (a registry.json kept beside it), as `data` is; a repo's is the repo's own, and an
    absolute one, or one under `~`, is as it is."""
    path = block.get("registry_path")
    if not path or block.get("repo"):
        return str(path) if path else None
    spelled = os.path.expanduser(str(path))
    return spelled if Path(spelled).is_absolute() else str(Path(base) / spelled)


def lock_source(source: dict) -> dict:
    """A source as dataset.lock records it, naming no path of this machine: a registry_path of this machine (no
    `repo`, and absolute or under `~`) by its file name alone, `<local>/registry.json` (the download's own record,
    in the data directory, keeps the path); a repo's, or a relative one, as it is spelled."""
    out = dict(source)
    path = str(out.get("registry_path") or "")
    if path and not out.get("repo") and (path.startswith("~") or Path(path).is_absolute()):
        out["registry_path"] = f"<local>/{Path(os.path.expanduser(path)).name}"
    return out


def _check_source(data: Path, tasks: Path, origin: dict) -> None:
    """A ValueError when the tasks in the data directory are not `origin`'s, the source they came from and the patch
    run on them (another source's, another patch's, or none where `origin` names one, or one where it names none): as
    a download recorded them in `<data>/.hermit-source.json` (tasks put there otherwise, with no such file, are taken
    as they are). A data directory that is the set's own directory in another one's download (its tasks right in it)
    is that download's: its marker is beside it."""
    marker = next((m for m in (data / SOURCE_FILE, Path(tasks).parent / SOURCE_FILE) if os.path.lexists(m)), None)
    if marker is None:
        return
    try:
        came = json.loads(marker.read_text())
    except FileNotFoundError:
        return
    except (OSError, ValueError, RecursionError) as exc:
        raise ValueError(f"{marker} cannot be read ({exc}): remove it if the tasks at {tasks} are {origin}'s") from exc
    if came != origin:
        raise ValueError(f"the tasks at {tasks} were downloaded from {came}, the benchmark names {origin}: name "
                         f"another data directory (dataset.data, --data), or remove {marker} if they are the same "
                         "tasks")


def _in_link(data: Path, link: Path) -> bool:
    """Whether the data directory `data` (absolute, as spelled) is `link` or in it: as spelled, each part with the
    folders above it resolved but not itself (a path read through the link would follow wherever the last prepare
    pointed it), or once resolved."""
    spelled = (p.parent.resolve() / p.name for p in (data, *data.parents) if p.name not in ("", ".."))
    return link in spelled or data.resolve().is_relative_to(link)


def _tasks_in(data: Path, ref: str) -> Path | None:
    name = ref.partition("@")[0].rsplit("/", 1)[-1]
    for candidate in (data / name, data):
        if candidate.is_dir() and task_dirs(candidate):
            return candidate
    return None


def _refuse_in_the_way(there: Path, ref: str) -> None:
    """A ValueError naming what is at `there` (a data directory, or an entry in one), when a download of `ref` may not
    replace it: only an empty directory can be replaced."""
    if os.path.lexists(there) and (there.is_symlink() or not there.is_dir() or any(there.iterdir())):
        raise ValueError(f"{there} holds none of {ref}'s tasks and is in the way of its download: move it away")


@contextmanager
def _downloading(partial: Path, ref: str):
    """Held while `ref` is downloaded into `partial`: an flock of `<partial>.lock`, so a second prepare downloading
    there at the same time is refused (a ValueError) instead of removing what the first one has downloaded so far; the
    file is removed when the download is done with (one that a prepare which was killed left is taken over). On a
    filesystem that keeps no file locks the download goes ahead unguarded, as it did before."""
    lock = partial.with_name(partial.name + ".lock")
    while True:
        fd = os.open(lock, os.O_RDWR | os.O_CREAT, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(fd)
            raise ValueError(f"another prepare is downloading {ref} into {partial}: wait for it to end, then prepare "
                             "again") from None
        except OSError as exc:                           # NFS without its lock daemon, Lustre without flock
            if exc.errno not in (errno.ENOLCK, errno.ENOSYS, errno.EOPNOTSUPP):
                os.close(fd)
                raise
            break
        try:
            if os.path.samestat(os.fstat(fd), os.stat(lock)):
                break
        except FileNotFoundError:
            pass
        os.close(fd)                                     # removed by the prepare that just ended: the new file's lock
    try:
        yield
    finally:
        lock.unlink(missing_ok=True)
        os.close(fd)


def _download_whole(get, ref: str, data: Path) -> Path:
    """`get(ref, output)` (the tasks' directory under output) into a partial download's folder, an earlier one (a
    download that stopped) removed first, then moved to `data` once it returned: Harbor copies a dataset into its
    output a group of tasks at a time, and a data directory that holds tasks is reused as the whole set. The folder is
    `<data>/.<name>.partial` when `data` is there: on its filesystem and writable wherever `data` is (beside a data
    directory that is a mount point a download is on another filesystem, whose entries cannot be renamed into it, and
    beside one in a folder of others' none can be made), and never taken for a task by a listing of them (it holds the
    set's directory, no task.toml); else `<data>.partial` beside it, renamed to `data`. One prepare at a time
    downloads into it (_downloading). What is in the way, `data` itself when it is no directory (a file), or in `data`
    an entry of the download's name that is no empty directory (a directory holding none of the set's tasks, a file, a
    link), is never replaced: a ValueError names it, to be moved away, before the download when it is `data` itself or
    at `<data>/<name>`, the set's own directory (the name _tasks_in looks at and all Harbor's export writes), else once
    the download returned. The tasks' directory."""
    name = ref.partition("@")[0].rsplit("/", 1)[-1]
    if not data.is_dir():                                # data itself no directory (a file): in the way too
        _refuse_in_the_way(data, ref)
    _refuse_in_the_way(data / name, ref)                 # before anything is downloaded
    if data.is_dir():
        partial = data / f".{name}.partial"
    else:
        partial = data.with_name(data.name + ".partial")
        data.parent.mkdir(parents=True, exist_ok=True)
    with _downloading(partial, ref):
        if partial.is_dir() and not partial.is_symlink():
            shutil.rmtree(partial)
        elif os.path.lexists(partial):
            partial.unlink()
        tasks = Path(get(ref, partial)).resolve().relative_to(partial.resolve())
        if data.is_dir():                                # there already, with no tasks of the set: moved into it
            entries = sorted(partial.iterdir())
            for entry in entries:
                if entry.name != SOURCE_FILE or os.path.isdir(data / entry.name):    # a marker of none: replaced
                    _refuse_in_the_way(data / entry.name, ref)
            for entry in entries:
                os.replace(entry, data / entry.name)
            partial.rmdir()
        else:
            os.replace(partial, data)
    return data / tasks


def _lock_skip(block: dict) -> list[str]:
    """dataset.lock_skip: a list of globs (or one), checked."""
    skip = block.get("lock_skip") or []
    skip = [skip] if isinstance(skip, str) else skip
    if not isinstance(skip, list) or not all(isinstance(p, str) and p for p in skip):
        raise ValueError("dataset.lock_skip is a list of globs of task files (relative to a task's directory)")
    return skip


def _write_ids(path: Path, ids: list[str]) -> None:
    path.write_text("".join(i + "\n" for i in ids))


def _patched(fn, hook: str, tasks: Path):
    """What the block's patch `fn` (`hook`, file.py:function) says, run on the tasks at `tasks`: an OSError it raises
    (a file a task lacks) is a ValueError naming the patch, the command's error, never taken for the download's."""
    try:
        return fn(tasks)
    except OSError as exc:
        raise ValueError(f"dataset.patch {hook} failed on the tasks at {tasks}: {exc}") from exc


def prepare(benchmark: Path, *, force: bool = False, harbor: str = HARBOR, data=None, rollouts: int | None = None,
            download_fn=None, inspect=docker_manifest, log=None) -> dict:
    """An example's data from its benchmark file's `dataset:` block (the module's docstring); what was written.
    `download_fn(ref, output) -> tasks dir` replaces Harbor's download (a test's)."""
    say = log or print
    benchmark = Path(benchmark).resolve()
    here = benchmark.parent
    block = dataset_block(benchmark)
    ref = str(block["ref"])
    origin = source_of(block)                            # and the patch: a patched set is that patch's own
    patch = None
    if block.get("patch"):
        patch, sha = load_patch(block["patch"], here)
        origin["patch"] = {"hook": str(block["patch"]), "sha256": sha}
    spelled = data_dir(ref, data, follow=False) if data else \
        data_dir(ref, block.get("data"), base=here, follow=False, source=origin)
    link = here / "tasks"                                # the link to the tasks prepare writes (below)
    if _in_link(spelled, link):                          # where the link goes: refused before a download or a reuse
        raise ValueError(f"the data directory {spelled} is the link prepare writes to the tasks ({link}) or in it: "
                         "name another")
    if link.exists() and not link.is_symlink():          # what is there instead of the link: refused alike
        what = "a directory" if link.is_dir() else "a file"
        raise ValueError(f"{link} is {what} of its own, not the link prepare writes: move it away")
    data = spelled.resolve()
    rollouts = int(rollouts or block.get("rollouts") or 1)
    lock_path = here / "dataset.lock"
    tasks = _tasks_in(data, ref)
    reused = tasks is not None
    said = None                                          # what the patch said, on the download or on the reuse
    if reused:                                           # another registry's download of the ref, or another patch's,
        _check_source(data, tasks, origin)               # is not these tasks: refused before the patch runs on them
        if patch:
            said = _patched(patch, origin["patch"]["hook"], tasks)
    else:
        get = download_fn or (lambda r, out: download(r, out, harbor=str(Path(os.path.expanduser(harbor))),
                                                      repo=block.get("repo"), registry_url=block.get("registry_url"),
                                                      registry_path=registry_path(block, here)))

        def fetch(r, out):                               # patched in the download's own folder, before it is moved
            nonlocal said                                # into place, and marked there (beside the set's directory,
            where = get(r, out)                          # never in a task's): a set in the data directory is whole,
            if patch:                                    # patched and marked
                said = _patched(patch, origin["patch"]["hook"], where)
            if not is_task(Path(out)):
                (Path(out) / SOURCE_FILE).write_text(json.dumps(origin, sort_keys=True) + "\n")
            return where
        try:
            tasks = _download_whole(fetch, ref, data)
        except OSError as exc:                           # a folder this user cannot write in, a lock another user owns
            raise ValueError(f"{ref} could not be downloaded into {data}: {exc}") from exc
    source: dict = lock_source(origin)                   # as the lock records it, with what the patch said
    if patch and said not in (None, ""):
        source["patch"] = {**origin["patch"], "said": str(said)}
    previous = None                                      # the lock as it is, when there is one
    if lock_path.is_file():                              # the tasks a run was prepared with: still these?
        problems = check_lock(tasks, lock_path, _lock_skip(block))
        try:
            previous = json.loads(lock_path.read_text())
        except (OSError, ValueError, RecursionError):
            pass                                         # unreadable: check_lock said so
        locked = (previous.get("source") if isinstance(previous, dict) else None) or {}
        if not isinstance(locked, dict):
            problems.append("lock unreadable: its source is not an object")
            locked = {}
        if locked.get("ref") not in (None, ref):
            problems.insert(0, f"the lock is of {locked.get('ref')}, the benchmark names {ref}")
        elif locked.get("ref") is not None and any(locked.get(k) != source.get(k) for k in SOURCE_KEYS):
            named = {k: locked.get(k) for k in ("ref", *SOURCE_KEYS) if locked.get(k)}
            ours = {k: v for k, v in source.items() if k in ("ref", *SOURCE_KEYS)}
            problems.insert(0, f"the lock is of {named}, the benchmark names {ours}")
        def hook(src):                                   # the patch's identity (what it said on this run aside)
            patch = src.get("patch")
            return {k: patch.get(k) for k in ("hook", "sha256")} if isinstance(patch, dict) else patch
        if hook(locked) != hook(source):
            problems.append("the lock's patch is not the benchmark's")
        if problems and not force:
            raise ValueError(f"the tasks at {tasks} are not the ones {lock_path} locked (--force locks them anew): "
                             + "; ".join(problems[:10]))
    # the rows, the lock, the splits and the image sizes, all made before any is written: one refused (a split asking
    # for more tasks than there are, a smoke task named twice, a task.toml that cannot be read) leaves the link and
    # every file as they were
    rows = index(tasks, rollouts=rollouts)
    smoke = smoke_rows(tasks, [str(n) for n in block.get("smoke") or []])
    public_rows = rows + smoke
    if block.get("view"):
        view = load_callable(str(block["view"]), here)
        public_rows = [{"id": row["id"], **Task.from_row(row).with_view(view).row()} for row in public_rows]
    lock = lock_of(tasks, source=source, skip=_lock_skip(block))
    ids = [r["id"] for r in rows]
    parts = {"all": ids, "smoke": [r["id"] for r in smoke]}
    split_spec = block.get("split", "in_sample")
    if split_spec == "in_sample":
        parts.update(train=ids, val=[], test=ids)
    else:
        names = split(tasks, train=split_spec["train"], val=split_spec.get("val", 0), test=split_spec["test"],
                      seed=int(split_spec.get("seed", 0)), stratify=split_spec.get("stratify"),
                      group=split_spec.get("group"))
        parts.update({k: ids_for(rows, v) for k, v in names.items()})
    sizes = None
    if block.get("image_sizes"):
        try:                                             # the sizes written before, for an image not read anew
            known = json.loads((here / "image_sizes.json").read_text())
        except (OSError, ValueError, RecursionError):
            known = {}
        sizes = image_sizes(tasks, inspect=inspect, log=say, known=known if isinstance(known, dict) else {})
    if link.is_symlink():
        link.unlink()
    link.symlink_to(tasks, target_is_directory=True)
    write_jsonl(public_rows, here / "tasks.jsonl")
    if _locked_as(previous) != _locked_as(lock):         # the same tasks from the same source: the lock left as it is
        lock_path.write_text(json.dumps(lock, indent=1) + "\n")
    splits = here / "splits"
    splits.mkdir(exist_ok=True)
    for name in SPLITS:
        _write_ids(splits / f"{name}.txt", parts[name])
    written = {"tasks": str(tasks), "rows": len(rows), "smoke": len(smoke), "reused": reused,
               "splits": {k: len(v) for k, v in parts.items()}}
    if sizes is not None:
        (here / "image_sizes.json").write_text(json.dumps(sizes, indent=1) + "\n")
        written["image_sizes"] = len(sizes) - 1
    say(f"{len(rows)} rows of {len(lock['tasks'])} tasks from {ref} at {tasks}"
        f"{' (reused)' if reused else ''}; splits: {written['splits']}")
    return written


# ---- command line ------------------------------------------------------------------------------------------------

def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="A benchmark's task set (Harbor's format) as Hermit data.")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("prepare", help="an example's data from its benchmark file's dataset: block")
    p.add_argument("benchmark", type=Path)
    p.add_argument("--force", action="store_true", help="re-lock tasks that differ from the lock")
    p.add_argument("--harbor", default=HARBOR)
    p.add_argument("--data", help="where the tasks go (default: the block's data, else $HERMIT_HARBOR_TASKS/<ref>, "
                                  "+<hash> of its registry options and patch when it sets any)")
    p.add_argument("--rollouts", type=int, help="rows per task (default: the block's rollouts)")
    p = sub.add_parser("download", help="harbor datasets download <ref> into --output")
    p.add_argument("ref")
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--harbor", default=HARBOR)
    p.add_argument("--repo")
    p.add_argument("--registry-url")
    p.add_argument("--registry-path")
    p.add_argument("--overwrite", action="store_true")
    p = sub.add_parser("index", help="write tasks.jsonl rows for the tasks")
    p.add_argument("tasks_dir", type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--rollouts", type=int, default=1)
    p.add_argument("--include-file", type=Path, help="task names to include, one per line")
    p = sub.add_parser("lock", help="write a lock of the tasks' contents")
    p.add_argument("tasks_dir", type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--source", help="where the tasks came from (a dataset ref, a URL)")
    p = sub.add_parser("check", help="compare the tasks with a lock")
    p.add_argument("tasks_dir", type=Path)
    p.add_argument("--lock", required=True, type=Path)
    p.add_argument("--benchmark", type=Path, help="the benchmark file whose dataset.lock_skip the lock must have")
    p.add_argument("--skip", action="append", default=[], help="a glob the lock leaves out (dataset.lock_skip)")
    p = sub.add_parser("splits", help="write train/val/test id lists")
    p.add_argument("tasks_dir", type=Path)
    p.add_argument("--out-dir", required=True, type=Path)
    p.add_argument("--train", type=int, required=True)
    p.add_argument("--test", type=int, required=True)
    p.add_argument("--val", type=int, default=0)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--stratify", help="a task.toml [metadata] field: each of its values' share in every split")
    p.add_argument("--group", help="a task.toml [metadata] field: tasks sharing its value stay in one split")
    p.add_argument("--rollouts", type=int, default=1)
    args = parser.parse_args(argv)
    if args.command == "prepare":
        try:
            prepare(args.benchmark, force=args.force, harbor=args.harbor, data=args.data, rollouts=args.rollouts)
        except (ValueError, OSError, RuntimeError, subprocess.SubprocessError) as exc:   # Harbor's download, a file
            print(f"error: {exc}", file=sys.stderr)                                    # this machine cannot write
            return 1
    elif args.command == "download":
        where = download(args.ref, args.output, harbor=str(Path(args.harbor).expanduser()), repo=args.repo,
                         registry_url=args.registry_url, registry_path=args.registry_path, overwrite=args.overwrite)
        print(where)
    elif args.command == "index":
        include = [l.strip() for l in args.include_file.read_text().splitlines() if l.strip()] if args.include_file else None
        rows = index(args.tasks_dir, rollouts=args.rollouts, include=include)
        write_jsonl(rows, args.out)
        print(f"{len(rows)} rows of {len({r['harbor_task'] for r in rows})} tasks -> {args.out}")
    elif args.command == "lock":
        lock = lock_of(args.tasks_dir, source={"ref": args.source} if args.source else {})
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(lock, indent=1) + "\n")
        print(f"{len(lock['tasks'])} tasks locked -> {args.out}")
    elif args.command == "check":
        skip = list(args.skip) + (_lock_skip(dataset_block(args.benchmark)) if args.benchmark else [])
        problems = check_lock(args.tasks_dir, args.lock, skip)
        for problem in problems:
            print(problem)
        print("ok" if not problems else f"{len(problems)} problem(s)")
        return 1 if problems else 0
    elif args.command == "splits":
        parts = split(args.tasks_dir, train=args.train, test=args.test, val=args.val, seed=args.seed,
                      stratify=args.stratify, group=args.group)
        rows = index(args.tasks_dir, rollouts=args.rollouts)
        args.out_dir.mkdir(parents=True, exist_ok=True)
        for name, names in parts.items():
            if names:
                (args.out_dir / f"{name}.txt").write_text("".join(i + "\n" for i in ids_for(rows, names)))
        print({k: len(v) for k, v in parts.items()})
    return 0


if __name__ == "__main__":
    sys.exit(main())
