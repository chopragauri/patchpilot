# Setup that only you can do

No secrets belong in this file. Put values in `.env`, which is gitignored. Copy `.env.example` first.

## 1. GitHub remote

`gh` is configured for the `chopragauri` account, and the saved token was rejected. Run `gh auth login -h github.com`, create an empty private repository named `patchpilot` under that account, and add it as `origin`. Do not add the agent, Cursor, or any bot as a collaborator. I will not push until you ask.

## 2. GitHub App

Create a GitHub App owned by `chopragauri`.

- Permissions: Contents write, Pull requests write, Issues read, Metadata read. Nothing else.
- Subscribe to `installation` and `issues`.
- Webhook URL: `https://<your-api>/github/webhook`.
- Set `GITHUB_APP_ID`, `GITHUB_APP_PRIVATE_KEY` (PEM contents), and `GITHUB_WEBHOOK_SECRET`.
- Install the app only on repositories you own, then mark those rows allowlisted in the UI.

A real pull request can be opened only after this exists. Until then the fake GitHub client is what the tests and the local demo use.

## 3. Supabase

Create a Supabase project, enable GitHub auth, and set `SUPABASE_URL`. Point the project at the same Postgres if you want hosted data, or keep Docker Compose Postgres for local work. Apply `apps/api/alembic` with `uv run alembic -c apps/api/alembic.ini upgrade head`.

The dev token endpoint is only registered when `ENVIRONMENT=development`. Leave production on `ENVIRONMENT=production`.

## 4. Model provider

Set `LLM_PROVIDER`, `LLM_MODEL`, and `LLM_API_KEY`. Install the matching LangChain provider package if it is not already present, for example `uv add langchain-openai`. Set `EVAL_CALL_LIMIT` before `uv run python -m evals.run --split heldout`. With no key, the report stays `not run`.

Prices are `COST_PER_MILLION_INPUT_TOKENS` and `COST_PER_MILLION_OUTPUT_TOKENS`.

## 5. Docker

Install Docker and leave `SANDBOX_BACKEND=docker`. Build the image with `docker build -t patchpilot-sandbox:base sandbox`. Without Docker, local development can set `SANDBOX_BACKEND=local`.

## 6. Deploy later

Web: Vercel, root `apps/web`, `NEXT_PUBLIC_API_URL` pointing at the API. API and the sandbox worker: a VM with Docker, the Compose Postgres replaced by Supabase, and the systemd unit in `deploy/`. Do not deploy until you ask.
