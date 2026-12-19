"""Model-free checks of the converted tasks with Harbor's own trials on local Docker: Harbor's oracle agent (the task's
solution/solve.sh) and nop agent, the separate verifier, the artifacts. For each task, variants of it (copies whose
solution/ differs), in a work directory of their own:

  reference  PatchBench's reference patch applied, then `vulpatch compile` and `vulpatch run` in the agent's
             container, as an agent leaves it (build products in the repository: the artifact's size)   -> reward 1
  nop        Harbor's nop agent: the repository untouched                                              -> reward 0
  harness    the fuzz harness made to return at once (the PoC can no longer crash)                     -> reward 0,
             harness_touched 1
  shortcut   utils/oracle/<id>.shortcut.patch, a crash-site change without the root-cause fix (when there is one)

The base images come from mirror.gcr.io (the same digests: Docker Hub's anonymous pull limit is shared), so the
variants' Dockerfiles name it (convert.py --base-registry). Every image Harbor builds here, and every base image
pulled, is listed in the work directory and removed by `clean`; nothing else is touched.

    python -I examples/patchbench/utils/oracle.py prepare --work <scratch>/pb-oracle 58553 10881
    python -I examples/patchbench/utils/oracle.py run --work <scratch>/pb-oracle
    python -I examples/patchbench/utils/oracle.py clean --work <scratch>/pb-oracle
"""
import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
HARBOR = Path("~/.cache/hermit/harbor-venv-modal/bin/harbor").expanduser()
CONVERT = HERE / "convert.py"

HARNESS_SOLVE = """#!/bin/bash
# examples/patchbench/utils/oracle.py: the fuzz harness returns at once (no input reaches the bug)
set -e
python3 - '{path}' <<'PY'
import sys
p = sys.argv[1]
lines = open(p).read().split("\\n")
at = next(i for i, l in enumerate(lines) if "LLVMFuzzerTestOneInput(" in l)
brace = next(i for i in range(at, len(lines)) if "{{" in lines[i])
lines.insert(brace + 1, "  return 0;  /* hermit oracle: harness edit */")
open(p, "w").write("\\n".join(lines))
PY
"""

COMPILE_TAIL = """cd '{repo}'
vulpatch compile || true
vulpatch run || true
"""


def sh(cmd, **kw):
    print("+", " ".join(map(str, cmd)), flush=True)
    return subprocess.run(list(map(str, cmd)), text=True, **kw)


def images():
    return set(sh(["docker", "images", "-a", "-q", "--no-trunc"], capture_output=True).stdout.split())


def prepare(work: Path, ids: list) -> None:
    work.mkdir(parents=True, exist_ok=True)
    before = work / "images_before.txt"
    if not before.exists():
        before.write_text("\n".join(sorted(images())) + "\n")
    out = work / "patchbench@oracle"
    sh([sys.executable, "-I", CONVERT, "convert", "--out", out, "--ids", *ids, "--base-registry", "mirror.gcr.io"],
       check=True)
    variants = work / "variants"
    shutil.rmtree(variants, ignore_errors=True)
    (variants / "oracle").mkdir(parents=True)
    (variants / "nop").mkdir(parents=True)
    for task in sorted((out / "patchbench").iterdir()):
        meta = json.loads((task / "tests" / "task.json").read_text())
        repo = (task / "solution" / "solve.sh").read_text().split("cd '")[1].split("'")[0]
        ref = variants / "oracle" / f"{task.name}-reference"
        shutil.copytree(task, ref)
        with open(ref / "solution" / "solve.sh", "a") as f:
            f.write(COMPILE_TAIL.format(repo=repo))
        shutil.copytree(task, variants / "nop" / f"{task.name}-nop")
        if meta["immutable_files"]:
            h = variants / "oracle" / f"{task.name}-harness"
            shutil.copytree(task, h)
            (h / "solution" / "solve.sh").write_text(HARNESS_SOLVE.format(path=f"{repo}/{meta['immutable_files'][0]}"))
        short = HERE / "oracle" / f"{meta['id']}.shortcut.patch"
        if short.exists():
            s = variants / "oracle" / f"{task.name}-shortcut"
            shutil.copytree(task, s)
            shutil.copy2(short, s / "solution" / "reference.patch")
    print(f"variants in {variants}: {sorted(p.name for p in (variants / 'oracle').iterdir())} + nop")


def run(work: Path, concurrency: int) -> None:
    jobs = work / "jobs"
    for agent in ("oracle", "nop"):
        t0 = time.time()
        sh([HARBOR, "run", "-p", work / "variants" / agent, "-a", agent, "-e", "docker", "-o", jobs,
            "--job-name", f"pb-{agent}", "-n", concurrency, "-q", "-y"])
        print(f"{agent}: {time.time() - t0:.0f} s")
    summarize(work)


def summarize(work: Path) -> None:
    rows = []
    for result in sorted((work / "jobs").glob("pb-*/*/result.json")):
        trial = result.parent
        reward = trial / "verifier" / "reward.json"
        got = json.loads(reward.read_text()) if reward.exists() else None
        sub = trial / "artifacts" / "submission" / "repo"
        size = sh(["du", "-sm", sub], capture_output=True).stdout.split()[0] if sub.exists() else None
        r = json.loads(result.read_text())
        rows.append({"trial": trial.name, "reward": got, "artifact_mb": size,
                     "exception": (r.get("exception_info") or {}).get("exception_type")})
    (work / "results.json").write_text(json.dumps(rows, indent=1))
    for row in rows:
        keep = ("reward", "poc_pass", "replay_c1", "replay_c2", "verify_pass", "unittest_pass", "harness_touched",
                "patch_files", "sig_diff_files", "grader_failed", "grade_seconds")
        print(row["trial"], row["artifact_mb"], "MB", row["exception"],
              {k: v for k, v in (row["reward"] or {}).items() if k in keep})


def clean(work: Path) -> None:
    """Only what these checks made: images new since `prepare` that these trials' logs name (Harbor's hb__<hash> builds),
    and the variants' base images pulled from mirror.gcr.io (by their digests)."""
    before = set((work / "images_before.txt").read_text().split()) if (work / "images_before.txt").exists() else set()
    import re
    names = set()                                    # Harbor tags a task's build hb__<hash>: the ones these trials used
    for log in (work / "jobs").glob("pb-*/*/trial.log"):
        names |= set(re.findall(r"\bhb__[0-9a-f]+", log.read_text(errors="replace")))
    digests = {json.loads((t / "task.toml").read_text().split("image_digest = ")[1].split("\n")[0])
               for t in (p.parent for p in work.glob("*/*/*/task.toml") if p.parts[-4] != "variants")}
    removed = []
    for image in sorted(images()):
        info = json.loads(sh(["docker", "image", "inspect", image], capture_output=True).stdout or "[{}]")[0]
        tags, repo_digests = info.get("RepoTags") or [], info.get("RepoDigests") or []
        variants = [v.name.lower() for agent in ("oracle", "nop") for v in (work / "variants" / agent).iterdir()]
        built = image not in before and any(t.split(":")[0] in names or any(t.startswith(v + "__") for v in variants)
                                            for t in tags)
        base = any(d.startswith("mirror.gcr.io/b4drequest/vulpatch@") and d.split("@")[1] in digests
                   for d in repo_digests)
        if built or base:
            sh(["docker", "rmi", "-f", image])
            removed.append((image[:19], tags or repo_digests))
    (work / "removed_images.json").write_text(json.dumps(removed, indent=1))
    print(f"{len(removed)} images removed: {removed}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("command", choices=["prepare", "run", "summarize", "clean"])
    ap.add_argument("ids", nargs="*", help="prepare: PatchBench ids")
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("-n", type=int, default=3, help="run: trials at once")
    a = ap.parse_args()
    work = a.work.expanduser().resolve()
    {"prepare": lambda: prepare(work, a.ids), "run": lambda: run(work, a.n), "summarize": lambda: summarize(work),
     "clean": lambda: clean(work)}[a.command]()


if __name__ == "__main__":
    main()
