from __future__ import annotations

import ast
from typing import Any


def symbol_map(source: str, path: str) -> list[dict[str, Any]]:
    """Build a line map with the stdlib parser. The source is data, not code to exec."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    symbols: list[dict[str, Any]] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            symbols.append(
                {
                    "path": path,
                    "name": node.name,
                    "kind": type(node).__name__,
                    "start": node.lineno,
                    "end": getattr(node, "end_lineno", node.lineno),
                }
            )
    return symbols


def code_from_numbered(numbered: str) -> str:
    lines: list[str] = []
    for line in numbered.splitlines():
        _number, separator, text = line.partition("|")
        lines.append(text if separator else line)
    return "\n".join(lines) + ("\n" if lines else "")
