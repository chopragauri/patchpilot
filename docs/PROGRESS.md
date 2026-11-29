# Progress

## Done

- Phase 1: schema, health check, CI, Compose.
- Phase 2: sandbox command allowlist, resource limits, and Docker argument builder.
- Phase 3: MCP tools, LangGraph run, gate, and a scripted local task that really runs pytest.

## Next

- Eval tasks, the harness, and baseline A.

## Blockers

- GitHub CLI is logged in as chopragauri, but the keyring token is invalid, so the remote was not created. No push was attempted.
- Docker is not installed on this machine. The container sandbox will be implemented and checked by its command line; limit tests run through the local backend until Docker is available.
