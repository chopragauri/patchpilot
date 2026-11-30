# PatchPilot

PatchPilot turns a GitHub issue in a Python repository you own into a pull request. It writes a regression test, edits the code, runs pytest in a sandbox, and waits for you to approve the diff before anything is pushed.

Version 1 supports pytest repositories on an allowlist.

There is one branch: `main`. Clone that and follow the demo below.

## Repository layout

```
apps/api/src/patchpilot/   API, agent graph, gate, GitHub client, checkout
apps/web/                  Next.js review UI
sandbox/                   Command allowlist, diff apply, container entrypoint
evals/                     30 hidden-test tasks, baselines A/B/C, CLI
deploy/                    systemd unit for the API
tests/                     pytest
```

| Piece | Role |
| --- | --- |
| `patchpilot.api` | HTTP, auth, webhooks, run persistence |
| `patchpilot.agent` | LangGraph: reproduce, edit, test, gate, approval, pull request |
| `patchpilot.checkout` | Copies the local fixture or clones a git URL. Tokens are not left in `.git/config` |
| `patchpilot.sandbox` | One process per local run. Pytest starts separately, with network off |
| `sandbox/policy.py` | Blocks CI, secret, and dependency paths |
| `evals` | Hidden tests the agent cannot read |

## Demo without Docker

From the repository root:

```bash
uv sync --group dev
mkdir -p var/workspaces
ENVIRONMENT=development \
DATABASE_URL=sqlite+aiosqlite:///./var/dev.db \
SANDBOX_BACKEND=local \
DEV_AUTH_SECRET=local-development-secret-32-chars \
WORKSPACE_ROOT=./var/workspaces \
uv run uvicorn patchpilot.api.main:app --app-dir apps/api/src --host 127.0.0.1 --port 8000
```

In a second terminal:

```bash
cd apps/web
npm ci
NEXT_PUBLIC_API_URL=http://127.0.0.1:8000 NEXT_PUBLIC_ENVIRONMENT=development npm run dev
```

Open http://127.0.0.1:3000/repos. Use **Dev sign in** (user id `111`), then **Seed local task**. Start the issue, wait for `waiting_approval`, and approve. The new test fails before the patch and passes after it. The pull request link is produced by the fake GitHub client until you connect a GitHub App.

`SANDBOX_BACKEND=local uv run python -m patchpilot.cli local-task --yes` runs the same task in the terminal. It prints `scripted fixture, not an eval`.

Dev sign-in returns 404 when `ENVIRONMENT=production`.

## Postgres and Docker

```bash
cp .env.example .env
docker compose up -d
uv sync --group dev
uv run alembic -c apps/api/alembic.ini upgrade head
uv run uvicorn patchpilot.api.main:app --app-dir apps/api/src --reload
```

`GET /health` returns `{"status":"ok","database":"ok"}` when Postgres is reachable. Leave `SANDBOX_BACKEND=docker` and build the sandbox image with `docker build -t patchpilot-sandbox:base sandbox`.

## Checks

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
cd apps/web && npm run lint && npx tsc --noEmit
```

## Evals

Thirty tasks live in three sample repositories. A task is solved only when its hidden test passes and the repository smoke tests still pass. Tune on the 18 dev tasks. Report on the 12 held-out tasks.

```bash
uv run python -m evals.run --split heldout
```

Without `LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`, and `EVAL_CALL_LIMIT`, the report status is **not run**. No resolve rate is filled in.

| Split | Tasks | Status | Resolve rate |
| --- | --- | --- | --- |
| held-out, baseline C | 12 | not run | not run |

## 60-second walkthrough

1. Sign in on `/repos` and seed the local task.
2. Start the issue.
3. On `/runs/[id]`, read the diff, the before/after test lines, and the gate.
4. Approve. The page shows the pull request link.
5. `/demo` replays a recorded run and does not call a model.
6. `/evals` shows **not run** until a report file exists.

## Deploy

Account setup is in `TODO_FOR_ME.md`.

- Web: Vercel, root `apps/web`. Set `NEXT_PUBLIC_API_URL` and `NEXT_PUBLIC_ENVIRONMENT=production`.
- API: a VM with Docker and `deploy/patchpilot-api.service`.
- Database: Supabase or the Compose Postgres, then `uv run alembic -c apps/api/alembic.ini upgrade head`.

## Limitations

Python and pytest only. No auto-merge and no arbitrary public repositories. The GitHub token never enters the sandbox. Official eval numbers stay **not run** until a real model run is recorded. Baseline B skips the regression test, so the gate blocks its pull request even when the hidden test would pass.
