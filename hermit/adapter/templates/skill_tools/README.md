# Skill-and-tools template

A skill document and the acting agent's tools. `ADAPTER.md` is deployed as the agent's context, as in the prompt-only
template; each tool is a Python function in `tools/<name>.py`, declared in `exports.yaml` (`tools:` entries with a
name, a description, `entrypoint: tools/<name>.py:<function>` and JSON Schemas) and served to the agent by Hermit's
tool server beside the context. The template starts with no tools.

A tool works on the agent's workspace with relative paths only: it may not reach the network, start processes, or
name an absolute path, a `..` path, or the task's `tests/` or `solution/` (`.hermit/check.py`).
