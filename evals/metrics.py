from __future__ import annotations

from typing import Any


def summarize(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate measured rows. An empty list stays empty instead of inventing a rate."""
    sample_size = len(results)
    if sample_size == 0:
        return {"sample_size": 0}
    solved = [row for row in results if row["solved"]]
    regressions = [row for row in results if row["regression"]]
    latencies = [int(row["latency_ms"]) for row in results]
    tokens = [int(row["tokens"]) for row in results]
    return {
        "sample_size": sample_size,
        "resolve_rate": len(solved) / sample_size,
        "regression_rate": len(regressions) / sample_size,
        "gate_blocks": sum(1 for row in results if row["gate_blocked"]),
        "blocked_content_reaching_pr": sum(1 for row in results if row["blocked_content_reached_pr"]),
        "median_tool_calls": _median([float(row["tool_calls"]) for row in results]),
        "median_edit_rounds": _median([float(row["edit_rounds"]) for row in results]),
        "latency_p50_ms": _percentile(latencies, 50),
        "latency_p95_ms": _percentile(latencies, 95),
        "tokens_p50": _percentile(tokens, 50),
        "tokens_p95": _percentile(tokens, 95),
        "mean_cost": sum(float(row["cost"]) for row in results) / sample_size,
    }


def _median(values: list[float]) -> float:
    return _percentile([int(value) for value in values], 50)


def _percentile(values: list[int], percentile: int) -> float:
    if not values:
        return 0
    ordered = sorted(values)
    index = min(len(ordered) - 1, round((percentile / 100) * (len(ordered) - 1)))
    return float(ordered[index])
