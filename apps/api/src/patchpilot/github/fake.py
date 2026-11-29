from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


class GitHubWriteError(RuntimeError):
    pass


@dataclass
class PullRequestRequest:
    owner: str
    name: str
    base_branch: str
    base_sha: str
    head_branch: str
    title: str
    body: str
    diff: str
    idempotency_key: str
    workspace: str = ""


@dataclass
class FakeGitHub:
    """Records writes. It has no force-push and cannot update the default branch."""

    base_sha: str
    current: dict[str, str] = field(default_factory=dict)
    pulls: dict[str, dict[str, Any]] = field(default_factory=dict)
    mutations: list[str] = field(default_factory=list)

    async def current_sha(self, owner: str, name: str, branch: str) -> str:
        del owner, name
        return self.current.get(branch, self.base_sha)

    async def open_pull_request(self, request: PullRequestRequest) -> dict[str, Any]:
        if request.head_branch == request.base_branch or not request.head_branch.startswith("patchpilot/"):
            raise GitHubWriteError("refusing to write the default branch")
        existing = self.pulls.get(request.idempotency_key)
        if existing is not None:
            return existing
        remote_sha = await self.current_sha(request.owner, request.name, request.base_branch)
        if remote_sha != request.base_sha:
            raise GitHubWriteError("base commit moved")
        self.mutations.extend(["create_ref", "create_commit", "create_pull"])
        number = len(self.pulls) + 1
        pull = {
            "number": number,
            "url": f"https://github.com/{request.owner}/{request.name}/pull/{number}",
            "head_branch": request.head_branch,
            "base_branch": request.base_branch,
            "body": request.body,
            "idempotency_key": request.idempotency_key,
        }
        self.pulls[request.idempotency_key] = pull
        self.current[request.head_branch] = "head-" + request.base_sha[:8]
        return pull
