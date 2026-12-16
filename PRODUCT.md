# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

In this order of priority:

1. **Developers who already use Claude Desktop, Claude Code or Codex** and know MCP. They arrive from a launch post (Show HN, Reddit) and want to install it and get a first forecast within minutes.
2. **Analysts and data scientists** who forecast for work and care that results are verifiable: no look-ahead, immutable records, an honest baseline comparison.
3. **People who cannot program** who have a CSV (sales, visits) and want to ask an assistant for a forecast in plain language, often in a language other than English.

## Product Purpose

Forecast Anything makes local time-series models (Chronos, TimesFM and Timestral) usable from any assistant over MCP. You connect a CSV, ask for a forecast, and check later whether it was right. The goal is to democratize a capable forecasting model while keeping every number checkable. Success is someone going from install to a trustworthy first forecast without writing code.

## Positioning

A bare Timestral script gives numbers. Forecast Anything gives numbers you can check: every observation records when it became available, so a forecast only sees what was known at its cutoff. Every forecast is stored immutably with its inputs, model revision and assumptions. Backtests compare against a seasonal-naive baseline and say when evidence is insufficient. The assistant assembles requests, and the local core computes every number; model prose is never evidence.

## Operating Context

- Runs entirely on the user's machine (macOS or Linux), on CPU, with no API key. Data does not leave the machine.
- One command (`forecast-anything setup --client claude-desktop --prepare-model`) installs a login service and registers the MCP server with Claude Desktop, Claude Code or Codex. Any other stdio MCP client works through a printed snippet.
- The user talks to the assistant. The assistant previews a CSV from an approved folder, asks what it cannot infer (when each value becomes known, unit, cadence), forecasts, and compares with history.
- An optional local web console shows forecasts, inputs and evidence in detail.

## Capabilities and Constraints

- Sources: local CSV, bounded HTTP JSON, and named public series (npm and PyPI downloads, Wikipedia pageviews). Spreadsheets, Parquet and databases are not supported yet.
- Models: Chronos-3 Small (default for new workspaces), Chronos-3 Mini, TimesFM 2.5, TimesFM 3 (non-commercial licence only), Timestral 28M and 123M, pinned and local. ETS, Theta, AutoARIMA and seasonal naive serve as comparators.
- Evidence: backtests over frozen past cutoffs, later scoring against observed values, immutable SQLite records.
- Experimental: joint sample paths, with no calibration claim.
- Published on PyPI as `forecast-anything`. Windows is not supported.
- Licenses: the code is Apache-2.0. Each model's weights have the vendor's licence: Chronos-3 and TimesFM 2.5 under Apache-2.0; TimesFM 3 under a non-commercial licence that each user accepts for themselves; Timestral under a modified MIT license that requires a separate license above USD 20 million of global consolidated monthly revenue.
- The public site is a static, prerendered Vite + React project in `site/`, deployed on Vercel at its `.vercel.app` URL. No custom domain is decided.
- The site's primary action is the GitHub repository; the install command is the secondary action, shown right after it.

## Brand Commitments

- The name is **Forecast Anything**. The line is "Forecast anything, and check it later." Each model belongs to its vendor (Amazon, Google, Mistral AI); the project is independent and must not imply endorsement by Amazon, Google, Mistral or Anthropic.
- Voice: plain, precise and honest about limits. Claims are always scoped to the evidence behind them.

## Evidence on Hand

- **V1 holdout** (`benchmarks/v1-holdout-results.md`): pre-registered and evaluated once on four public domains (M5 retail, household electricity, M4 daily, Wikipedia traffic).
  - The automatic choice matched the best single Timestral (MASE within 0.1%) in every domain.
  - Timestral 123M had a lower MASE than seasonal naive everywhere (relative MASE 0.57–0.81).
  - Its 80% intervals covered 79–84% of outcomes.
  - ETS, Theta and AutoARIMA came within about 2% on M4 daily.
- A recorded synthetic demo: `examples/release-demo/observations.csv` and `site/demo-data.json`.
- A real-data replay video: `docs/media/retail-replay.mp4`.
- The site's hero plate draws a synthetic, seeded series (`site/src/plate.ts`), labelled as illustrative on the page.
- **Absent, and not to be fabricated:** testimonials, user counts, GitHub stars, logos of users or press, and any accuracy claim beyond the V1 holdout.

## Product Principles

1. **Every number is checkable.** Show where it came from and what it does not prove.
2. **The assistant is the interface; the core is the authority.**
3. **Local by default.** No account, no key, no data leaving the machine.
4. **Honest limits are a feature.** State what does not work yet next to what does.
5. **Open to contributors.** Scoped first issues, a single check script, and a generated reference.
