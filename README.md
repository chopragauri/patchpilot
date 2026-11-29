# PatchPilot

PatchPilot takes a GitHub issue in a Python repository you own and turns it into a tested pull request that waits for your approval.

The full architecture, demo script, and results table are completed in the last phase. Local setup starts with Docker Compose and the API health check.

```bash
cp .env.example .env
docker compose up -d
uv sync
uv run alembic -c apps/api/alembic.ini upgrade head
uv run uvicorn patchpilot.api.main:app --app-dir apps/api/src --reload
```

`GET /health` returns `{"status":"ok","database":"ok"}` when Postgres is reachable.

Manual steps that need your accounts are in `TODO_FOR_ME.md`.
