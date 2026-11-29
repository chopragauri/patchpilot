from __future__ import annotations

import pytest

from patchpilot.github.fake import FakeGitHub, GitHubWriteError, PullRequestRequest


def _request(key: str = "run:1", base: str = "abc") -> PullRequestRequest:
    return PullRequestRequest(
        owner="chopragauri",
        name="demo",
        base_branch="main",
        base_sha=base,
        head_branch="patchpilot/run-1",
        title="Fix increment",
        body="tests passed",
        diff="diff",
        idempotency_key=key,
    )


async def test_open_pull_request_is_idempotent() -> None:
    github = FakeGitHub(base_sha="abc")
    first = await github.open_pull_request(_request())
    second = await github.open_pull_request(_request())
    assert first["url"] == second["url"]
    assert github.mutations == ["create_ref", "create_commit", "create_pull"]


async def test_open_pull_request_refuses_a_moved_base_and_the_default_branch() -> None:
    github = FakeGitHub(base_sha="abc")
    github.current["main"] = "def"
    with pytest.raises(GitHubWriteError, match="moved"):
        await github.open_pull_request(_request())
    assert github.mutations == []
    with pytest.raises(GitHubWriteError, match="default"):
        await github.open_pull_request(_request(base="def") and _replaced_branch())
    assert github.mutations == []


def _replaced_branch() -> PullRequestRequest:
    request = _request(base="def")
    request.head_branch = "main"
    return request
