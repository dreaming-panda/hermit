"""Template check: ADAPTER.md stays the context; every declared tool lives in tools/ and follows the safety rules
(`scan`, which the skillopt_explore learner's own checks use too)."""
from __future__ import annotations

import ast
from pathlib import Path
import re

import yaml

BANNED_MODULES = {"socket", "ssl", "http", "urllib", "urllib3", "requests", "httpx", "aiohttp", "ftplib", "smtplib",
                  "telnetlib", "subprocess", "multiprocessing", "ctypes", "pty", "asyncio.subprocess"}
BANNED_CALLS = {"eval", "exec", "__import__", "compile", "breakpoint"}
BANNED_OS = re.compile(r"^(system|popen|fork|forkpty|exec\w*|spawn\w*|posix_spawn\w*|kill\w*)$")
PATH = re.compile(r"(^/|(^|/)\.\.(/|$)|(^|[^A-Za-z0-9_.-])(tests|solution)/|/logs\b|\.hermit\b)")


def scan(code: str) -> list[str]:
    """What a tool's code may not do (empty: nothing found). Static: what it imports and calls, and the paths it
    names; the tool still runs in the acting agent's sandbox."""
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return [f"does not parse: {exc.msg} (line {exc.lineno})"]
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""] + [f"{node.module}.{a.name}" for a in node.names]
        else:
            names = []
        for name in names:
            if name in BANNED_MODULES or name.split(".")[0] in BANNED_MODULES:
                out.append(f"line {node.lineno}: imports {name} (no network or process module)")
        if isinstance(node, ast.Call):
            fn = node.func
            if isinstance(fn, ast.Name) and fn.id in BANNED_CALLS:
                out.append(f"line {node.lineno}: calls {fn.id}")
            if isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name) and fn.value.id == "os" \
                    and BANNED_OS.match(fn.attr):
                out.append(f"line {node.lineno}: calls os.{fn.attr}")
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and PATH.search(node.value):
            out.append(f"line {node.lineno}: names a path outside the workspace or the task's hidden files "
                       f"({node.value[:60]!r})")
    return out


def check(adapter_path: str) -> list[dict]:
    root = Path(adapter_path)
    issues = []
    if not (root / "ADAPTER.md").is_file():
        issues.append({"path": "ADAPTER.md", "problem": "ADAPTER.md must stay: it is the agent's context"})
    try:
        exports = yaml.safe_load((root / "exports.yaml").read_text()) or {}
    except (OSError, yaml.YAMLError) as exc:
        return issues + [{"path": "exports.yaml", "problem": f"unreadable: {exc}"}]
    if exports.get("context") != "ADAPTER.md":
        issues.append({"path": "exports.yaml", "problem": "context must stay ADAPTER.md"})
    for tool in exports.get("tools") or []:
        entry = str((tool or {}).get("entrypoint") or "")
        file, _, function = entry.partition(":")
        if not re.fullmatch(r"tools/[A-Za-z_][A-Za-z0-9_]*\.py", file) or not function:
            issues.append({"path": "exports.yaml", "problem": f"tool {tool.get('name')!r}: its entrypoint must be "
                                                              "tools/<file>.py:<function>"})
            continue
        if not (root / file).is_file():
            issues.append({"path": file, "problem": f"tool {tool.get('name')!r}: no {file}"})
            continue
        for problem in scan((root / file).read_text()):
            issues.append({"path": file, "problem": problem})
    return issues
