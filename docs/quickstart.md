# Quickstart

The first-result path is **assistant → local MCP stdio adapter → workspace API and worker → pinned local model** (Chronos-3 Small for a new workspace). Results and evidence stay in the workspace; the website explains setup and the optional console is for deeper visual inspection. For Codex on macOS, start with the [guided installation](installation.md). For another MCP client, use the [connection and first-result guide](implementation/mcp.md). The [reproducible demo](release-demo.md) walks the same source-to-question-to-worker path with a checked-in synthetic CSV.

Forecast Anything runs pinned local models. A new workspace defaults to Chronos-3 Small (Amazon, Apache-2.0); `forecast-anything model list` shows every model and whether it is ready. Install the dependencies and prepare the chosen model before submitting forecasts. See [models](models.md). No Mistral API key or hosted inference account is needed; seasonal-naive is only the comparison baseline.

Install from source with `uv sync --locked --extra dev --extra mcp`, or use the local wheel and locked requirements file described in [installation](installation.md). The adapter's tested reference client is the official `mcp==2.3.0` Python SDK. Recorded SDK, browser, MCP Apps reference-host and Codex Desktop evidence has separate rows in the [compatibility matrix](capabilities.md); one host's result does not imply another host's rendering. The CLI and optional console paths below remain available for local inspection and development.

With a workspace config, grant access to existing sources using `forecast-anything permissions grant SOURCE_ID --config .local/mcp/config.json` and restart MCP. For environment-based setup, configure `FORECAST_ANYTHING_MCP_SOURCE_IDS` before starting MCP. These grants are required for profiling, refresh, backtests and watch creation. Preserve the original forecast body/key after an ambiguous response; the independent worker can finish while the assistant is disconnected. MCP output is bounded at 64 KiB and upstream requests/responses at 1 MiB; listing pagination cannot bypass those bounds. New MCP registration accepts local CSV under configured roots, with no secret reference; HTTP registration remains pending. Configured forecasts, frozen CSV backtests and recurring-question watches are available through the tools below.

## Try it in one command

To see a real result without an assistant, install the tool, prepare the pinned model once, then run the demo:

```sh
uv tool install --python 3.12 "forecast-anything[mcp]"
forecast-anything model prepare chronos_3_small   # once; `forecast-anything model status` shows whether it is ready
forecast-anything demo            # npm downloads of vite
```

`model prepare chronos_3_small` works without a workspace: it installs the pinned model code and downloads the Chronos-3 Small weights from Hugging Face (Apache-2.0). Other models have their own licences; `forecast-anything model list` shows each one, and `model status` shows the link. Timestral's weights need a separate licence above USD 20 million in global monthly revenue.

The demo fetches one public daily series, runs the same backtest the product runs for a public series, and prints a short receipt. The model is the pinned default (Chronos-3 Small when ready, otherwise Timestral 28M; `demo --model` chooses another ready model), compared with a weekly seasonal baseline, with a 7-day horizon and up to 50 origins per partition. It runs in a throwaway ledger, so it creates no workspace and reads no credentials. The series comes from the npm registry, pypistats.org or Wikimedia, so the demo needs network access for that fetch only.

After the backtest, the demo issues one forecast from the latest published day with the same model, horizon and baseline. It forecasts as far ahead as the backtest scored, and lists the days that had not started at issue with their median and 10–90% band. The receipt opens with those days, then shows the verdict against the baseline on the final partition, relative MAE and 10–90% band coverage per partition and overall (nominal 80%). It also says that the scores describe only the recorded cells of this backtest. If the forecast cannot be issued, the receipt says so and keeps the backtest. The same receipt is written to your Downloads folder as one self-contained HTML file, for example `forecast-anything-demo-npm-vite.html`. A second run writes `-2`, `-3` and so on; no file is overwritten. Pass `--open` to open the file in your default browser; by default it does not open.

Other targets:

```sh
forecast-anything demo npm react
forecast-anything demo pypi requests
forecast-anything demo wikipedia en:Christmas
```

If the model is not prepared, the demo prints the prepare command and the weights license line, then exits with a non-zero status without downloading anything.

## Configure a forecast or replay historical evidence through MCP

First register/map a CSV and wait for its discovery job using the [MCP guide](implementation/mcp.md). Keep its `source_id` and stored `snapshot_id`. In the same connected SDK client, submit a configured forecast with explicit model options, horizon and independent comparator period:

```python
result = await client.call_tool(
    "submit_configured_forecast",
    {
        "key": "sales-configured-v1",
        "source_id": "sales",
        "snapshot_id": snapshot_id,
        "selection": {
            "provider": "chronos_3_small",
            "options": {},
            "horizon": 3,
            "baseline_period": 1,
        },
    },
)
```

Check `result.is_error` and the `structured_content` success envelope. Poll `get_job(job_id=...)` until completed or failed, then read `get_run(run_id=...)` from the completed job result. This uses the stored snapshot vintage without source I/O. The graph records separate `model` and `baseline` results; the console prefers `forecast` for legacy runs, then `model`.

To compare historical origins, grant access to `sales` in the workspace config and restart MCP. If using the environment-based setup, grant it via `FORECAST_ANYTHING_MCP_SOURCE_IDS`. Then submit:

```python
result = await client.call_tool(
    "submit_backtest",
    {
        "key": "sales-backtest-v1",
        "source_id": "sales",
        "selection": {
            "provider": "chronos_3_small",
            "options": {},
            "horizon": 2,
            "baseline_period": 1,
        },
        "settings": {"max_origins_per_partition": 2, "origin_offset_seconds": 0},
    },
)
```

Poll `get_job` first. On completion, use its `backtest_id` with `summarize_backtest` for the three partition scores, final-origin MAE points and assumptions. For a watch-bound backtest, pass the returned `watch_id` to include current state and whether its decision names this report. `relative_mae` is model MAE divided by baseline MAE; below 1 means lower error on these matched cells only. It does not establish future accuracy. `partition_interval_coverage` reports how often the actual fell inside the model's nominal 80% band, per partition, and is null with a reason when the model gave no 0.1 and 0.9 quantiles. Use `get_backtest_forecasts` for the forecasts each origin issued beside the actual values. Use `get_backtest` for the immutable full report, `list_backtest_origins` for paged origin records, `get_run` for issued point forecasts and `list_run_evaluations` for recorded accuracy metrics. Pending reports/pages return `not_found`; failed jobs do not become empty successful reports. Retry an ambiguous submission with its original body and key. Accepted work can finish without a connected assistant while the worker is running.

Assuming `completed_job` is the `data` member returned by a completed `get_job` call:

```python
summary = await client.call_tool(
    "summarize_backtest",
    {
        "backtest_id": completed_job["result"]["backtest_id"],
        "watch_id": completed_job["result"].get("watch_id"),
    },
)
```

Backtests capture one registered CSV series/unit on a regular UTC hourly/daily grid. They freeze supplied revisions, source vintage, provider contracts, calendar and earliest bounded origins in 50/25/25 partitions before inference. History requires both occurred events and revisions available by issuance; missing cells remain missing. A later edit to the CSV cannot change an already captured report. Upstream-discarded revisions cannot be reconstructed. Horizon is 1–366, comparator period 1–10000, and origins per partition 1–50 (default 10); raw capture and complete calendar are bounded at 100000 rows/instants. Configured forecasts can also reuse supported stored HTTP snapshots; raw HTTP backtesting, scenarios and multi-history scoring are unsupported.

Generic backtests do not attach discovery attestations or activate watches.

## Run a forecast from the checkout

Install Python 3.12+ and [uv](https://docs.astral.sh/uv/), then run the included minimal example:

```sh
uv sync --locked --extra mcp
uv run --locked --extra mcp forecast-anything model prepare timestral
mkdir -p .local
uv run --locked --extra mcp forecast-anything run \
  examples/minimal/graph.json \
  --data examples/minimal/observations.csv \
  --as-of 2026-10-24T00:00:00Z \
  --db .local/example.db
```

The CLI returns an immutable run record using pinned `timestral` (the example graph names Timestral), with point forecasts and marginal quantiles. The input is synthetic; it does not establish calibrated joint-event probabilities or general predictive accuracy. Repeat the command to retrieve the same run ID. Use `forecast-anything show RUN_ID --db .local/example.db` to read it again.

Three additional synthetic domain examples use the same core and declare their assumptions in their output:

```sh
uv run --locked --extra mcp python scripts/run_example.py retail --db .local/retail.db
uv run --locked --extra mcp python scripts/run_example.py energy --db .local/energy.db
uv run --locked --extra mcp python scripts/run_example.py activity --db .local/activity.db
```

These examples do not claim to model real retail seasonality, energy operations or Wikimedia activity. Their calendars and repetition periods are illustrative.

## Start the local console

Create a private local workspace file, then start the API, its single worker and the console:

```sh
uv run --locked python scripts/bootstrap_demo.py .local/demo
docker compose --env-file .local/demo/demo.env build core worker
docker compose --env-file .local/demo/demo.env run --rm core model prepare
docker compose --env-file .local/demo/demo.env --profile demo up --build
```

Open [http://localhost:5173](http://localhost:5173). Copy `FORECAST_ANYTHING_WORKSPACE_TOKEN` from `.local/demo/demo.env` into the workspace form. The token stays in browser memory. The API listens only on local port 8000, and browser access is limited to the configured console origins.

Open **Workspace** to enter the API address and token, then **Sources** to connect or review a source. **Home** lists recent forecasts and lets you prepare a new forecast from a registered source. **Observatory** opens recorded results, their Future Graph, evaluations, watches and scenarios.

To connect a CSV, place it in the workspace directory printed by the bootstrap command and enter its container path as `/data/your-file.csv`. Use the guided column/constant fields to identify observation time, value, availability time, revision, series, unit, frequency, timezone, calendar and missing-value markers. Availability must be declared explicitly, even when it uses the observation-time column. Review the proposed profile and resolve every required field before activating the source. **Mappatura avanzata** retains JSON configuration for extensions; browser file upload is deferred behind the primary assistant/MCP journey.

The first source mapping leaves frequency and timezone blank so the profile cannot treat `1d` or `UTC` as facts about your data. Choose the actual cadence and the IANA timezone used by timestamps without an offset; the profile reports candidate columns for review but does not select them for you. Local times that are ambiguous or do not exist because of daylight-saving changes are rejected. On a daily grid, a date without a time of day (`2026-03-29`) is a calendar day: it is stored at 00:00 UTC of that same date, so days stay 24 hours apart across daylight-saving changes, and the snapshot records this assumption. The timezone applies to values that carry a time of day. When a value only becomes known after its time, map `available_at` as `{"column": "date", "delay": "20h"}` (delays in whole hours `h` or days `d`): a daily total known when the shop closes at 20:00 is then unavailable to any forecast or backtest origin before 20:00 of that day. A backtest issues each forecast as soon as its origin's value is published. For CSV sources, a delay of a whole period or more (`"1d"` on daily data) still lets forecasts work, but a backtest cannot issue a forecast before the next period starts, so it excludes every origin with `history_published_after_target_start`. Mapping `available_at` to the event column instead declares that each value was known at the start of its period.

To allow the assistant to read a registered source after the MCP server restarts, manage its persistent grant from the workspace config:

```sh
forecast-anything permissions list --config .local/demo/config.json
forecast-anything permissions grant sales --config .local/demo/config.json
forecast-anything permissions revoke sales --config .local/demo/config.json
```

Grant only source IDs you trust. A grant for an HTTP JSON source permits the local worker to fetch its registered URL during refresh or watch updates. Restart the assistant's MCP server after granting or revoking; the source catalog itself remains available in the workspace.

Once discovery has prepared a compatible single-series source, **Calculate the first forecast** (shown as *Calcola la prima previsione*) submits its existing one-step candidate to the worker. The issued value, unit and UTC target appear in the console with a link to its recorded run. This initial result is provisional and not yet evaluated. **Refresh data** (shown as *Aggiorna dati*) rereads the registered source into a new snapshot. A target that is no longer in the future according to the snapshot and device clock is not offered as a new forecast; update the data and check the device clock if necessary.

The console shows recorded discoveries, their current quality, event history, graph dependencies and run evidence when available. Forecast charts use only the history source resolved through the recorded graph and snapshot binding; unavailable or ambiguous history stays unavailable. Recorded evaluation metrics are displayed as issued; the multi-origin backtesting workflow remains a core/product milestone, prioritized for access through tools before browser controls. Its deterministic E2E flow runs the production frontend against two local fixtures, mutes a watch, resumes an interrupted event stream from the durable history, navigates the graph by keyboard and compares an assumed scenario with a worker-produced run. It is a functional test fixture, not a forecast-quality benchmark.

Stop the stack with `Ctrl+C`. The workspace database and generated token remain under `.local/demo`; removing that directory deletes the local demo state.

## Optional integrations

- Every model has separately pinned code and weight revisions; see [models](models.md). Real CPU fp32 checks passed for the pinned providers. Each model's weights have their own licence, and each downstream user must assess whether its terms apply to their use. Weights are not included in this repository. The demo uses the workspace default. Run `model prepare` explicitly before forecasting. Timestral's provider notes are in [implementation/timestral.md](implementation/timestral.md).

## Verify changes

From the repository root:

```sh
uv run --locked --extra dev --extra mcp ruff check src tests
uv run --locked --extra dev --extra mcp ruff format --check src tests
uv run --locked --extra dev --extra mcp pytest -q
npm --prefix apps/console test -- --run
npm --prefix apps/console run typecheck
npm --prefix apps/console run build
```

For the deterministic browser test, install Chromium once with `npx --prefix apps/console playwright install chromium`, then run `npm --prefix apps/console run test:e2e`. It starts a local API and worker using fixed synthetic input and a fixed test-only token.

See the [compatibility matrix](capabilities.md) for tested Desktop workflows and limits.

## Required-model readiness and migration

Run `forecast-anything model status` to inspect dependency/provenance and local cache state without importing Torch or downloading weights. `cached` means artifacts exist; only `model prepare` or actual inference verifies loading in that process. Run `forecast-anything model prepare` explicitly to prepare the pinned CPU model. API/worker liveness does not establish model readiness; `get_capabilities` separately reports the required provider and inspected model status.

Raw graph submissions need a catalog model as the primary provider; `seasonal_naive` is only a comparator. For configured forecasts, use [backtest evidence](implementation/mcp.md#choose-a-provider-using-backtest-evidence) to choose the primary provider. Legacy baseline reports remain readable. Legacy recurring watches pause with `migration_reason=required_provider_migration`; refresh/re-profile the source and create a new watch for the workspace model with fresh qualification evidence. Do not rewrite old graphs or reuse qualified final windows. Restart the API, worker and assistant's MCP server after upgrading so all processes load the new contracts.
