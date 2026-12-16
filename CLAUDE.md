# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Read [AGENTS.md](AGENTS.md) for repository conventions and module boundaries. This file covers commands and the cross-module architecture. Before any visual work on a public surface (site, receipt, Hugging Face Space, sharing images, new pages), read [DESIGN.md](DESIGN.md).

## Commands

Python 3.12+ and `uv` are required. Run everything from the repository root; `--locked` keeps `uv.lock` authoritative.

```sh
uv sync --locked --extra dev --extra mcp            # install (add --extra timestral only for the optional model)
uv run --locked --extra dev --extra mcp pytest -q   # full Python suite
uv run --locked --extra dev --extra mcp pytest -q tests/unit/test_graph.py                  # one file
uv run --locked --extra dev --extra mcp pytest -q tests/unit/test_graph.py -k "name_fragment" # one test
uv run --locked --extra dev --extra mcp ruff check src tests
uv run --locked --extra dev --extra mcp ruff format --check src tests
uv run --locked --extra dev --extra mcp lint-imports --no-logo   # module boundaries
uv run --locked --extra dev --extra mcp python scripts/export_contracts.py contracts/v1 --check
uv run --locked --extra dev --extra mcp python scripts/export_contracts.py apps/console/src/api --check
uv build
```

CI runs the same lint, format, contract-drift, and test steps on Python 3.12 and 3.14, then smoke-tests the built wheel outside the checkout with `scripts/check_release.py`.

Console (`apps/console`, Node 24.5+): `npm ci`, then `npm test -- --run [path]`, `npm run lint`, `npm run typecheck`, `npm run check:types`, `npm run build`. Browser E2E is `npm run test:e2e`; it starts a real Python API, a second API and the built console on free loopback ports (18000, 18001, 14173; set FA_E2E_API_PORT, FA_E2E_USABILITY_PORT and FA_E2E_CONSOLE_PORT to change them). It never reuses a server already running on a port, so a busy port stops the run.

Agent (`apps/agent`, Node 24.5+): `npm ci --ignore-scripts`, then `npm run typecheck`, `npm test -- --run [path]`, `npm run build`, `npm run contracts:check`. The two `scripts/check-*.sh` checks need a running Docker daemon.

Local runtime: `forecast-anything run|show|serve|worker|up|status|mcp` (see `src/forecast_anything/cli.py`). The API and worker must point at the same SQLite file via `--db .local/...`, and use one worker per workspace.

## Gated tests and benchmarks

- Timestral real-model tests (`tests/model/`) are skipped unless `FORECAST_ANYTHING_TIMESTRAL_WEIGHTS_APPROVED=1`. A skipped run is not provider evidence. The 123M benchmark also needs `FORECAST_ANYTHING_TIMESTRAL_123M_WEIGHTS_APPROVED=1`.
- Routine tests need no weights, network model calls, or private data. Keep them that way.
- `benchmarks/` uses a frozen split. The runner refuses to score the `final` holdout, and its origins stay reserved. Do not tune against or score the holdout in routine work. Datasets and weights stay under ignored `.local/`.

## Architecture

**The numerical core is deterministic and independent of the optional apps.** Everything under `src/forecast_anything/` runs without the agent, console, or any model weights.

**Forecast pipeline.** A request becomes an immutable run in four steps:

1. `graph.py` (`compile_graph`) validates a `GraphSpec` structurally and by type. It executes nothing. Declared calendar and representation compatibility is checked here.
2. Source data enters as `Snapshot`s. `connectors/` (CSV, bounded HTTP JSON) and `sources/` (catalog, profiling, revisions) freeze inputs at an `as_of` instant. Every observation carries both `event_time` (what it describes) and `available_at` (when it became usable). Anything not available by `as_of` is rejected.
3. `runtime.py` (`Runtime.run`) drives execution. Base nodes call a `ForecastProvider` (`providers/`). Composition nodes call an `Operator` (`operators/`: aligned sums, cumulative balances, empirical window events). Results are revalidated against the Pydantic contracts in `contracts.py` and digested.
4. `store.py` (`Ledger`, SQLite) writes the run atomically. Schema comes from the explicitly ordered list of `migrations/*.sql` files in `store.py`. Add new migrations to that list. Issued runs are never rewritten. Corrections create new records.

Representations are explicit. A result may carry `point`, `marginal_quantiles`, or `joint_paths`, and an operator must not perform arithmetic on a representation it does not truly support. This is why marginal quantiles cannot be combined into joint paths.

**Durable work queue.** `jobs.py` (`JobQueue`) holds leases with renewal. `worker.py` (`Worker._execute`) dispatches on the payload `kind`: `run`/`configured_run`, `evaluation`, `backtest`, `source_refresh`, `discovery`, `discover_refresh`, `discovery_templates`, and `watch_resume`. Expired leases are reclaimed as new attempts. Watches (`watches.py`) are recurring questions that enqueue these jobs.

**Interfaces all go through the same core.**
- `cli.py` is the argparse entry point.
- `api/` is a FastAPI app with routes under `/v1`. It requires a bearer workspace token, except `/health`. `service.py` holds the logic shared with the console.
- `mcp_adapter/` is a stdio MCP server. It computes nothing itself. Each tool calls the loopback API, so state and validation stay in one place.

**Evidence and qualification.** `evaluation/` scores stored runs against later observations. `backtesting/` runs frozen multi-origin backtests. A backtest qualifies a watch's candidate only when it is explicitly bound to that candidate and has at least 30 non-overlapping evaluated final origins. Generic backtest reports stay descriptive.

**Discovery and the optional agent.** `discovery/` produces candidate proposals from fixed templates and from an agent. The agent is a separate Node service in `apps/agent/` (Eve, Postgres-backed). It talks to the Python worker over a bridge and calls the core only through `/v1/agent/operations`, using a separate agent token. Model prose is ignored. Only tool results that the core validated become candidates. Source credentials and the workspace token must never reach the agent.

**Frontends.** `apps/console/` is a React/Vite app that uses the same authenticated API. `src/api/` holds generated types, which are checked for drift against the Python contracts. The workspace token stays in browser memory. `site/` is the static public site.

## Constraints that affect edits

- AGENTS.md sets a 450-line maximum for Python files under `src/`, `tests/`, and `scripts/`. `scripts/check_python_file_lengths.py` enforces it and `scripts/check.sh` runs it. Split files by responsibility rather than growing one past the limit.
- Do not hand-edit `contracts/v1/*` or `apps/console/src/api/*`. Regenerate them with `scripts/export_contracts.py` after changing the source contracts.
- `uv.lock` and `apps/*/package-lock.json` must stay in sync with dependency changes.
- Tool counts come from `src/forecast_anything/mcp_adapter/catalog.py` (the essential profile and the full profile); `docs/reference.md` is generated from it. App-only tools such as `save_receipt_image` are not counted. Check the catalog before quoting a number.
