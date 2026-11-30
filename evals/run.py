from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
from pathlib import Path
from typing import Any

from evals.catalog import tasks_for_split
from evals.harness import run_split
from patchpilot.llm import build_llm
from patchpilot.prompts import PROMPT_VERSION


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run PatchPilot evals")
    parser.add_argument("--split", default="heldout", choices=["dev", "heldout", "all"])
    parser.add_argument("--baseline", default="C", choices=["A", "B", "C"])
    parser.add_argument("--output", default="var/eval-report.json")
    args = parser.parse_args(argv)
    provider = os.environ.get("LLM_PROVIDER", "")
    model = os.environ.get("LLM_MODEL", "")
    key = os.environ.get("LLM_API_KEY", "")
    limit = int(os.environ.get("EVAL_CALL_LIMIT", "0") or "0")
    if provider and model and key and limit > 0:
        report = asyncio.run(run_split(args.split, args.baseline, build_llm(provider, model, key), limit))
        report["commit_hash"] = _commit_hash()
        report["model"] = model
        report["provider"] = provider
    else:
        report = build_report(args.split, args.baseline)
    destination = Path(args.output)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(report["status"])
    return 0


def build_report(split: str, baseline: str) -> dict[str, Any]:
    tasks = tasks_for_split(split)
    provider = os.environ.get("LLM_PROVIDER", "")
    model = os.environ.get("LLM_MODEL", "")
    key = os.environ.get("LLM_API_KEY", "")
    limit = int(os.environ.get("EVAL_CALL_LIMIT", "0") or "0")
    report: dict[str, Any] = {
        "status": "not run",
        "reason": "LLM_PROVIDER, LLM_MODEL, and LLM_API_KEY are required",
        "split": split,
        "baseline": baseline,
        "task_count": len(tasks),
        "prompt_version": PROMPT_VERSION,
        "commit_hash": _commit_hash(),
        "model": model or None,
        "provider": provider or None,
    }
    if provider and model and key and limit <= 0:
        report["reason"] = "EVAL_CALL_LIMIT is 0"
    elif provider and model and key:
        report["reason"] = "the CLI runs this split; the API only reports a saved result"
    return report


def _commit_hash() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return "unknown"


if __name__ == "__main__":
    raise SystemExit(main())
