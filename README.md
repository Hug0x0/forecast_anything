<p align="center">
  <img src="https://raw.githubusercontent.com/francescogabrieli/forecast_anything/main/src/forecast_anything/mcp_adapter/icon.png" width="112" height="112" alt="Forecast Anything logo: a black line of past values meets a red cutoff, and possible futures open after it.">
</p>

<h1 align="center">Forecast Anything</h1>

<!-- mcp-name: io.github.francescogabrieli/forecast-anything -->

<p align="center">
  <strong>Forecast anything, and check it later.</strong><br>
  Ask your assistant for a forecast, see how often the same model was right on past data, and score it when the real values arrive.
</p>

<p align="center">
  <a href="https://pypi.org/project/forecast-anything/"><img alt="PyPI version" src="https://img.shields.io/pypi/v/forecast-anything?style=flat-square&labelColor=151310&color=efe7d6&label=PyPI"></a>
  <a href="https://pypi.org/project/forecast-anything/"><img alt="Python 3.12 or later" src="https://img.shields.io/badge/Python-3.12%2B-efe7d6?style=flat-square&labelColor=151310&logo=python&logoColor=efe7d6"></a>
  <a href="https://github.com/francescogabrieli/forecast_anything/actions/workflows/ci.yml"><img alt="CI status" src="https://img.shields.io/github/actions/workflow/status/francescogabrieli/forecast_anything/ci.yml?branch=main&style=flat-square&labelColor=151310&label=CI"></a>
  <a href="https://github.com/francescogabrieli/forecast_anything/blob/main/LICENSE"><img alt="License: Apache 2.0" src="https://img.shields.io/badge/License-Apache%202.0-efe7d6?style=flat-square&labelColor=151310"></a>
  <a href="https://github.com/francescogabrieli/forecast_anything/blob/main/docs/installation.md#choose-your-assistant"><img alt="Works over MCP with Claude, Codex and other clients" src="https://img.shields.io/badge/MCP-Claude%20%7C%20Codex%20%7C%20any%20client-efe7d6?style=flat-square&labelColor=151310&logo=modelcontextprotocol&logoColor=efe7d6"></a>
  <a href="https://glama.ai/mcp/servers/francescogabrieli/forecast_anything"><img alt="Forecast Anything MCP server" src="https://glama.ai/mcp/servers/francescogabrieli/forecast_anything/badges/score.svg"></a>
</p>

<p align="center">
  <a href="https://forecast-anything.vercel.app">Website</a> ·
  <a href="https://github.com/francescogabrieli/forecast_anything/blob/main/docs/quickstart.md">Quickstart</a> ·
  <a href="https://huggingface.co/spaces/francescogab/forecast-anything">Real receipts</a> ·
  <a href="https://github.com/francescogabrieli/forecast_anything/blob/main/benchmarks/public-series-results.md">Measured results</a> ·
  <a href="https://github.com/francescogabrieli/forecast_anything/discussions">Discussions</a>
</p>

<p align="center">
  <img src="https://raw.githubusercontent.com/francescogabrieli/forecast_anything/main/docs/media/claude-desktop-receipt.gif" width="640" alt="In Claude Desktop, a request for a 7-day forecast of vite's npm downloads opens a Forecast Anything receipt with the forecast, its 10-90% band, the baseline and the provenance.">
</p>

<p align="center"><sub>The clip was recorded with Timestral 28M (its receipt says <code>timestral</code>). A new workspace now uses Chronos-3 Small, so the same command shows that model and different numbers.</sub></p>

Forecast Anything runs a forecasting model on your machine and gives it to your assistant over MCP. A new workspace uses Amazon's Chronos-3 Small (Apache-2.0); you can choose Google's TimesFM 2.5, Mistral's [Timestral](https://github.com/francescogabrieli/forecast_anything/blob/main/docs/implementation/timestral.md), or others. See [models](https://github.com/francescogabrieli/forecast_anything/blob/main/docs/models.md). Connect a CSV or Excel file, or name a public series. You write no code, and your data stays on your machine.

It works on any series with a time, a value and an availability time: a local CSV or Excel file, a public Google Sheets tab, a bounded HTTP JSON source, or a public npm, PyPI or Wikipedia series.

### Try it in a minute

You need macOS or Linux, git and [uv](https://docs.astral.sh/uv/getting-started/installation/). uv brings its own Python 3.12 if you do not have it.

```sh
uv tool install --python 3.12 "forecast-anything[mcp]"
forecast-anything model prepare chronos_3_small
forecast-anything demo
```

No assistant and no account needed. `model prepare chronos_3_small` runs once: it installs the pinned model code and downloads the weights, about 0.3 GB, under [their own license](#license). The demo then downloads two years of daily npm downloads of vite and, on your machine, forecasts the next days with the default model. It also backtests the same model against a weekly seasonal baseline on the past two years, so you see how often its band held before you trust it. It prints the result and writes the receipt as an HTML file you can save as an image. Point it at your own package with `forecast-anything demo npm <package>`, or at `pypi <package>` or `wikipedia <lang:Title>`.

No install at all? [Browse real receipts in your browser](https://huggingface.co/spaces/francescogab/forecast-anything): eight public series forecast with the same command, wins and losses alike.

### Why not just ask your assistant?

You can ask Claude or ChatGPT for a forecast directly, and the number may be good. What you cannot do is check it later. Forecast Anything does not claim to forecast better than your assistant. It makes the forecast something you can hold it to:

- **Recorded before the outcome.** Every forecast is stored immutably with its inputs, cutoff, model revision and assumptions. A chat answer can be regenerated or forgotten; this record cannot be rewritten after the fact.
- **No look-ahead.** Every observation records when it became available, and a forecast only sees what was known at its cutoff. An assistant asked about the past may already know what happened; a backtest here cannot.
- **Checked against what happened.** Backtests replay past cutoffs, and live forecasts are scored when the values arrive. You see the error against a seasonal-naive baseline and how often the actual value fell inside the 80% band, so you learn whether the bands deserve trust.
- **Reproducible numbers.** The same snapshot and model give the same forecast. The assistant assembles the requests; the core validates them and computes every number, and model prose is never used as evidence.
- **Your data stays local.** Long CSV histories and private series are read on your machine, not pasted into a chat.
- **A receipt you can share.** In Claude Desktop the result opens as a receipt: verdict, coverage, forecast against actuals and provenance, saved as an image with one click.

### Quick start

It works with Claude Desktop, Claude Code and Codex, and with any other MCP client through a config snippet. It needs [uv](https://docs.astral.sh/uv/getting-started/installation/) and git.

```sh
uv tool install --python 3.12 "forecast-anything[mcp]"
forecast-anything setup --client claude-desktop --prepare-model
```

Restart Claude Desktop, put a CSV or Excel file in the `sources` folder of the workspace that `setup` reports, and ask: *"Forecast the next two weeks of this file and tell me how much to trust it."* `--client` also accepts `claude-code`, `codex`, and `none` (prints a config snippet for any other MCP client). On macOS and Linux, `setup` runs the workspace as a login service. The [installation guide](https://github.com/francescogabrieli/forecast_anything/blob/main/docs/installation.md) covers checksums, updates, removal and running without a service. The [generated reference](https://github.com/francescogabrieli/forecast_anything/blob/main/docs/reference.md) lists every tool, provider and operator.

To install on macOS as a Claude Desktop extension instead, run `forecast-anything setup --client none --prepare-model`, then open the `forecast-anything-<version>.mcpb` file from the [GitHub releases](https://github.com/francescogabrieli/forecast_anything/releases). The extension replaces the configuration-file entry that `setup --client claude-desktop` writes, which Claude Desktop labels "Local dev". If you already have that entry, remove it first so that two servers do not run. The [installation guide](https://github.com/francescogabrieli/forecast_anything/blob/main/docs/installation.md#install-as-a-claude-desktop-extension) lists the steps.

In Claude Code, start with the plugin: `/plugin install forecast-anything --marketplace francescogabrieli/forecast_anything` (Claude Code 2.1.275 or later), then `/forecast-anything:setup`. Claude checks what is missing and asks before it installs anything. The [installation guide](https://github.com/francescogabrieli/forecast_anything/blob/main/docs/installation.md#install-as-a-claude-code-plugin) shows the two-step form.

**See it on real data.** Replay a daily retail forecast from a public CSV, and reopen the saved question: [real-data demo and 30-second video](https://github.com/francescogabrieli/forecast_anything/blob/main/docs/real-data-demo.md).

### Example: npm downloads of vite

In Claude Desktop, this prompt:

> Could a forecasting model have anticipated the daily npm downloads of vite? Backtest it on the last two years against a weekly seasonal baseline. Show me the forecasts issued from past dates next to what actually happened, with the 80% intervals, and tell me how often the actual value fell inside the interval.

The assistant registered the public npm series by name, with no file to prepare. It ran the backtest and reported only numbers that the core computed. The backtest forecast 7 days ahead and scored days 3 to 9 after each origin, because npm publishes with a delay.

- **Relative error against the weekly seasonal baseline:** 0.85, 0.94 and 0.81 for the exploration, selection and held-out final periods. Below 1 favours the model.
- **80% interval coverage:** 76%, 72% and 87% in those periods, and 78% overall. The nominal level is 80%.

This is one series. In a [test fixed in advance on 25 public series](https://github.com/francescogabrieli/forecast_anything/blob/main/benchmarks/public-series-results.md) (npm, PyPI and Wikipedia), Timestral 28M passed on 12 and failed on 13. React is among the failures.

### Measured once, on data no decision had seen

On a [pre-registered, single-use holdout](https://github.com/francescogabrieli/forecast_anything/blob/main/benchmarks/v1-holdout-protocol.md) of four public domains (M5 retail, household electricity, M4 daily macro series and Wikipedia traffic), the automatic model choice was as accurate as the best single Timestral checkpoint: MASE within 0.1% and CRPS within 0.1% in every domain. On the same forecast origins, Timestral 123M's MASE was 19–43% lower than the seasonal-naive baseline's across the four domains. Its 80% intervals covered 79–84% of outcomes. These numbers describe those frozen origins only. The full results, including where the classical models came close, are in [the results page](https://github.com/francescogabrieli/forecast_anything/blob/main/benchmarks/v1-holdout-results.md).

## How it works

```mermaid
flowchart LR
    A["Your assistant"] -- "MCP (stdio)" --> B["Local adapter<br/>computes nothing"]
    B -- "HTTP (loopback)" --> C["API + worker<br/>SQLite ledger"]
    C --> D["Local model<br/>on your CPU"]
```

1. **Preview and confirm a source.** The assistant reads a CSV from a folder you approved and proposes a mapping. You confirm what it cannot know, such as when each value became available. The data is frozen as an immutable snapshot.
2. **Forecast.** The worker runs the workspace's default model and a seasonal-naive baseline on that snapshot. The result carries point forecasts, quantiles, the model revision and every assumption.
3. **Check it.** Replay past cutoffs with a backtest, or score the forecast later against the values that actually arrived. The assistant reports what the core computed, never its own estimate.

The [quickstart](https://github.com/francescogabrieli/forecast_anything/blob/main/docs/quickstart.md) walks through this journey. The [MCP guide](https://github.com/francescogabrieli/forecast_anything/blob/main/docs/implementation/mcp.md) covers other clients and the two tool profiles. The default **essential** profile has 19 tools; `--profile full` adds saved questions, recurring watches and raw evidence reads.

## What works today

| Area | Status | Limits |
| --- | --- | --- |
| Assistant over MCP | Claude Desktop (configuration entry or `.mcpb` extension), Claude Code and Codex registration; any stdio MCP client by snippet. Tested with the official Python MCP SDK against a real API and worker. | Rendering inside each host varies; see the [compatibility matrix](https://github.com/francescogabrieli/forecast_anything/blob/main/docs/capabilities.md#compatibility-and-acceptance-matrix). |
| Sources | Local CSV, Excel, [Parquet](https://github.com/francescogabrieli/forecast_anything/blob/main/docs/connectors.md#local-parquet) with the optional `parquet` extra, public [Google Sheets](https://github.com/francescogabrieli/forecast_anything/blob/main/docs/connectors.md#public-google-sheets-tabs) tabs and bounded HTTP JSON, with explicit time, availability, unit, cadence and timezone. Public daily series include npm and PyPI downloads, Wikipedia pageviews and estimated unique devices by Wikipedia language. | Google Sheets tabs are registered from the API or the console, not through the assistant, and cannot be backtested yet. No pagination yet: see the open [connector issues](https://github.com/francescogabrieli/forecast_anything/labels/area%3A%20connector). |
| Forecasting | Chronos-3 Small (default for new workspaces), Chronos-3 Mini, TimesFM 2.5, Timestral 28M and 123M: pinned, local, with point forecasts and quantiles. See [models](https://github.com/francescogabrieli/forecast_anything/blob/main/docs/models.md). ETS, Theta, AutoARIMA and seasonal naive as comparators. | CPU only. Weights have their own license (see below). |
| Model comparison | Ask "Which model errs least on this file?" and the comparison scores 2 to 5 ready models on the same held-out origins against the seasonal rule. It names a model only when that model was best in both held-out periods. Descriptive: it qualifies no watch and changes no default. | Needs two ready models and enough history (10 held-out origins per period). A short history gives no verdict. |
| Evidence | Backtests over frozen past cutoffs report MAE, MAE relative to the seasonal baseline and interval coverage, plus later scoring against observed values and immutable records. | Results describe the frozen past origins they replay. The V1 holdout is reported separately, above. |
| Setup | `setup` installs a login service on macOS (LaunchAgent) and Linux (systemd user unit). | Windows is not supported yet: [three steps to get there](https://github.com/francescogabrieli/forecast_anything/issues/141). |
| Experimental | Joint sample paths for sums and threshold events across a horizon. | Not calibrated; no probability-accuracy claim. |

The [capability matrix](https://github.com/francescogabrieli/forecast_anything/blob/main/docs/capabilities.md) has the precise boundaries, and the [generated reference](https://github.com/francescogabrieli/forecast_anything/blob/main/docs/reference.md) lists every tool, provider and operator.

## Documentation

- [Quickstart](https://github.com/francescogabrieli/forecast_anything/blob/main/docs/quickstart.md) and [installation](https://github.com/francescogabrieli/forecast_anything/blob/main/docs/installation.md): first forecast, service, the Claude Desktop extension, updates and removal.
- [MCP guide](https://github.com/francescogabrieli/forecast_anything/blob/main/docs/implementation/mcp.md): tools, profiles, errors and provider selection.
- [Connectors](https://github.com/francescogabrieli/forecast_anything/blob/main/docs/connectors.md): mapping a source, availability time and adding a connector.
- [Architecture](https://github.com/francescogabrieli/forecast_anything/blob/main/docs/implementation/core.md), [API](https://github.com/francescogabrieli/forecast_anything/blob/main/docs/implementation/api.md) and [operators](https://github.com/francescogabrieli/forecast_anything/blob/main/docs/implementation/operators.md).
- [Timestral](https://github.com/francescogabrieli/forecast_anything/blob/main/docs/implementation/timestral.md): pinned revisions, parity check and weights license.
- [Benchmarks](https://github.com/francescogabrieli/forecast_anything/blob/main/benchmarks/README.md): the development comparison, and the [V1 holdout](https://github.com/francescogabrieli/forecast_anything/blob/main/benchmarks/v1-holdout-results.md).
- [Roadmap](https://github.com/francescogabrieli/forecast_anything/blob/main/docs/roadmap.md).

## Contribute

Start with [CONTRIBUTING](https://github.com/francescogabrieli/forecast_anything/blob/main/CONTRIBUTING.md), the [guide to adding a public source](https://github.com/francescogabrieli/forecast_anything/blob/main/docs/adding-a-public-source.md) and the issues labelled [`good first issue`](https://github.com/francescogabrieli/forecast_anything/labels/good%20first%20issue). `scripts/check.sh` runs the lint, type, contract and test checks that CI runs. Routine tests need no model weights, network model calls or private data. Report vulnerabilities privately, as described in [SECURITY](https://github.com/francescogabrieli/forecast_anything/blob/main/SECURITY.md). Questions go to [Discussions](https://github.com/francescogabrieli/forecast_anything/discussions/categories/q-a), and [Show and tell](https://github.com/francescogabrieli/forecast_anything/discussions/categories/show-and-tell) is the place to share a receipt, wins and losses alike. To ask for a series you want to forecast by name, open a [data source request](https://github.com/francescogabrieli/forecast_anything/issues/new?template=data-source.yml).

## License

Project code is under the [Apache License 2.0](https://github.com/francescogabrieli/forecast_anything/blob/main/LICENSE). Each model's weights are licensed by its vendor: Chronos-3 and TimesFM 2.5 under Apache-2.0; Timestral under a modified MIT license that requires a separate license above USD 20 million of global consolidated monthly revenue. `forecast-anything model list` and `model status` show the licence and its link. [NOTICE](https://github.com/francescogabrieli/forecast_anything/blob/main/NOTICE) lists the terms for dependencies, datasets and weights.
