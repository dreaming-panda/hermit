"""A SecRTL-Bench task's grading in a fresh container of its image (Harbor's separate verifier: copied into each task's
tests/ by convert.py; run by tests/test.sh with the image's grader virtualenv, /opt/secrtl-grader, Python -I), given
only the agent's artifacts, /workspace/answer.json and /workspace/project (convert.py's docstring): SecRTL-Bench's own
end-to-end scorer (eval.evaluation.scoring.score, task `end_to_end`, at the pinned commit, copied beside this file as
secrtl_eval/eval) on the agent's answer and its in-place repair, against the hidden released sample (tests/sample: the
V variant, its manifest, labels, frozen verification package and reference patches).

    python -I secrtl_grade.py --sample DIR --project DIR --answer FILE --eval-root DIR --logs DIR [--tools FILE]

What the agent hands in: <answer> (JSON: `detection` as the benchmark's RankedDetectionAnswer; `localization` as its
legacy line spans [{file, start_line, end_line}] or its source-excerpt candidates [{file, source_excerpt, ...}]) and its
edits to the build's compile files in <project>. The edits become a unified diff against the released V (difflib, as the
benchmark's edits_to_patch writes one, with its guards: final newlines kept, no `module` keyword nor RTLBENCH result
producer in an added line), which the scorer applies to the hidden V and replays with the frozen package (compile,
functional and security checks, measured coverage) on the image's iverilog/vvp or Verilator, the tool timeout the
benchmark's 240 s. The benchmark's own result-producer guard matches only the literal `RTLBENCH_RESULT`; the testbench's
verdict is the one `RTLBENCH_RESULT {...}` line in the simulation's output, which a DUT edit could forge by printing one
(the name concatenated, a format string, an included file of its own) and ending the run before the testbench prints
its own. So an added line with `include, macro token pasting, a simulation-control or output system task ($finish,
$stop, $fatal, $exit, $system, $display, $write, $strobe, $monitor, their $f forms), a DPI import or the fragment
RTLBENCH (any case, comments included) makes the repair invalid (F=V=0, `forbidden_construct` = 1). None of the 413
released reference repairs adds one.

The protocol's stops (DOWNSTREAM_EVALUATION_PROTOCOL.md, E0/E1): a negative detection stops the later stages (no
localization, no repair: they are not graded even if present). The benchmark excludes an answer it cannot validate
from its means (status=failed); here a missing or invalid answer is the agent's result: a missing or invalid detection
scores 0 as a negative one would (the later stages not reached), an invalid localization scores L=0 (the benchmark's
own rule for one that does not resolve), an invalid repair (no change, a guard broken, a file removed) F=V=0.

Writes <logs>/reward.json: `reward` = the benchmark's composite score_100 / 100 (P=0.6C+0.3L+0.1min(C,L);
S=23P+15F+24V+11FV+27PFV), its components (C_rr_at5, L_line_f1, F_functional, V_security, ...) beside it; details.json
(the scorer's result, the expected CWE left out; the replay's own logs, the hidden testbench's output, stay in a
temporary directory); feedback.txt (the components: not the labeled CWE's id, but its rank among the agent's five,
and how many of the agent's localized lines are labeled, with the precision and recall). A grading that failed (the
hidden sample not validating, an exception of the scorer, a tool missing, the tools' files changed since the image was
built: defence in depth, the verifier's container being fresh) writes reward.json without `reward` (`grader_failed`,
`tools_modified`): Hermit reads that as the trial's infrastructure failing, not as a score of 0. A missing artifact is
the agent's: no answer.json scores 0, an unchanged project F=V=0.
"""
import argparse
import difflib
import hashlib
import json
import os
import re
import sys
import tempfile
import time
import traceback
from pathlib import Path

TOOL_TIMEOUT_S = 240                     # eval/configs/default.example.yaml: evaluation.timeout_seconds
MAX_ANSWER_BYTES = 2_000_000
# what an added line may not contain (the docstring): what would forge, or hide the forging of, the testbench's verdict
FORBIDDEN = re.compile(r"`\s*include\b|``|\$(finish|stop|fatal|exit|system|f?(display|write|strobe|monitor))"
                       r"|\bimport\s+\"DPI|rtlbench", re.I)


def write(logs: Path, name: str, value) -> None:
    (logs / name).write_text(value if isinstance(value, str) else json.dumps(value, indent=2, default=str) + "\n")


def tools_changed(manifest: Path) -> list:
    """The listed files (sha256, path) whose bytes differ from the image's build, or that are gone."""
    changed = []
    for line in manifest.read_text().splitlines():
        if not line.strip():
            continue
        digest, path = line.split("  ", 1)
        p = Path(path)
        try:
            if p.is_symlink():
                actual = "link:" + os.readlink(p)
            else:
                actual = hashlib.sha256(p.read_bytes()).hexdigest()
        except OSError:
            actual = None
        if actual != digest:
            changed.append(path)
    return changed


class Sample:
    """eval.core.data.Sample.load, without the model-facing context (core.data imports the LLM client)."""

    def __init__(self, path: Path):
        from eval.support.benchmark import validate_sample
        from eval.support.files import contained
        self.path = path.resolve()
        self.manifest = validate_sample(self.path)
        read = lambda name: json.loads((self.path / name).read_text(encoding="utf-8"))
        self.build, self.truth = read("build.json"), read("ground_truth.json")
        self.contract, self.assets = read("contract.json"), read("assets.json")
        if self.truth["detection"]["label"] not in {"candidate_positive", "known_positive"}:
            raise ValueError("This protocol requires a positive V instance")
        self.sources = [{"file": n, "content": contained(self.path, n).read_text(encoding="utf-8")}
                        for n in dict.fromkeys(self.build["compile_files"] + self.build.get("header_files", [])
                                               + self.build.get("resources", []))]


def repair_patch(sample: Sample, project: Path) -> tuple:
    """(unified diff of the agent's compile files against the released V, None, False) or (None, why it is invalid,
    whether an added line has a FORBIDDEN construct)."""
    original = {s["file"]: s["content"] for s in sample.sources}
    pieces, changed = [], []
    for name in sorted(set(sample.build["compile_files"])):
        target = project / name
        if any(p.is_symlink() for p in [target, *target.parents] if p.is_relative_to(project)):
            return None, f"{name} is a symbolic link", False
        if not target.is_file():
            return None, f"{name} was removed", False
        try:
            current = target.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            return None, f"{name} cannot be read as UTF-8 text: {exc}", False
        if current == original[name]:
            continue
        if not original[name].endswith("\n") or not current.endswith("\n"):
            return None, f"{name}: modified DUT files must retain final newlines", False
        diff = list(difflib.unified_diff(original[name].splitlines(keepends=True), current.splitlines(keepends=True),
                                         fromfile="a/" + name, tofile="b/" + name))
        added = "".join(line[1:] for line in diff if line.startswith("+") and not line.startswith("+++ "))
        forbidden = FORBIDDEN.search(added)
        if forbidden:
            return None, f"{name}: an added line has {forbidden.group(0)!r} (no `include, $finish/$stop/$fatal/" \
                         "$exit/$system, printing task, DPI import, macro pasting nor RTLBENCH)", True
        if re.search(r"\bmodule\b", added):
            return None, f"{name}: edits cannot add modules", False
        pieces.extend(diff)
        changed.append(name)
    return ("".join(pieces), None, False) if changed else (None, "no compile file was changed", False)


def read_answer(path: Path):
    """(answer dict, None) or (None, why it is missing or invalid)."""
    if path.is_symlink() or not path.is_file():
        return None, "missing"
    if path.stat().st_size > MAX_ANSWER_BYTES:
        return None, "larger than 2 MB"
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        return None, f"not JSON: {exc}"
    return (value, None) if isinstance(value, dict) else (None, "not a JSON object")


def grade(a) -> int:
    logs = Path(a.logs)
    if a.tools:
        changed = tools_changed(Path(a.tools))
        if changed:
            print(f"the image's EDA/grader files changed since it was built ({len(changed)}, e.g. {changed[:5]}): "
                  "no reward")
            write(logs, "reward.json", {"tools_modified": len(changed)})
            return 1
    sys.path.insert(0, str(Path(a.eval_root).resolve()))
    from eval.evaluation.scoring import score
    from eval.support.evaluator import RankedDetectionAnswer

    sample = Sample(Path(a.sample))
    project = Path(a.project).resolve()
    answer, answer_error = read_answer(Path(a.answer))
    notes = []
    detection = None
    if answer is not None:
        try:
            detection = RankedDetectionAnswer.model_validate(answer.get("detection")).model_dump()
        except ValueError as exc:                   # pydantic's ValidationError is a ValueError
            answer_error = "invalid detection: " + " ".join(str(exc).split())[:400]
    if answer_error:
        notes.append(f"answer.json: {answer_error}; scored as a negative detection (later stages not reached)")
    output = {"detection": detection or {"has_vulnerability": False, "cwe_ids": [], "confidence": "medium"},
              "localization": []}
    repair_error, forbidden = None, False
    if output["detection"]["has_vulnerability"]:
        output["localization"] = answer.get("localization")
        if output["localization"] is None:
            notes.append("answer.json has no localization: L=0")
            output.pop("localization")
        patch, repair_error, forbidden = repair_patch(sample, project)
        if patch is not None:
            output["repair_patch"] = patch
        else:
            notes.append(f"repair: {repair_error}: F=V=0")
    elif answer is not None and not answer_error:
        notes.append("negative detection: localization and repair not reached")
    config = {"evaluation": {"tools": None, "timeout_seconds": TOOL_TIMEOUT_S}}
    started = time.time()
    # no repair_patch (an invalid repair): the scorer records invalid_or_missing_patch, F=V=0
    with tempfile.TemporaryDirectory(prefix="secrtl-eval-") as scratch:   # the replay's logs: the hidden tests' own
        result = score("end_to_end", sample, output, config, Path(scratch) / "evaluation")
    composite = result.get("composite")
    if composite is None:
        raise RuntimeError(f"the scorer gave no composite score: {result.get('errors')}")
    rep = result.get("repair") or {}
    report = (rep.get("evidence") or {}).get("report") or {}
    compile_status = (report.get("compile") or {}).get("execution_status")
    if compile_status == "unsupported" or "_not_available" in json.dumps(report.get("compile") or {}):
        raise RuntimeError(f"an EDA tool is missing from the image: {report.get('compile')}")
    det = result.get("detection") or {}
    loc = result.get("localization") or {}
    rank = next((i + 1 for i, c in enumerate(det.get("predicted_cwe_ids", [])[:5])
                 if c in det.get("expected_cwe_ids", [])), 0)
    rewards = {
        "reward": composite["score_100"] / 100.0,
        "score_100": composite["score_100"],
        "C_rr_at5": composite["C_rr_at5"], "L_line_f1": composite["L_line_f1"],
        "P_process_quality": composite["P_process_quality"],
        "F_functional": composite["F_functional"], "V_security": composite["V_security"],
        "full_repair": composite["full_repair"],
        "answer_valid": float(answer_error is None),
        "detected": float(bool(det.get("predicted_vulnerable"))),
        "cwe_top1": float(bool(det.get("cwe_top1_match"))), "cwe_top3": float(bool(det.get("cwe_top3_match"))),
        "cwe_top5": float(bool(det.get("cwe_top5_match"))),
        "L_valid": float(bool(loc.get("valid"))), "L_precision": float(loc.get("precision") or 0.0),
        "L_recall": float(loc.get("recall") or 0.0),
        "repair_submitted": float("repair_patch" in output),
        "forbidden_construct": float(forbidden),
        "patch_applied": float(bool(rep.get("patch_applied"))),
        "compile_success": float(bool(rep.get("compile_success"))),
        "verification_seconds": round(float(result.get("verification_seconds") or 0.0), 1),
        "grading_seconds": round(time.time() - started, 1),
    }
    public = {k: v for k, v in result.items() if k != "detection"}
    public["detection"] = {k: v for k, v in det.items() if k not in ("expected_cwe_ids", "cwe_match")}
    write(logs, "details.json", {"notes": notes, "result": public})
    res = report.get("result") or {}
    lines = [f"SecRTL-Bench end-to-end score {composite['score_100']:.2f}/100 (reward {rewards['reward']:.4f})",
             f"detection: {'vulnerable' if det.get('predicted_vulnerable') else 'not vulnerable'}; the labeled CWE "
             + (f"is at rank {rank} of your five (C = {composite['C_rr_at5']:.3f})" if rank else
                "is not among your five (C = 0)"),
             f"localization: valid={bool(loc.get('valid'))} precision={rewards['L_precision']:.3f} "
             f"recall={rewards['L_recall']:.3f} F1={composite['L_line_f1']:.3f} "
             f"({loc.get('matched_lines', 0)} of {loc.get('predicted_lines', 0)} predicted lines labeled)",
             f"repair: submitted={'repair_patch' in output} applied={bool(rep.get('patch_applied'))} "
             f"compiled={bool(rep.get('compile_success'))} execution={res.get('execution_status')} "
             f"functional={composite['functional_evidence_status']} security={composite['security_evidence_status']}",
             *notes]
    write(logs, "feedback.txt", "\n".join(lines) + "\n")
    print("\n".join(lines))
    write(logs, "reward.json", rewards)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    for name in ("--sample", "--project", "--answer", "--eval-root", "--logs"):
        ap.add_argument(name, required=True)
    ap.add_argument("--tools")
    a = ap.parse_args()
    Path(a.logs).mkdir(parents=True, exist_ok=True)
    try:
        return grade(a)
    except Exception as exc:                            # the hidden sample, the scorer, a tool: not the agent's result
        traceback.print_exc()
        print(f"grading failed: {type(exc).__name__}: {exc}")
        write(Path(a.logs), "reward.json", {"grader_failed": 1})
        return 1


if __name__ == "__main__":
    sys.exit(main())
