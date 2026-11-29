# Progress

## Done

- Phase 1: schema, health check, CI, Compose.
- Phase 2: sandbox command allowlist, resource limits, and Docker argument builder.
- Phase 3: MCP tools, LangGraph run, gate, and a scripted local task that really runs pytest.
- Phase 4: 30 hidden-test tasks and baseline A. Official scores stay "not run" without a model key.
- Phase 5: persisted runs, SSE resume, approval, worker lease, and checkpointer restart.
- Phase 6: GitHub App client, webhook checks, and the review UI.
- Phase 7: recorded demo, deploy notes, and the README. Official evals remain "not run".

## Next

- Nothing blocking in the repo. Real GitHub and a hosted deploy are in TODO_FOR_ME.md.
- Local sandbox calls reuse one process. The run page stops polling after a terminal status.

## Blockers

- GitHub CLI token for chopragauri is invalid, so the remote was not created and nothing was pushed.
- Docker is not installed here. Container limits are checked from the `docker run` arguments. The local backend ran the sandbox tests.

## Blockers

- GitHub CLI is logged in as chopragauri, but the keyring token is invalid, so the remote was not created. No push was attempted.
- Docker is not installed on this machine. The container sandbox will be implemented and checked by its command line; limit tests run through the local backend until Docker is available.
