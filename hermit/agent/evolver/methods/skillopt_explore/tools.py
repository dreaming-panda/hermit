"""The acting agent's tools as skillopt_explore learns them (an adapter of the skill-tools template: ADAPTER.md, and
each tool a function in tools/<name>.py declared in exports.yaml).

A tool set is {name: {function, description, input_schema, output_schema, annotations, code, sample_input,
provenance}}, kept in the Evolver's state by its digest. SkillOpt's machinery knows a skill as one text; the text names
its tool set in a marker line (`<!-- hermit-tools: <digest> -->`; none: the run's starting tools, `base`), so a skill
with other tools is another skill to SkillOpt (its validation cache, its gate, its best and current skill), and
writing a skill into an adapter writes its tools with it (`install`). A step's tool changes are one edit of SkillOpt's
patch, the marker's: never ranked out, it counts one of the step's learning rate (the text edits are ranked within the
rest).

The learner proposes changes in tool_edits.json ({"tools": [{action: add | update | remove, name, function,
description, input_schema, output_schema, sample_input, annotations, rationale}]}), the code in its working copy's
adapter/tools/<name>.py. Before a change is taken (or a candidate with it launched): the name, the schemas (valid JSON
Schemas, objects; the sample input valid against the input schema), sizes, the template's static rules (its
.hermit/check.py `scan`: no network or process module, no absolute, `..`, tests/ or solution/ path), then in a
sandbox (no network, the adapter read-only, a scratch directory the only writable place, time-limited) the import of
every tool of the set and a call of each with its sample input, whose result must be a JSON object valid against the
output schema and at most MAX_RESULT characters.
"""
from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

import yaml

MARK = re.compile(r"\n*<!-- hermit-tools: ([0-9a-f]{12}|base) -->\n?")
NAME = re.compile(r"[a-z][a-z0-9_]{0,39}")
FUNCTION = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")
MAX_TOOLS = 8
MAX_CODE = 65536
MAX_DESCRIPTION = 2000
MAX_RESULT = 65536
SMOKE_TIMEOUT_S = 30.0
ANNOTATIONS = {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": False}
SMOKE = r"""
import asyncio, importlib.util, inspect, json, sys
root, file, fn, arg = sys.argv[1:5]
spec = importlib.util.spec_from_file_location("hermit_tool_smoke", root + "/" + file)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
result = getattr(module, fn)(**json.loads(arg))
if inspect.isawaitable(result):
    result = asyncio.run(result)
print("@@RESULT@@" + json.dumps(result))
"""


def enabled(adapter: Path) -> bool:
    """Whether the adapter's template lets tools be learned (a learnable tools/*.py)."""
    try:
        manifest = yaml.safe_load((Path(adapter) / ".hermit" / "adapter.yaml").read_text()) or {}
    except (OSError, yaml.YAMLError):
        return False
    learnable = ((manifest.get("structure") or {}).get("learnable")) or []
    return any((e if isinstance(e, str) else (e or {}).get("path")) == "tools/*.py" for e in learnable)


def marked(text: str) -> str:
    found = MARK.findall(text)
    return found[-1] if found else "base"


def strip(text: str) -> str:
    return MARK.sub("\n", text).rstrip() + "\n"


def mark_line(digest: str) -> str:
    return f"<!-- hermit-tools: {digest} -->"


def digest(toolset: dict) -> str:
    keep = {n: {k: v for k, v in t.items() if k not in ("provenance", "sample_input")} for n, t in toolset.items()}
    return hashlib.sha256(json.dumps(keep, sort_keys=True).encode()).hexdigest()[:12]


def read_set(adapter: Path) -> dict:
    """The tools an adapter declares under tools/ (with their code), and their provenance."""
    adapter = Path(adapter)
    try:
        exports = yaml.safe_load((adapter / "exports.yaml").read_text()) or {}
    except (OSError, yaml.YAMLError):
        return {}
    try:
        provenance = json.loads((adapter / "tools" / "PROVENANCE.json").read_text())
    except (OSError, ValueError):
        provenance = {}
    out = {}
    for decl in exports.get("tools") or []:
        file, _, function = str(decl.get("entrypoint") or "").partition(":")
        if not file.startswith("tools/") or not (adapter / file).is_file():
            continue
        out[str(decl["name"])] = {"function": function, "description": decl.get("description", ""),
                                  "input_schema": decl.get("input_schema") or {"type": "object"},
                                  "output_schema": decl.get("output_schema") or {"type": "object"},
                                  "annotations": decl.get("annotations") or dict(ANNOTATIONS),
                                  "code": (adapter / file).read_text(),
                                  "sample_input": (provenance.get(str(decl["name"])) or {}).get("sample_input"),
                                  "provenance": (provenance.get(str(decl["name"])) or {}).get("history") or []}
    return out


def install(adapter: Path, toolset: dict) -> None:
    """The adapter's tools made `toolset`: tools/ rewritten, the exports' tools under tools/ replaced (the template's
    other exports kept), tools/PROVENANCE.json the set's provenance."""
    adapter = Path(adapter)
    exports_file = adapter / "exports.yaml"
    exports = (yaml.safe_load(exports_file.read_text()) or {}) if exports_file.is_file() else {"context": "ADAPTER.md"}
    others = [t for t in exports.get("tools") or [] if not str(t.get("entrypoint") or "").startswith("tools/")]
    folder = adapter / "tools"
    if folder.is_symlink() or folder.is_file():
        folder.unlink()
    elif folder.exists():
        shutil.rmtree(folder)
    declared = []
    if toolset:
        folder.mkdir()
        for name, tool in sorted(toolset.items()):
            (folder / f"{name}.py").write_text(tool["code"])
            declared.append({"name": name, "description": tool["description"],
                             "entrypoint": f"tools/{name}.py:{tool['function']}",
                             "input_schema": tool["input_schema"], "output_schema": tool["output_schema"],
                             "annotations": tool.get("annotations") or dict(ANNOTATIONS)})
        (folder / "PROVENANCE.json").write_text(json.dumps(
            {n: {"sample_input": t.get("sample_input"), "history": t.get("provenance") or []}
             for n, t in sorted(toolset.items())}, ensure_ascii=False, indent=1))
    exports["tools"] = others + declared
    exports_file.write_text(yaml.safe_dump(exports, sort_keys=False, allow_unicode=True, width=120))


def scanner(adapter: Path):
    """The template's static rules (its .hermit/check.py `scan`), else none."""
    path = Path(adapter) / ".hermit" / "check.py"
    if not path.is_file():
        return lambda code: []
    spec = importlib.util.spec_from_file_location(f"_skill_tools_check_{abs(hash(str(path)))}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return getattr(module, "scan", lambda code: [])


def read_edits(root: Path) -> tuple[list, list[str]]:
    """tool_edits.json's changes (each with its code from adapter/tools/<name>.py), and what was unreadable."""
    from hermit.sandbox import read_regular
    text = read_regular(root / "tool_edits.json", limit=2_000_000)
    if text is None:
        return [], []
    try:
        data = json.loads(text)
    except ValueError as exc:
        return [], [f"tool_edits.json is no JSON: {exc}"]
    items = data.get("tools") if isinstance(data, dict) else data
    if not isinstance(items, list):
        return [], ["tool_edits.json holds no list `tools`"]
    out = []
    for item in items:
        if not isinstance(item, dict):
            continue
        item = dict(item)
        name = str(item.get("name") or "")
        if item.get("action") in ("add", "update") and NAME.fullmatch(name):
            code = read_regular(root / "adapter" / "tools" / f"{name}.py", limit=MAX_CODE + 1)
            item["code"] = code
        out.append(item)
    return out, []


def apply(current: dict, edits: list, step: int, scan) -> tuple[dict, list[dict], list[str]]:
    """The tool set after `edits` (the ones that pass the static checks), the changes taken and the problems."""
    from jsonschema import Draft202012Validator
    from jsonschema.exceptions import SchemaError, ValidationError
    new = json.loads(json.dumps(current))
    taken, problems = [], []
    for i, e in enumerate(edits):
        action, name = e.get("action"), str(e.get("name") or "")
        why = str(e.get("rationale") or "").strip()
        say = f"tool edit {i} ({action} {name!r})"
        if action not in ("add", "update", "remove"):
            problems.append(f"{say}: action is add, update or remove")
            continue
        if not NAME.fullmatch(name):
            problems.append(f"{say}: a name of lowercase letters, digits and '_', at most 40")
            continue
        if not why:
            problems.append(f"{say}: a rationale is required")
            continue
        if action == "add" and name in new:
            problems.append(f"{say}: {name} exists already: update it")
            continue
        if action in ("update", "remove") and name not in new:
            problems.append(f"{say}: no learned tool {name}")
            continue
        if action == "remove":
            del new[name]
            taken.append({"action": "remove", "name": name, "rationale": why, "step": step})
            continue
        tool = dict(new.get(name) or {"annotations": dict(ANNOTATIONS), "provenance": []})
        for key in ("function", "description", "input_schema", "output_schema", "sample_input", "annotations"):
            if key in e:
                tool[key] = e[key]
        tool["code"] = e.get("code") if e.get("code") is not None else tool.get("code")
        tool.setdefault("output_schema", {"type": "object"})
        bad = []
        code = tool.get("code")
        if not isinstance(code, str) or not code.strip():
            bad.append(f"no code: write adapter/tools/{name}.py")
        elif len(code) > MAX_CODE:
            bad.append(f"its code is over {MAX_CODE} characters")
        else:
            bad += [f"code: {p}" for p in scan(code)]
            try:
                defined = {n.name for n in ast.parse(code).body
                           if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
            except SyntaxError:
                defined = set()
            if not FUNCTION.fullmatch(str(tool.get("function") or "")) or tool.get("function") not in defined:
                bad.append(f"function {tool.get('function')!r} is not a top-level function of tools/{name}.py")
        if not isinstance(tool.get("description"), str) or not tool["description"].strip() \
                or len(tool["description"]) > MAX_DESCRIPTION:
            bad.append(f"description: a text of at most {MAX_DESCRIPTION} characters")
        for key in ("input_schema", "output_schema"):
            schema = tool.get(key)
            try:
                if not isinstance(schema, dict) or schema.get("type") != "object":
                    raise SchemaError("an object schema ({type: object, ...})")
                Draft202012Validator.check_schema(schema)
            except SchemaError as exc:
                bad.append(f"{key} is no valid JSON Schema: {str(exc).splitlines()[0]}")
        if not isinstance(tool.get("sample_input"), dict):
            bad.append("sample_input: an object of arguments for the smoke call")
        elif not any(b.startswith("input_schema") for b in bad):
            try:
                Draft202012Validator(tool["input_schema"]).validate(tool["sample_input"])
            except ValidationError as exc:
                bad.append(f"sample_input does not fit input_schema: {exc.message}")
        if not isinstance(tool.get("annotations"), dict):
            bad.append("annotations: an object")
        if bad:
            problems += [f"{say}: {b}" for b in bad]
            continue
        tool["provenance"] = [*tool.get("provenance", []), {"step": step, "action": action, "rationale": why[:1000]}]
        new[name] = tool
        taken.append({"action": action, "name": name, "rationale": why, "step": step})
    if len(new) > MAX_TOOLS:
        problems.append(f"at most {MAX_TOOLS} tools")
        return current, [], problems
    return new, taken, problems


def smoke(adapter: Path, toolset: dict, work: Path, enforce: str | None, names=None) -> dict[str, str | None]:
    """Each tool of `toolset` (installed in `adapter`) imported and called with its sample input in a sandbox: no
    network, the adapter read-only, `work` the only writable place, SMOKE_TIMEOUT_S; {name: problem or None}."""
    from jsonschema import Draft202012Validator
    from jsonschema.exceptions import ValidationError
    from hermit.sandbox import Sandbox
    out = {}
    for name in sorted(names if names is not None else toolset):
        tool = toolset[name]
        if tool.get("sample_input") is None:
            out[name] = None                         # a tool the run started with, without a sample: imported only
            continue
        place = work / name
        if place.exists():
            shutil.rmtree(place)
        place.mkdir(parents=True)
        box = Sandbox(enabled=enforce is not None, network="isolated", role="tool_smoke", framework=False,
                      readable=[Path(adapter)], writable=[place], enforce=enforce or "required",
                      env_allow=["PYTHONDONTWRITEBYTECODE"])
        command = [sys.executable, "-c", SMOKE, str(adapter), f"tools/{name}.py", tool["function"],
                   json.dumps(tool["sample_input"])]
        try:
            args, env = box.wrap(command, writable=[place], chdir=place,
                                 env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(place),
                                      "PYTHONDONTWRITEBYTECODE": "1"})
            done = subprocess.run(args, cwd=str(place), env=env, capture_output=True, text=True,
                                  timeout=SMOKE_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            out[name] = f"the smoke call ran longer than {SMOKE_TIMEOUT_S:.0f} s"
            continue
        finally:
            box.close()
        said = [l for l in done.stdout.splitlines() if l.startswith("@@RESULT@@")]
        if done.returncode != 0 or not said:
            out[name] = f"the import or the smoke call failed (exit {done.returncode}): " \
                        f"{(done.stderr or done.stdout).strip()[-800:]}"
            continue
        text = said[-1][len("@@RESULT@@"):]
        if len(text) > MAX_RESULT:
            out[name] = f"its result is over {MAX_RESULT} characters"
            continue
        result = json.loads(text)
        try:
            if not isinstance(result, dict):
                raise ValidationError("the result is no JSON object")
            Draft202012Validator(tool["output_schema"]).validate(result)
        except ValidationError as exc:
            out[name] = f"its result does not fit output_schema: {exc.message}"
            continue
        out[name] = None
    return out
