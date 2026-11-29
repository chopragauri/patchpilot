# Progress

## Done

- Phase 1: schema, health check, CI, Compose.
- Phase 2: sandbox command allowlist, resource limits, and Docker argument builder.

## Next

- MCP tools, the agent graph, the gate, and one local task.

## Blockers

- GitHub CLI is logged in as chopragauri, but the keyring token is invalid, so the remote was not created. No push was attempted.
- Docker is not installed on this machine. The container sandbox will be implemented and checked by its command line; limit tests run through the local backend until Docker is available.
