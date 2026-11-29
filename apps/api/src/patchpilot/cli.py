from __future__ import annotations

import argparse
import asyncio
import tempfile
from pathlib import Path

from patchpilot.local_run import execute_local_task


def main() -> None:
    parser = argparse.ArgumentParser(description="PatchPilot local runner")
    parser.add_argument("command", choices=["local-task"])
    parser.add_argument("--yes", action="store_true", help="Approve the patch after the gate pauses")
    args = parser.parse_args()
    if args.command == "local-task":
        asyncio.run(_local_task(args.yes))


async def _local_task(approve: bool) -> None:
    with tempfile.TemporaryDirectory(prefix="patchpilot-local-") as directory:
        result = await execute_local_task(Path(directory), approve=approve)
    state = result["state"]
    gate = state.get("gate") or {}
    print("scripted fixture, not an eval")
    print(f"paused={result['paused']}")
    print(f"gate_passed={gate.get('passed')}")
    print(f"gate_reasons={gate.get('reasons')}")
    repro = _outcomes(state.get("repro_report") or [])
    after = _outcomes(state.get("after_target") or [])
    print(f"repro={repro}")
    print(f"after={after}")
    pull = state.get("pull_request") or {}
    if pull.get("url"):
        print(f"pr={pull['url']}")
    if state.get("give_up_reason") and not pull.get("url"):
        print(f"stopped={state['give_up_reason']}")


def _outcomes(cases: list[dict[str, str]]) -> str:
    return ",".join(f"{case['nodeid']}:{case['outcome']}" for case in cases)


if __name__ == "__main__":
    main()
