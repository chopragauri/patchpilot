from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

HUNK_HEADER = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


class DiffError(ValueError):
    pass


@dataclass
class Hunk:
    old_start: int
    lines: list[tuple[str, str]]


@dataclass
class FilePatch:
    path: str
    kind: str
    hunks: list[Hunk]


def parse_unified_diff(diff: str) -> list[FilePatch]:
    if not diff.strip():
        raise DiffError("empty diff")
    chunks = re.split(r"(?=^diff --git )", diff, flags=re.MULTILINE)
    patches: list[FilePatch] = []
    for chunk in chunks:
        if not chunk.strip():
            continue
        if not chunk.startswith("diff --git "):
            raise DiffError("diff must use the git unified format")
        old_path, new_path = _paths(chunk)
        kind = "modify"
        path = new_path
        if old_path == "/dev/null":
            kind = "add"
        elif new_path == "/dev/null":
            kind = "delete"
            path = old_path
        hunks = _hunks(chunk)
        if kind != "delete" and not hunks:
            raise DiffError(f"no hunks for {path}")
        patches.append(FilePatch(path=path, kind=kind, hunks=hunks))
    if not patches:
        raise DiffError("diff did not contain a file")
    return patches


def apply_unified_diff(workspace: Path, diff: str) -> list[str]:
    changed: list[str] = []
    for patch in parse_unified_diff(diff):
        target = _safe_target(workspace, patch.path)
        if patch.kind == "delete":
            if target.exists():
                target.unlink()
            changed.append(patch.path)
            continue
        original = target.read_text(encoding="utf-8").splitlines() if target.exists() else []
        updated = original
        for hunk in patch.hunks:
            updated = _apply_hunk(updated, hunk)
        target.parent.mkdir(parents=True, exist_ok=True)
        text = "\n".join(updated)
        if updated:
            text += "\n"
        target.write_text(text, encoding="utf-8")
        changed.append(patch.path)
    return changed


def _paths(chunk: str) -> tuple[str, str]:
    old_path = ""
    new_path = ""
    for line in chunk.splitlines():
        if line.startswith("--- "):
            old_path = line[4:].split("\t", 1)[0].removeprefix("a/")
        elif line.startswith("+++ "):
            new_path = line[4:].split("\t", 1)[0].removeprefix("b/")
            break
    if not old_path or not new_path:
        raise DiffError("diff is missing ---/+++ headers")
    return old_path, new_path


def _hunks(chunk: str) -> list[Hunk]:
    lines = chunk.splitlines()
    hunks: list[Hunk] = []
    index = 0
    while index < len(lines):
        match = HUNK_HEADER.match(lines[index])
        if match is None:
            index += 1
            continue
        old_start = int(match.group(1))
        body: list[tuple[str, str]] = []
        index += 1
        while index < len(lines) and not lines[index].startswith("diff --git "):
            line = lines[index]
            if HUNK_HEADER.match(line):
                break
            if line.startswith("\\"):
                index += 1
                continue
            if not line:
                body.append((" ", ""))
            else:
                prefix, text = line[0], line[1:]
                if prefix not in {" ", "+", "-"}:
                    break
                body.append((prefix, text))
            index += 1
        hunks.append(Hunk(old_start=old_start, lines=body))
    return hunks


def _apply_hunk(original: list[str], hunk: Hunk) -> list[str]:
    start = 0 if hunk.old_start == 0 else hunk.old_start - 1
    if start > len(original):
        raise DiffError("hunk starts past the end of the file")
    result = original[:start]
    cursor = start
    for prefix, text in hunk.lines:
        if prefix in {" ", "-"}:
            if cursor >= len(original) or original[cursor] != text:
                actual = original[cursor] if cursor < len(original) else "<eof>"
                raise DiffError(f"hunk context mismatch: expected {text!r} found {actual!r}")
            if prefix == " ":
                result.append(original[cursor])
            cursor += 1
        else:
            result.append(text)
    result.extend(original[cursor:])
    return result


def _safe_target(workspace: Path, relative: str) -> Path:
    root = workspace.resolve()
    candidate = (root / relative).resolve()
    if not candidate.is_relative_to(root):
        raise DiffError("diff path escapes the workspace")
    return candidate
