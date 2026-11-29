from __future__ import annotations

from evals.catalog import Task
from patchpilot.agent import EditOutput
from patchpilot.llm import LLMClient, Usage
from patchpilot.mcp_adapter import SandboxTools
from patchpilot.prompts import SYSTEM_PROMPT, untrusted


async def baseline_a(task: Task, llm: LLMClient, tools: SandboxTools) -> tuple[str, Usage, int]:
    """One patch from the issue and the file the issue names. No reproduce loop."""
    hits = await tools.call("search", {"query": task.search, "path": "."})
    numbered = await tools.call("read_file", {"path": task.path, "start": 1, "end": 200})
    edit, usage = await llm.complete(
        schema_name="edit",
        schema=EditOutput,
        system=SYSTEM_PROMPT,
        user="\n".join(
            [
                untrusted("issue", f"{task.title}\n\n{task.body}"),
                untrusted("search", hits),
                untrusted("code", f"{task.path}\n{numbered}"),
            ]
        ),
    )
    applied = await tools.call("apply_patch", {"diff": edit.diff})
    return applied, usage, len(tools.calls)
