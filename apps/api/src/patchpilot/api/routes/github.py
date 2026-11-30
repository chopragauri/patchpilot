from __future__ import annotations

import json
from datetime import UTC, datetime

from fastapi import APIRouter, Header, HTTPException, Request

from patchpilot.api.store import new_id
from patchpilot.db.models import WebhookDelivery
from patchpilot.github.sync import apply_webhook
from patchpilot.github.webhook import verify_signature

router = APIRouter()


@router.post("/github/webhook")
async def webhook(
    request: Request,
    x_hub_signature_256: str = Header(default=""),
    x_github_delivery: str = Header(default=""),
    x_github_event: str = Header(default=""),
) -> dict[str, str]:
    body = await request.body()
    secret = request.app.state.settings.github_webhook_secret
    if not secret or not verify_signature(secret, body, x_hub_signature_256):
        raise HTTPException(status_code=401, detail="bad signature")
    if not x_github_delivery:
        raise HTTPException(status_code=400, detail="missing delivery")
    async with request.app.state.sessionmaker() as session:
        from sqlalchemy import select

        found = await session.scalar(select(WebhookDelivery).where(WebhookDelivery.delivery_id == x_github_delivery))
        if found is not None:
            return {"status": "duplicate"}
        session.add(
            WebhookDelivery(
                id=new_id(),
                delivery_id=x_github_delivery,
                event_name=x_github_event or "unknown",
                received_at=datetime.now(UTC),
            )
        )
        try:
            payload = json.loads(body.decode() or "{}")
        except json.JSONDecodeError:
            payload = {}
        if isinstance(payload, dict):
            await apply_webhook(session, x_github_event, payload)
        await session.commit()
    return {"status": "ok"}
