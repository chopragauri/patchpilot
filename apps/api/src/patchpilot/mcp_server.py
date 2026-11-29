from __future__ import annotations

import json

from fastmcp import FastMCP

from patchpilot.sandbox.runner import SandboxError, SandboxSession


def build_server(session: SandboxSession) -> FastMCP:
    """Expose the fixed sandbox command set. There is no shell tool."""
    mcp: FastMCP = FastMCP(name="patchpilot-sandbox")

    @mcp.tool
    def list_files(path: str = ".") -> str:
        """List files under a workspace-relative path."""
        return session.list_files(path)

    @mcp.tool
    def search(query: str, path: str = ".") -> str:
        """Search file text. The query is data, not a command."""
        return session.search(query, path)

    @mcp.tool
    def read_file(path: str, start: int = 1, end: int = 200) -> str:
        """Read at most 200 lines from a workspace file."""
        return session.read_file(path, start, end)

    @mcp.tool
    def apply_patch(diff: str) -> str:
        """Apply a unified diff. Blocked paths are rejected."""
        try:
            return session.apply_patch(diff)
        except SandboxError as exc:
            return f"error: {exc}"

    @mcp.tool
    def run_tests(args: list[str]) -> str:
        """Run pytest with an argument list and return JSON."""
        return json.dumps(session.run_tests(args))

    return mcp
