"""LiveMath for the framework's CLI agents (`agent.base: opencode`, hermit/agent/acting/workspace.py): the workspace
holds the question as `task.md`, the text SkillOpt's own Codex and Claude Code harness writes there
(skillopt/envs/livemathematicianbench/rollout.py: `## Question`, then `## Choices` as `A. text` lines; tasks.jsonl's
`question`), and the prompt asks for it as SkillOpt's does (../prompt.md).

    agent:
      params:
        prompt: ../utils/prompt.md
        prepare: ../utils/agent/task.py:prepare
"""
from __future__ import annotations

from pathlib import Path


def prepare(task: dict, workspace: Path) -> list[dict]:
    (Path(workspace) / "task.md").write_text(task["question"].rstrip("\n") + "\n", encoding="utf-8")
    return []
