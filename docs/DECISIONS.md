# Decisions

## One uv project at the repository root

The API, eval CLI, and tests share one lockfile. Hatch maps `apps/api/src/patchpilot` to the import `patchpilot`, and `evals` stays a top-level module so `uv run python -m evals.run` matches the requested command. A second Python project would drift dependency versions between the agent and the harness.

## Postgres for the product, SQLite only for the health check

Docker Compose runs Postgres 16, and Alembic is the schema source of truth. The health test uses SQLite because it only executes `SELECT 1`. Row level security is tested against Postgres, because SQLite cannot express those policies.

## API role bypasses RLS; a restricted role cannot

Supabase exposes tables to `authenticated`. The migration creates `patchpilot_authenticated`, enables RLS, and grants that role select policies tied to `patchpilot.github_user_id`. The API connects as the table owner and still checks repository access in Python. Forcing RLS onto the owner would make the service connection depend on a session variable that a bug could forget to set.

## `langchain[mcp]` is pinned at 1.5.2

`langchain.mcp` is beta. The lockfile and `pyproject.toml` both pin 1.5.2 so a later release cannot change `MCPAdapter` without an explicit upgrade. The import lives behind one wrapper module.

## Checkpointer connections disable prepared statements

`AsyncPostgresSaver.from_conn_string` hardcodes `prepare_threshold=0`, which still prepares statements. Supavisor in transaction mode rejects those. The app builds its own psycopg pool with `prepare_threshold=None`, `autocommit=True`, and `row_factory=dict_row`, which is the setting the checkpointer README requires for poolers.

## Dev sign-in cannot run in production

A local HS256 token exists only so the UI can be exercised before Supabase is configured. The route that mints it returns 404 when `ENVIRONMENT=production`, and the verifier rejects an issuer of `patchpilot-dev` in production. A test covers both.

## Official eval numbers require a real model

The harness writes `"status": "not run"` when `LLM_API_KEY` or `LLM_PROVIDER` is empty. Scripted model responses are fixtures for the pipeline tests. They are not written into the eval report as resolve rates.

## Web lint follows the current Next.js template

`create-next-app@16.4.6` installs ESLint 9 with `eslint-config-next`. npm warns that ESLint 9 is unsupported upstream. The Next config imports `eslint/config`, which is the ESLint 9 flat-config API, so jumping to ESLint 10 would fight the framework template. The web job stays on the template's ESLint until Next publishes a config for the next major.

## The gate reads the proposed diff and the diff git would ship

A model can propose a CI or secret edit that `apply_patch` refuses to write. Judging only the applied diff would then let that run reach approval. The gate checks both texts. A hard block never reaches `open_pr`.

## The local task is a script, not a score

CI has no model key. `python -m patchpilot.cli local-task` replays a fixed structured script, then runs the real sandbox and the real gate. The CLI prints `scripted fixture, not an eval`. Official metrics stay `not run` until `LLM_API_KEY` is set.

## MCP stays behind one module

`MCPAdapter` is imported only in `patchpilot.mcp_adapter`. It wraps an in-process FastMCP server whose tools are the sandbox commands. Nodes never receive a shell.

## Approval state lives in Postgres, and the lease is released while we wait

The graph is compiled against `AsyncPostgresSaver` on a pool with `prepare_threshold=None`. When the run pauses, the worker clears its lease. A restarted process can acquire that lease and resume the same thread. Two overlapping acquires cannot both win because the update locks the run row.

## Dev tokens are a separate issuer

They are HS256 tokens with `iss=patchpilot-dev`. Production rejects that issuer and does not mount a successful dev-login response: the mint route is 404. Tests use the test environment, which is not production.

## The review UI does not cache live runs

Next.js 16's starter turns on cache components. PatchPilot's run page changes while a person is reading the diff, so the app leaves that cache off. Otherwise an approval could still show the pre-approval screen.

## Baselines share one scoring function

A, B, and C all finish by running the hidden test and the repository smoke test. A hidden pass with no smoke failure is solved. Baseline B still cannot open a pull request, and the harness records that gate block separately from the hidden-test result.

## Baseline B does not get a free pass from the gate

Skipping the reproduce step means there is no new test that failed on the base commit. The gate still rejects that, so baseline B cannot open a pull request. The harness can score the edited workspace against hidden tests anyway, which keeps the comparison honest.

## One local sandbox process serves the whole run

Starting Python for every list, search, and read was most of the wait on a short task. The local backend now keeps one process open and sends it a command per line. Pytest still starts fresh, with the network profile and resource limits, because those limits should not stick to the next command.

## Repository pages are filtered before the limit

A page size of one used to load the first row and then drop it if it belonged to someone else, so your own repository could disappear. The query joins installations and keeps only your memberships before `limit` and `offset`.

## Docker is the sandbox, with an explicit local backend

Production uses one disposable container per run. Machines and CI jobs without a Docker daemon can set `SANDBOX_BACKEND=local`. That path uses the same command allowlist, output cap, timeout, disk cap, and secret scrubbing. It is not a silent fallback: the default remains `docker`.
