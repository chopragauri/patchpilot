from __future__ import annotations

import warnings
from typing import Any

from patchpilot.mcp_server import build_server
from patchpilot.sandbox.runner import SandboxSession


class SandboxTools:
    """The only LangChain MCP import in the process. Tools call the sandbox."""

    def __init__(self, adapter: Any, tools: dict[str, Any]) -> None:
        self.adapter = adapter
        self.tools = tools
        self.calls: list[dict[str, Any]] = []

    async def call(self, name: str, arguments: dict[str, Any]) -> str:
        if name not in self.tools:
            raise KeyError(f"unknown sandbox tool: {name}")
        result = await self.tools[name].ainvoke(arguments)
        text = unwrap_tool_result(result)
        self.calls.append({"name": name, "arguments": arguments, "result": text[:500]})
        return text

    async def aclose(self) -> None:
        await self.adapter.__aexit__(None, None, None)


async def open_tools(session: SandboxSession) -> SandboxTools:
    from langchain.mcp import MCPAdapter
    from langchain_core._api.beta_decorator import LangChainBetaWarning

    warnings.filterwarnings("ignore", category=LangChainBetaWarning)
    server = build_server(session)
    adapter = MCPAdapter(server)
    await adapter.__aenter__()
    discovered = await adapter.list_tools()
    return SandboxTools(adapter, {tool.name: tool for tool in discovered})


def unwrap_tool_result(result: Any) -> str:
    if isinstance(result, str):
        return result
    if isinstance(result, list):
        parts: list[str] = []
        for block in result:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and "text" in block:
                parts.append(str(block["text"]))
        return "\n".join(parts)
    return str(result)
