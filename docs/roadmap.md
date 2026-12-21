# Roadmap

Forecast anything, and check it later. Forecast Anything makes Timestral usable from any assistant over MCP: name a public series or connect a CSV, ask for a forecast, and check later whether it was right. The primary interface is MCP; the optional console shows forecasts, inputs and evidence in detail.

This page lists what has shipped, what comes next, and the limits you should know today. Release numbers refer to the [changelog](../CHANGELOG.md).

## Shipped

- **Assistant setup.** `setup` registers the server with Claude Desktop, Claude Code or Codex, and runs the workspace as a login service on macOS and Linux.
- **Claude Desktop extension and Claude Code plugin.** A `.mcpb` extension for macOS (0.3.4), and a Claude Code plugin that installs the server and a skill (0.3.5).
- **Public series by name.** Forecasts and backtests for npm downloads, PyPI downloads and Wikipedia pageviews, with no file to prepare (0.3.0). See [adding a public source](adding-a-public-source.md) to add a provider.
- **More file formats and Google Sheets.** Excel files (0.6.0), Parquet files and CSV files separated by semicolons or tabs (1.0.0), and public Google Sheets tabs (1.1.0). See the [connector guide](connectors.md).
- **Backtests with coverage.** Backtests over frozen past cutoffs report error relative to a seasonal baseline and the share of outcomes inside the 80% interval (0.3.2).
- **Receipts.** The MCP view shows a forecast or backtest as a receipt, which can be saved as a PNG (0.3.5, 0.3.6).
- **A guided first forecast.** CSV preview and confirmation with explicit availability time, unit, cadence and timezone. Calendar-day handling across daylight-saving changes, and availability delays such as "known at 20:00".
- **Evidence.** Immutable records, backtests that respect publication delays, later scoring against observed values, and errors that name what failed and how to fix it.
- **One measured claim.** A [pre-registered, single-use holdout](../benchmarks/v1-holdout-results.md) on four public domains.
- **Published on PyPI.** Install with `uv tool install --python 3.12 "forecast-anything[mcp]"`.
- **For contributors.** A generated reference, a short contributing guide, a single check script and scoped good first issues.

## Next

1. **Estimates for questions with no dataset.** Answer a question such as a yearly total without a file, with an estimate that states every assumption it relies on, instead of inventing a series.
2. **Recorded assumptions with ranges, checked later.** Record each assumption and its range when a forecast is issued, and check afterwards whether the outcome fell inside the range.
3. **Pluggable models.** Let a new forecasting model be added through a documented interface and compared on the same evidence, not only Timestral 28M and 123M and the seasonal comparators. A new model needs documented input requirements and comparable evaluation evidence.
4. **More sources.** Bounded HTTP pagination and more public series by name, such as crates.io and CRAN downloads. Each is an open [connector issue](https://github.com/francescogabrieli/forecast_anything/labels/area%3A%20connector).
5. **More assistants.** Registration for Cursor and VS Code.
6. **Publication lags of a whole period or more.** Backtests forecast from the last available value over a longer horizon, and score only the target cells.
7. **Uncertainty you can rely on.** Calibrate joint sample paths before making probability claims. Joint paths are experimental until then.
8. **Windows support.** Process supervision that does not depend on POSIX. The [open issue](https://github.com/francescogabrieli/forecast_anything/issues/141) splits it into three steps.

The optional console and scenarios are maintained, but they are not the focus. Autonomous discovery is deferred.

## Known limits

- **A missing day excludes later backtest origins.** A backtest origin whose history contains a missing value is excluded with `missing_history`. One missing day, such as a public counter outage, therefore removes the later origins whose history includes it.
- **Public series assume a two-day publication delay.** Each public daily value is treated as usable two days after its date. The providers' real publication times are not measured, and one delay applies to every public provider.
- **The Claude Desktop extension (`.mcpb`) is macOS only.**
- **ChatGPT needs a remote MCP server.** The ChatGPT app connects to remote MCP servers. Forecast Anything runs as a local stdio server, so it cannot be added to ChatGPT yet.
- **Windows is not supported.** Process supervision is POSIX only.
- **Joint sample paths are experimental.** They are not calibrated, so they make no probability claim.
- **Timestral's weights have their own license.** Mistral's modified MIT license applies to the weights, not to this project's Apache-2.0 code. See [NOTICE](../NOTICE).

## Documentation

- [Quickstart](quickstart.md) and [installation](installation.md)
- [MCP tools and workflows](implementation/mcp.md) and the [generated reference](reference.md)
- [Connectors](connectors.md), and [adding a public source](adding-a-public-source.md)
- [Capabilities and tested environments](capabilities.md)
- [Quality roadmap](quality-roadmap.md)
- [Assistant interface decision](decisions/assistant-interface.md) and [discovery runtime decision](decisions/agent-runtime.md)
- [Benchmarks](../benchmarks/README.md) and the [V1 holdout protocol](../benchmarks/v1-holdout-protocol.md)
