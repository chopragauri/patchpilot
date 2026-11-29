# PatchPilot plan

PatchPilot turns a GitHub issue in an allowlisted Python repository into a tested pull request. The agent writes a failing regression test, patches the code, runs pytest in a sandbox, and opens a pull request only after a person approves.

## Folder tree

```
apps/api/src/patchpilot/     FastAPI app, persistence, agent, GitHub client
apps/api/alembic/            Postgres migrations, including row level security
apps/web/                    Next.js review UI
sandbox/                     Container entrypoint, policy, Dockerfile
evals/                       Task catalog, harness, baselines, CLI
evals/fixtures/repos/        Three correct sample repositories
tests/                       pytest suite, fake LLM and fake GitHub
docs/                        Plan, decisions, progress
deploy/                      VM and Vercel notes
.github/workflows/ci.yml     Ruff, mypy, pytest, ESLint, tsc, Playwright
```

## Phases

1. Scaffold, Docker Compose, migrations, CI, health check.
2. Sandbox runner with limits and tests. No LLM yet.
3. MCP tools, agent graph, gate, CLI run on one local task.
4. Eval tasks and harness, with baseline A.
5. API persistence, SSE, approval, and resume.
6. GitHub App, web UI, and auth.
7. Remaining baselines, hardening, demo replay, deploy notes, README.

## Runtime shape

The API owns identity, leases, and the only GitHub writes. LangGraph checkpoints the run in Postgres so an approval survives a restart. Each run gets a fresh sandbox. The host, not the sandbox, reads the final diff and talks to GitHub. Official eval scores are recorded only when a real model key is configured.
