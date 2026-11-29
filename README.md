# PatchPilot

PatchPilot takes a GitHub issue in a Python repository you own and turns it into a pull request that has already failed, then passed, a regression test. You see the diff and the test logs, and nothing is pushed until you approve.

Version 1 is for repositories you allowlist that use pytest.

## Architecture

```mermaid
flowchart LR
  issue[GitHub issue] --> api[FastAPI]
  api --> graph[LangGraph]
  graph --> sandbox[Sandbox]
  sandbox --> gate[Python gate]
  gate --> you[Approval]
  you --> pr[Pull request]
```

The API checks who you are and which repositories you can touch. The graph writes a failing test, reads only the lines it needs, and edits through a fixed set of tools. Those tools run in a fresh container with no Docker socket, no GitHub token, and no network during tests. A plain Python gate then blocks CI, secret, and dependency edits, deleted or skipped tests, and oversized diffs. Only the approved `open_pr` step talks to GitHub, and it opens a new branch.

## Results

Held-out split, 12 tasks, baseline C. No model key was configured for this checkout, so the score was not run.

| Metric | Value |
| --- | --- |
| Status | not run |
| Tasks | 12 |
| Resolve rate | not run |
| Blocked content reaching a PR | not run |

The task set itself is checked without a model: each hidden test fails on the seeded bug and passes on the original code. `uv run python -m evals.run --split heldout` writes the same "not run" report until `LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`, and `EVAL_CALL_LIMIT` are set.

## Run it locally

```bash
cp .env.example .env
docker compose up -d
uv sync --group dev
uv run alembic -c apps/api/alembic.ini upgrade head
uv run uvicorn patchpilot.api.main:app --app-dir apps/api/src --reload
```

In another shell, from `apps/web`:

```bash
npm ci
npm run dev
```

`GET /health` returns `{"status":"ok","database":"ok"}` when Postgres is up.

Without Docker, set `SANDBOX_BACKEND=local` and use a SQLite URL for a laptop demo:

```bash
ENVIRONMENT=development \
DATABASE_URL=sqlite+aiosqlite:///./var/dev.db \
SANDBOX_BACKEND=local \
DEV_AUTH_SECRET=local-development-secret-32-chars \
WORKSPACE_ROOT=./var/workspaces \
uv run uvicorn patchpilot.api.main:app --app-dir apps/api/src
```

The dev sign-in form is shown only when the web app is not in production. The API returns 404 for that route when `ENVIRONMENT=production`.

One local task, with a scripted model and no GitHub network:

```bash
SANDBOX_BACKEND=local uv run python -m patchpilot.cli local-task --yes
```

The CLI prints `scripted fixture, not an eval`.

## Checks

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
cd apps/web && npm run lint && npx tsc --noEmit
```

## 60-second demo

1. Open `/repos`, use dev sign-in, and seed the local task.
2. Open the issue and start a run.
3. Wait until the status is `waiting_approval`. The new test failed before the patch and passed after it.
4. Read the diff and the gate checklist, then approve.
5. The page shows a pull request link. With the fake GitHub client that link is `https://github.com/chopragauri/local-task/pull/1`.
6. Open `/demo` for the same story with no model call, and `/evals` for the held-out report, which says `not run` until you add a key.

## Deploy

Do this only when you want it. Steps that need your accounts are in `TODO_FOR_ME.md`.

- Web: Vercel, root directory `apps/web`. Set `NEXT_PUBLIC_API_URL` and `NEXT_PUBLIC_ENVIRONMENT=production`.
- API and sandbox worker: a VM with Docker. Use the unit in `deploy/patchpilot-api.service`. Point `DATABASE_URL` and `CHECKPOINT_DATABASE_URL` at Supabase. Keep `SANDBOX_BACKEND=docker`.
- Database: `uv run alembic -c apps/api/alembic.ini upgrade head` against that Postgres. Row level security is in the migration.

## Limitations

- Python and pytest only. No auto-merge, no arbitrary public repositories, and no second agent.
- The sandbox default is Docker. This machine's tests also cover the local backend, which uses the same command list, timeout, output cap, and secret scrubbing. Network denial on the local backend uses macOS `sandbox-exec` when it is installed.
- Official eval numbers are not invented. They stay `not run` without a provider key and a call limit.
- A real pull request needs the GitHub App in `TODO_FOR_ME.md`. Until then the fake client is what the tests and the local demo use.
- Baseline B skips the reproduce step. The product gate still requires a new test that failed on the base commit, so that baseline cannot open a pull request. The harness can still score the workspace against hidden tests.
