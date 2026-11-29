from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import httpx
import jwt
from sandbox.diffutil import parse_unified_diff

from patchpilot.github.fake import GitHubWriteError, PullRequestRequest

API_VERSION = "2026-03-10"
API_ROOT = "https://api.github.com"


class HttpGitHub:
    """Installation-token client. The token stays in this object and is never logged."""

    def __init__(self, *, app_id: str, private_key: str, installation_id: int, client: httpx.AsyncClient | None = None) -> None:
        self.app_id = app_id
        self.private_key = private_key
        self.installation_id = installation_id
        self.client = client or httpx.AsyncClient(timeout=30)
        self._token = ""
        self._token_until = 0.0

    def app_jwt(self) -> str:
        now = int(time.time())
        token = jwt.encode(
            {"iat": now - 60, "exp": now + 540, "iss": self.app_id},
            self.private_key,
            algorithm="RS256",
        )
        return token if isinstance(token, str) else token.decode()

    async def installation_token(self) -> str:
        if self._token and time.time() < self._token_until:
            return self._token
        response = await self.client.post(
            f"{API_ROOT}/app/installations/{self.installation_id}/access_tokens",
            headers=self._headers(self.app_jwt()),
        )
        response.raise_for_status()
        body = response.json()
        self._token = str(body["token"])
        self._token_until = time.time() + 50 * 60
        return self._token

    async def current_sha(self, owner: str, name: str, branch: str) -> str:
        token = await self.installation_token()
        response = await self.client.get(
            f"{API_ROOT}/repos/{owner}/{name}/commits/{branch}",
            headers=self._headers(token),
        )
        response.raise_for_status()
        return str(response.json()["sha"])

    async def open_pull_request(self, request: PullRequestRequest) -> dict[str, Any]:
        if request.head_branch == request.base_branch or not request.head_branch.startswith("patchpilot/"):
            raise GitHubWriteError("refusing to write the default branch")
        token = await self.installation_token()
        remote = await self.current_sha(request.owner, request.name, request.base_branch)
        if remote != request.base_sha:
            raise GitHubWriteError("base commit moved")
        commit = await self._get(token, f"/repos/{request.owner}/{request.name}/git/commits/{request.base_sha}")
        tree_sha = str(commit["tree"]["sha"])
        tree_entries: list[dict[str, str]] = []
        for patch in parse_unified_diff(request.diff):
            if patch.kind == "delete":
                tree_entries.append({"path": patch.path, "mode": "100644", "type": "blob", "sha": ""})
                continue
            content = Path(request.workspace, patch.path).read_bytes() if request.workspace else b""
            blob = await self._post(
                token,
                f"/repos/{request.owner}/{request.name}/git/blobs",
                {"content": content.decode(), "encoding": "utf-8"},
            )
            tree_entries.append({"path": patch.path, "mode": "100644", "type": "blob", "sha": str(blob["sha"])})
        tree = await self._post(
            token,
            f"/repos/{request.owner}/{request.name}/git/trees",
            {"base_tree": tree_sha, "tree": [entry for entry in tree_entries if entry["sha"]]},
        )
        created = await self._post(
            token,
            f"/repos/{request.owner}/{request.name}/git/commits",
            {"message": request.title, "tree": tree["sha"], "parents": [request.base_sha]},
        )
        ref = f"refs/heads/{request.head_branch}"
        await self._post(
            token,
            f"/repos/{request.owner}/{request.name}/git/refs",
            {"ref": ref, "sha": created["sha"]},
        )
        pull = await self._post(
            token,
            f"/repos/{request.owner}/{request.name}/pulls",
            {"title": request.title, "body": request.body, "head": request.head_branch, "base": request.base_branch},
        )
        return {
            "number": pull["number"],
            "url": pull["html_url"],
            "head_branch": request.head_branch,
            "base_branch": request.base_branch,
            "body": request.body,
            "idempotency_key": request.idempotency_key,
        }

    async def _get(self, token: str, path: str) -> dict[str, Any]:
        response = await self.client.get(f"{API_ROOT}{path}", headers=self._headers(token))
        response.raise_for_status()
        body = response.json()
        return body if isinstance(body, dict) else {}

    async def _post(self, token: str, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        response = await self.client.post(f"{API_ROOT}{path}", headers=self._headers(token), json=payload)
        response.raise_for_status()
        body = response.json()
        return body if isinstance(body, dict) else {}

    def _headers(self, token: str) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": API_VERSION,
            "User-Agent": "patchpilot",
        }
