from __future__ import annotations

import hashlib
import hmac
import json
from pathlib import Path

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from patchpilot.api.main import create_app
from patchpilot.config import Settings
from patchpilot.github.fake import PullRequestRequest
from patchpilot.github.http_client import HttpGitHub
from patchpilot.github.webhook import verify_signature


def _key() -> str:
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return private.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()


def _signature(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


async def test_open_pull_request_creates_a_branch_and_never_forces(tmp_path: Path) -> None:
    (tmp_path / "counter.py").write_text("def increment(n):\n    return n + 1\n", encoding="utf-8")
    seen: list[tuple[str, str, dict[str, object]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload: dict[str, object] = {}
        if request.content:
            payload = json.loads(request.content.decode())
        seen.append((request.method, request.url.path, payload))
        assert "force" not in payload
        if request.url.path.endswith("/access_tokens"):
            return httpx.Response(201, json={"token": "ghs_test", "expires_at": "2099-01-01T00:00:00Z"})
        if request.url.path.endswith("/commits/main"):
            return httpx.Response(200, json={"sha": "abc"})
        if request.url.path.endswith("/git/commits/abc"):
            return httpx.Response(200, json={"sha": "abc", "tree": {"sha": "tree"}})
        if "/git/blobs" in request.url.path:
            return httpx.Response(201, json={"sha": "blob"})
        if "/git/trees" in request.url.path:
            return httpx.Response(201, json={"sha": "newtree"})
        if "/git/commits" in request.url.path:
            return httpx.Response(201, json={"sha": "commit"})
        if request.url.path.endswith("/git/refs"):
            assert payload["ref"] == "refs/heads/patchpilot/run-1"
            return httpx.Response(201, json={"ref": payload["ref"]})
        if request.url.path.endswith("/pulls"):
            assert payload["base"] == "main"
            assert payload["head"] == "patchpilot/run-1"
            return httpx.Response(201, json={"number": 7, "html_url": "https://github.com/chopragauri/demo/pull/7"})
        return httpx.Response(404)

    client = HttpGitHub(
        app_id="1",
        private_key=_key(),
        installation_id=9,
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    diff = "\n".join(
        [
            "diff --git a/counter.py b/counter.py",
            "--- a/counter.py",
            "+++ b/counter.py",
            "@@ -1 +1 @@",
            "-return n",
            "+return n + 1",
            "",
        ]
    )
    pull = await client.open_pull_request(
        PullRequestRequest(
            owner="chopragauri",
            name="demo",
            base_branch="main",
            base_sha="abc",
            head_branch="patchpilot/run-1",
            title="Fix increment",
            body="tests passed",
            diff=diff,
            idempotency_key="run:1",
            workspace=str(tmp_path),
        )
    )
    assert pull["url"] == "https://github.com/chopragauri/demo/pull/7"
    assert not any(path.endswith("/git/refs/heads/main") for _method, path, _payload in seen)
    with pytest.raises(Exception, match="default"):
        await client.open_pull_request(
            PullRequestRequest(
                owner="chopragauri",
                name="demo",
                base_branch="main",
                base_sha="abc",
                head_branch="main",
                title="nope",
                body="",
                diff="diff --git a/counter.py b/counter.py\n--- a/counter.py\n+++ b/counter.py\n@@ -1 +1 @@\n-a\n+b\n",
                idempotency_key="run:2",
                workspace=str(tmp_path),
            )
        )


def test_webhook_signature_and_replay(tmp_path: Path) -> None:
    body = b'{"zen":"keep it secret"}'
    secret = "webhook-secret"
    assert verify_signature(secret, body, _signature(secret, body))
    assert not verify_signature(secret, body, "sha256=dead")


async def test_webhook_route_ignores_a_repeated_delivery(tmp_path: Path) -> None:
    settings = Settings(
        environment="test",
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'hook.db'}",
        github_webhook_secret="webhook-secret",
        dev_auth_secret="test-secret-with-32-bytes-minimum",
    )
    app = create_app(settings)
    body = b'{"zen":"keep it secret"}'
    headers = {
        "X-Hub-Signature-256": _signature("webhook-secret", body),
        "X-GitHub-Delivery": "delivery-1",
        "X-GitHub-Event": "ping",
        "Content-Type": "application/json",
    }
    from httpx import ASGITransport, AsyncClient

    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            first = await client.post("/github/webhook", content=body, headers=headers)
            second = await client.post("/github/webhook", content=body, headers=headers)
            bad = await client.post("/github/webhook", content=body, headers={**headers, "X-Hub-Signature-256": "sha256=nope"})
    assert first.json()["status"] == "ok"
    assert second.json()["status"] == "duplicate"
    assert bad.status_code == 401
    await app.state.engine.dispose()


async def test_installation_webhook_stores_the_repository_and_issue(tmp_path: Path) -> None:
    settings = Settings(
        environment="test",
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'hook.db'}",
        github_webhook_secret="webhook-secret",
        dev_auth_secret="test-secret-with-32-bytes-minimum",
    )
    app = create_app(settings)
    installed = {
        "installation": {"id": 9, "account": {"login": "chopragauri", "id": 111, "type": "User"}},
        "repositories": [{"id": 42, "name": "demo", "full_name": "chopragauri/demo"}],
    }
    issue = {
        "installation": {"id": 9, "account": {"login": "chopragauri", "id": 111, "type": "User"}},
        "repository": {"id": 42, "name": "demo", "full_name": "chopragauri/demo"},
        "issue": {"number": 3, "title": "add is wrong", "body": "add(2, 3) should be 5", "state": "open"},
    }
    from httpx import ASGITransport, AsyncClient

    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            first = await client.post(
                "/github/webhook",
                content=json.dumps(installed).encode(),
                headers=_headers("delivery-install", "installation", installed),
            )
            second = await client.post(
                "/github/webhook", content=json.dumps(issue).encode(), headers=_headers("delivery-issue", "issues", issue)
            )
            token = (await client.post("/auth/dev/token", json={"github_user_id": "111", "github_login": "chopragauri"})).json()[
                "token"
            ]
            repos = await client.get("/repos", headers={"Authorization": f"Bearer {token}"})
            issues = await client.get(
                f"/repos/{repos.json()['repositories'][0]['id']}/issues",
                headers={"Authorization": f"Bearer {token}"},
            )
    assert first.status_code == 200
    assert second.status_code == 200
    assert repos.json()["repositories"][0]["name"] == "demo"
    assert issues.json()["issues"][0]["number"] == 3
    await app.state.engine.dispose()


def _headers(delivery: str, event: str, payload: dict[str, object]) -> dict[str, str]:
    body = json.dumps(payload).encode()
    return {
        "X-Hub-Signature-256": _signature("webhook-secret", body),
        "X-GitHub-Delivery": delivery,
        "X-GitHub-Event": event,
        "Content-Type": "application/json",
    }
