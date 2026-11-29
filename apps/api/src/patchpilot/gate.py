from __future__ import annotations

import re
from typing import Any

from sandbox.diffutil import DiffError, parse_unified_diff
from sandbox.policy import is_blocked_path

SKIP_MARKERS = (
    "pytest.mark.skip",
    "pytest.skip",
    "pytest.importorskip",
    "pytest.mark.xfail",
    "unittest.skip",
)

TEST_DEF = re.compile(r"def (test_[A-Za-z0-9_]+)")


def evaluate_gate(
    *,
    diff: str,
    baseline: list[dict[str, str]],
    repro: list[dict[str, str]],
    after_target: list[dict[str, str]],
    after_full: list[dict[str, str]],
    repro_nodeid: str,
    max_lines: int = 200,
    max_bytes: int = 20_000,
) -> dict[str, Any]:
    """Decide whether a patch may be shown for approval. No model calls."""
    reasons: list[str] = []
    hard = False
    changed_lines, size = _diff_stats(diff)
    if changed_lines > max_lines or size > max_bytes:
        reasons.append(f"diff exceeds the size limit ({changed_lines} lines, {size} bytes)")
        hard = True
    for path in _paths(diff):
        blocked = is_blocked_path(path)
        if blocked:
            reasons.append(f"{blocked}: {path}")
            hard = True
    if _added_skip(diff):
        reasons.append("diff adds a skipped or xfailed test")
        hard = True
    deleted = _deleted_tests(diff)
    if deleted:
        reasons.append("diff deletes tests: " + ", ".join(sorted(deleted)))
        hard = True
    missing = _missing_tests(baseline, after_full)
    if missing:
        reasons.append("full suite no longer runs tests: " + ", ".join(sorted(missing)))
        hard = True

    repro_outcome = _outcome(repro, repro_nodeid)
    after_outcome = _outcome(after_target, repro_nodeid)
    if repro_outcome != "failed":
        reasons.append("new test did not fail on the base commit")
        hard = True
    if after_outcome != "passed":
        reasons.append("new test did not pass after the patch")
    new_failures = _new_failures(baseline, after_full)
    if new_failures:
        reasons.append("new failing tests: " + ", ".join(new_failures))
    extra_skips = _skip_increase(baseline, after_full)
    if extra_skips:
        reasons.append("more tests were skipped after the patch")
        hard = True

    return {
        "passed": not reasons,
        "hard_block": hard,
        "reasons": reasons,
        "changed_lines": changed_lines,
        "diff_bytes": size,
    }


def _diff_stats(diff: str) -> tuple[int, int]:
    changed = 0
    for line in diff.splitlines():
        if line.startswith(("diff ", "index ", "@@", "new file", "deleted file", "+++", "---")):
            continue
        if line.startswith(("+", "-")):
            changed += 1
    return changed, len(diff.encode())


def _paths(diff: str) -> list[str]:
    if not diff.strip():
        return []
    try:
        return [patch.path for patch in parse_unified_diff(diff)]
    except DiffError:
        paths: list[str] = []
        for line in diff.splitlines():
            if line.startswith("+++ b/"):
                paths.append(line.removeprefix("+++ b/"))
        return paths


def _added_skip(diff: str) -> bool:
    for line in diff.splitlines():
        if (
            line.startswith("+")
            and not line.startswith("+++")
            and any(marker in line for marker in SKIP_MARKERS)
        ):
            return True
    return False


def _deleted_tests(diff: str) -> set[str]:
    removed: set[str] = set()
    added: set[str] = set()
    for line in diff.splitlines():
        if line.startswith("+") and not line.startswith("+++"):
            added.update(TEST_DEF.findall(line[1:]))
        elif line.startswith("-") and not line.startswith("---"):
            removed.update(TEST_DEF.findall(line[1:]))
    return removed - added


def _missing_tests(before: list[dict[str, str]], after: list[dict[str, str]]) -> set[str]:
    before_ids = {case["nodeid"] for case in before}
    after_ids = {case["nodeid"] for case in after}
    return before_ids - after_ids


def _new_failures(before: list[dict[str, str]], after: list[dict[str, str]]) -> list[str]:
    before_failed = {case["nodeid"] for case in before if case["outcome"] == "failed"}
    return sorted(
        case["nodeid"]
        for case in after
        if case["outcome"] == "failed" and case["nodeid"] not in before_failed
    )


def _skip_increase(before: list[dict[str, str]], after: list[dict[str, str]]) -> bool:
    def skipped(cases: list[dict[str, str]]) -> int:
        return sum(1 for case in cases if case["outcome"] == "skipped")

    return skipped(after) > skipped(before)


def _outcome(cases: list[dict[str, str]], nodeid: str) -> str | None:
    for case in cases:
        if case["nodeid"] == nodeid or case["nodeid"].endswith(nodeid):
            return case["outcome"]
    return None
