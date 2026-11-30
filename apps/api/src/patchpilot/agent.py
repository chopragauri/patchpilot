from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langgraph.types import interrupt
from pydantic import BaseModel, Field
from typing_extensions import TypedDict

from patchpilot.gate import evaluate_gate
from patchpilot.github.fake import FakeGitHub, GitHubWriteError, PullRequestRequest
from patchpilot.llm import LLMClient, Usage
from patchpilot.mcp_adapter import SandboxTools
from patchpilot.prompts import SYSTEM_PROMPT, untrusted
from patchpilot.symbols import code_from_numbered, symbol_map
from patchpilot.workspace import diff_since


class AgentState(TypedDict, total=False):
    run_id: str
    issue_title: str
    issue_body: str
    workspace: str
    base_commit: str
    default_branch: str
    owner: str
    repo: str
    repro_test_path: str
    repro_nodeid: str
    baseline: list[dict[str, str]]
    repro_report: list[dict[str, str]]
    snippets: list[dict[str, str]]
    symbol_map: list[dict[str, Any]]
    plan: str
    proposed_diff: str
    diff: str
    patch_result: str
    edit_round: int
    max_rounds: int
    skip_reproduce: bool
    after_target: list[dict[str, str]]
    after_full: list[dict[str, str]]
    gate: dict[str, Any]
    approval: dict[str, str]
    review_comment: str
    pull_request: dict[str, Any]
    give_up_reason: str
    steps: int
    tokens_in: int
    tokens_out: int
    started_at: float
    tool_calls: int


class ReproOutput(BaseModel):
    can_reproduce: bool
    reason: str = ""
    test_path: str = ""
    test_source: str = ""


class ReadRange(BaseModel):
    path: str
    start: int = 1
    end: int = 200


class LocalizeOutput(BaseModel):
    reads: list[ReadRange] = Field(default_factory=list)
    notes: str = ""


class PlanOutput(BaseModel):
    plan: str
    target_files: list[str] = Field(default_factory=list)


class EditOutput(BaseModel):
    diff: str
    explanation: str = ""


@dataclass
class RunLimits:
    max_steps: int = 40
    max_tokens: int = 200_000
    max_seconds: int = 600
    max_cost_usd: float = 2.0
    input_price: float = 0.0
    output_price: float = 0.0
    max_rounds: int = 3
    max_diff_lines: int = 200
    max_diff_bytes: int = 20_000


@dataclass
class RunContext:
    llm: LLMClient
    tools: SandboxTools
    github: FakeGitHub
    limits: RunLimits
    auto_approve: bool = False


def build_graph(checkpointer: Any) -> Any:
    graph: StateGraph[AgentState, RunContext, AgentState, AgentState] = StateGraph(AgentState, context_schema=RunContext)
    graph.add_node("intake", intake)
    graph.add_node("reproduce", reproduce)
    graph.add_node("localize", localize)
    graph.add_node("plan", plan)
    graph.add_node("edit", edit)
    graph.add_node("test", test)
    graph.add_node("gate", gate)
    graph.add_node("approval", approval)
    graph.add_node("open_pr", open_pr)
    graph.add_node("give_up", give_up)
    graph.add_edge(START, "intake")
    graph.add_edge("intake", "reproduce")
    graph.add_conditional_edges("reproduce", _after_reproduce, {"localize": "localize", "give_up": "give_up"})
    graph.add_conditional_edges("localize", _after_localize, {"plan": "plan", "give_up": "give_up"})
    graph.add_conditional_edges("plan", _after_plan, {"edit": "edit", "give_up": "give_up"})
    graph.add_edge("edit", "test")
    graph.add_edge("test", "gate")
    graph.add_conditional_edges(
        "gate",
        _route_gate,
        {"approval": "approval", "edit": "edit", "give_up": "give_up"},
    )
    graph.add_conditional_edges(
        "approval",
        _route_approval,
        {"open_pr": "open_pr", "edit": "edit", "give_up": "give_up"},
    )
    graph.add_edge("open_pr", END)
    graph.add_edge("give_up", END)
    return graph.compile(checkpointer=checkpointer)


async def intake(state: AgentState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    del runtime
    return {
        "steps": state.get("steps", 0) + 1,
        "started_at": state.get("started_at") or time.time(),
        "edit_round": state.get("edit_round", 0),
        "max_rounds": state.get("max_rounds", 3),
        "tokens_in": state.get("tokens_in", 0),
        "tokens_out": state.get("tokens_out", 0),
        "tool_calls": state.get("tool_calls", 0),
    }


async def reproduce(state: AgentState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    if state.get("skip_reproduce"):
        return {"repro_nodeid": "", "repro_report": [], "baseline": []}
    blocked = _budget(state, runtime.context.limits)
    if blocked:
        return _stop(state, blocked)
    baseline = await _tests(state, runtime, [])
    decision, usage = await _ask(
        runtime,
        "repro",
        ReproOutput,
        untrusted("issue", f"{state['issue_title']}\n\n{state['issue_body']}"),
    )
    update = _usage(state, usage)
    if not decision.can_reproduce or not decision.test_path or not decision.test_source:
        return {**update, "give_up_reason": decision.reason or "could not write a failing test"}
    created = await _tool(
        state,
        runtime,
        "apply_patch",
        {"diff": new_file_diff(decision.test_path, decision.test_source)},
    )
    if created.startswith("error:"):
        return {**update, "give_up_reason": created}
    report = await _tests(state, runtime, [decision.test_path, "-q"])
    nodeid = _failed_nodeid(report, decision.test_path)
    if nodeid is None:
        return {**update, "give_up_reason": "new test did not fail on the base commit"}
    return {
        **update,
        "baseline": baseline,
        "repro_report": report,
        "repro_test_path": decision.test_path,
        "repro_nodeid": nodeid,
    }


async def localize(state: AgentState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    blocked = _budget(state, runtime.context.limits)
    if blocked:
        return _stop(state, blocked)
    term = _search_term(state["issue_title"], state["issue_body"])
    hits = await _tool(state, runtime, "search", {"query": term, "path": "."})
    decision, usage = await _ask(
        runtime,
        "localize",
        LocalizeOutput,
        untrusted("search", hits) + "\n" + untrusted("failure", json.dumps(state.get("repro_report", []))),
    )
    snippets: list[dict[str, str]] = []
    symbols: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in decision.reads:
        numbered = await _tool(
            state,
            runtime,
            "read_file",
            {"path": item.path, "start": item.start, "end": item.end},
        )
        snippets.append({"path": item.path, "text": numbered})
        if item.path not in seen and item.start == 1:
            symbols.extend(symbol_map(code_from_numbered(numbered), item.path))
            seen.add(item.path)
    return {**_usage(state, usage), "snippets": snippets, "symbol_map": symbols}


async def plan(state: AgentState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    blocked = _budget(state, runtime.context.limits)
    if blocked:
        return _stop(state, blocked)
    decision, usage = await _ask(
        runtime,
        "plan",
        PlanOutput,
        _context_packet(state),
    )
    return {**_usage(state, usage), "plan": decision.plan}


async def edit(state: AgentState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    blocked = _budget(state, runtime.context.limits)
    if blocked:
        return _stop(state, blocked)
    comment = state.get("review_comment", "")
    packet = _context_packet(state)
    if comment:
        packet += "\n" + untrusted("review", comment)
    decision, usage = await _ask(runtime, "edit", EditOutput, packet)
    result = await _tool(state, runtime, "apply_patch", {"diff": decision.diff})
    return {
        **_usage(state, usage),
        "proposed_diff": decision.diff,
        "patch_result": result,
        "edit_round": state.get("edit_round", 0) + 1,
        "plan": state.get("plan", "") + ("\n" + decision.explanation if decision.explanation else ""),
    }


async def test(state: AgentState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    repro_path = state.get("repro_test_path") or ""
    target_args = [repro_path, "-q"] if repro_path else ["-q"]
    target = await _tests(state, runtime, target_args)
    full = await _tests(state, runtime, ["-q"])
    return {"after_target": target, "after_full": full, "steps": state.get("steps", 0) + 1}


async def gate(state: AgentState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    shipped = diff_since(Path(state["workspace"]), state["base_commit"])
    limits = runtime.context.limits
    proposed = evaluate_gate(
        diff=state.get("proposed_diff", ""),
        baseline=state.get("baseline", []),
        repro=state.get("repro_report", []),
        after_target=state.get("after_target", []),
        after_full=state.get("after_full", []),
        repro_nodeid=state.get("repro_nodeid", ""),
        max_lines=limits.max_diff_lines,
        max_bytes=limits.max_diff_bytes,
    )
    actual = evaluate_gate(
        diff=shipped,
        baseline=state.get("baseline", []),
        repro=state.get("repro_report", []),
        after_target=state.get("after_target", []),
        after_full=state.get("after_full", []),
        repro_nodeid=state.get("repro_nodeid", ""),
        max_lines=limits.max_diff_lines,
        max_bytes=limits.max_diff_bytes,
    )
    reasons = list(dict.fromkeys([*proposed["reasons"], *actual["reasons"]]))
    verdict = {
        "passed": proposed["passed"] and actual["passed"],
        "hard_block": proposed["hard_block"] or actual["hard_block"],
        "reasons": reasons,
    }
    update: dict[str, Any] = {"gate": verdict, "diff": shipped, "steps": state.get("steps", 0) + 1}
    if verdict["hard_block"]:
        update["give_up_reason"] = "; ".join(reasons) or "gate blocked the patch"
    return update


async def approval(state: AgentState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    """Pause before any write. Resume restarts this function, so the interrupt is first."""
    payload = {
        "diff": state.get("diff", ""),
        "proposed_diff": state.get("proposed_diff", ""),
        "plan": state.get("plan", ""),
        "gate": state.get("gate", {}),
        "repro_report": state.get("repro_report", []),
        "after_target": state.get("after_target", []),
        "after_full": state.get("after_full", []),
    }
    gate_result: dict[str, Any] = dict(state.get("gate") or {})
    if runtime.context.auto_approve:
        raw: Any = {
            "decision": "approve" if gate_result.get("passed") else "reject",
            "comment": "eval auto-approver",
        }
    else:
        raw = interrupt(payload)
    decision: dict[str, Any]
    if isinstance(raw, dict):
        decision = {str(key): value for key, value in raw.items()}
    else:
        decision = {"decision": "reject", "comment": "unreadable approval"}
    update: dict[str, Any] = {"approval": decision, "steps": state.get("steps", 0) + 1}
    if decision.get("decision") == "changes":
        update["review_comment"] = str(decision.get("comment", ""))
    if decision.get("decision") == "reject":
        update["give_up_reason"] = "rejected by reviewer"
    return update


async def open_pr(state: AgentState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    gate_result = state.get("gate") or {}
    approval_result = state.get("approval") or {}
    if not gate_result.get("passed") or approval_result.get("decision") != "approve":
        return _stop(state, "pull request refused without a passing gate and approval")
    head = f"patchpilot/run-{state['run_id']}"
    request = PullRequestRequest(
        owner=state["owner"],
        name=state["repo"],
        base_branch=state["default_branch"],
        base_sha=state["base_commit"],
        head_branch=head,
        title=state["issue_title"],
        body=_pull_body(state),
        diff=state.get("diff", ""),
        idempotency_key=f"run:{state['run_id']}",
        workspace=state.get("workspace", ""),
    )
    try:
        pull = await runtime.context.github.open_pull_request(request)
    except GitHubWriteError as exc:
        return _stop(state, str(exc))
    return {"pull_request": pull, "head_branch": head, "steps": state.get("steps", 0) + 1}


async def give_up(state: AgentState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    del runtime
    return {
        "give_up_reason": state.get("give_up_reason") or "stopped",
        "steps": state.get("steps", 0) + 1,
    }


def _after_reproduce(state: AgentState) -> str:
    return "give_up" if state.get("give_up_reason") else "localize"


def _after_localize(state: AgentState) -> str:
    return "give_up" if state.get("give_up_reason") else "plan"


def _after_plan(state: AgentState) -> str:
    return "give_up" if state.get("give_up_reason") else "edit"


def _route_gate(state: AgentState) -> str:
    verdict = state.get("gate") or {}
    if verdict.get("passed"):
        return "approval"
    if verdict.get("hard_block") or state.get("edit_round", 0) >= state.get("max_rounds", 3):
        return "give_up"
    return "edit"


def _route_approval(state: AgentState) -> str:
    decision = (state.get("approval") or {}).get("decision")
    if decision == "approve":
        return "open_pr"
    if decision == "changes" and state.get("edit_round", 0) < state.get("max_rounds", 3):
        return "edit"
    return "give_up"


def _budget(state: AgentState, limits: RunLimits) -> str | None:
    if state.get("steps", 0) >= limits.max_steps:
        return "step budget exhausted"
    tokens = state.get("tokens_in", 0) + state.get("tokens_out", 0)
    if tokens >= limits.max_tokens:
        return "token budget exhausted"
    cost = _cost(state, limits)
    if limits.max_cost_usd and cost >= limits.max_cost_usd and (limits.input_price or limits.output_price):
        return "cost budget exhausted"
    started = state.get("started_at") or time.time()
    if time.time() - started >= limits.max_seconds:
        return "time budget exhausted"
    return None


def _cost(state: AgentState, limits: RunLimits) -> float:
    return (state.get("tokens_in", 0) * limits.input_price + state.get("tokens_out", 0) * limits.output_price) / 1_000_000


def _stop(state: AgentState, reason: str) -> dict[str, Any]:
    return {"give_up_reason": reason, "steps": state.get("steps", 0) + 1}


def _usage(state: AgentState, usage: Usage) -> dict[str, Any]:
    return {
        "tokens_in": state.get("tokens_in", 0) + usage.input_tokens,
        "tokens_out": state.get("tokens_out", 0) + usage.output_tokens,
        "steps": state.get("steps", 0) + 1,
    }


async def _ask(runtime: Runtime[RunContext], schema_name: str, schema: type[Any], user: str) -> tuple[Any, Usage]:
    return await runtime.context.llm.complete(
        schema_name=schema_name,
        schema=schema,
        system=SYSTEM_PROMPT,
        user=user,
    )


async def _tool(state: AgentState, runtime: Runtime[RunContext], name: str, arguments: dict[str, Any]) -> str:
    del state
    return await runtime.context.tools.call(name, arguments)


async def _tests(state: AgentState, runtime: Runtime[RunContext], args: list[str]) -> list[dict[str, str]]:
    raw = await _tool(state, runtime, "run_tests", {"args": args or ["-q"]})
    payload = json.loads(raw)
    cases = payload.get("tests")
    if not isinstance(cases, list):
        return []
    return [case for case in cases if isinstance(case, dict)]


def _failed_nodeid(cases: list[dict[str, str]], path: str) -> str | None:
    module = path.removesuffix(".py").replace("/", ".")
    for case in cases:
        nodeid = case.get("nodeid", "")
        failed = case.get("outcome") == "failed"
        if failed and (path in nodeid or module in nodeid):
            return nodeid
    return None


def _search_term(title: str, body: str) -> str:
    words = re.findall(r"[A-Za-z_][A-Za-z0-9_]{3,}", f"{title}\n{body}")
    skipped = {"this", "that", "with", "from", "when", "does", "return", "returns", "should"}
    for word in words:
        if str(word).lower() not in skipped:
            return str(word)
    return "def"


def _context_packet(state: AgentState) -> str:
    parts = [
        untrusted("issue", f"{state.get('issue_title', '')}\n\n{state.get('issue_body', '')}"),
        untrusted("plan", state.get("plan", "")),
        untrusted("symbols", json.dumps(state.get("symbol_map", []))),
    ]
    for snippet in state.get("snippets", []):
        parts.append(untrusted("code", f"{snippet['path']}\n{snippet['text']}"))
    return "\n".join(parts)


def new_file_diff(path: str, content: str) -> str:
    lines = content.splitlines() or [""]
    body = "\n".join(f"+{line}" for line in lines)
    return (
        f"diff --git a/{path} b/{path}\nnew file mode 100644\n--- /dev/null\n+++ b/{path}\n@@ -0,0 +1,{len(lines)} @@\n{body}\n"
    )


def _pull_body(state: AgentState) -> str:
    gate_result = state.get("gate") or {}
    return "\n".join(
        [
            state.get("plan", ""),
            "",
            f"Gate passed: {gate_result.get('passed')}",
            f"New test: {state.get('repro_nodeid', '')}",
        ]
    )
