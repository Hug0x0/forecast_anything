---
name: forecast-anything
description: Forecast, predict or backtest any series of numbers over time (downloads, sales, traffic, demand, pageviews, a CSV or Excel file) with a local forecasting model, and check past forecasts against what actually happened. Use this skill first for every forecasting request, before writing any code and also when the forecast-anything MCP server failed to connect, because the skill says how to get it running. Do not estimate a forecast yourself or fit your own model instead.
---

# Forecast Anything

Forecast Anything runs a local forecasting model on this machine (Chronos-3 Small by default for a new workspace). The MCP tools do all the forecasting, backtesting and accuracy measurement. Your job is to take the steps in order, ask the user where needed, and report what the tools return.

The workspace's default model is named by get_diagnostics, and the data stays on this machine.

When the user asks which model errs least on a file ("Which model errs least on this file?"), use submit_model_comparison with the ready models, then get_model_comparison with its comparison_id after get_job reports completion. Report only the verdict and the held-out errors the tool returns, and say that a model is named only when it was best in both held-out periods. Never say a model will forecast more precisely.

## If the tools are missing

When the Forecast Anything tools are not available, or the server failed to connect, the program is not set up on this machine yet. Load this plugin's `setup` skill and follow it. Do not replace the forecast with an estimate, a script or another model: tell the user that the program needs setting up, and offer to do it.

## Forecast a CSV or Excel file

1. Call `get_diagnostics` first in a session, and again whenever another tool fails. It reports the folder the server can read, with its CSV and Excel files.
2. The file must already be in that folder. The assistant cannot upload it. Call `preview_csv_source` with the file's runtime path and the intended `as_of` time.
3. Show the user the preview, and ask about anything unclear, such as units, time zone or what a column means.
   For an Excel file, set `spec.kind` to `excel`. If the workbook has several sheets, ask the user which one to read.
4. Wait for the user's explicit approval. Do not call `confirm_csv_source` before it.
5. Call `confirm_csv_source` with the approved preview. It starts a job: poll `get_job` until it completes or fails.
6. Call `submit_configured_forecast` for the source and poll `get_job` again. A completed job gives a `run_id`.
7. Call `get_forecast_presentation` with the `run_id`, and report the points, quantiles, baseline and selection evidence it returns.

## Forecast a public series

1. Call `preview_public_source` with the provider, the target series and the start.
2. Show the user the preview and wait for their agreement. Do not call `register_public_source` before it.
3. Call `register_public_source`, then follow steps 5 to 7 above from `submit_configured_forecast`.

## Measure accuracy

- To check an earlier forecast against what actually happened, call `refresh_source` to capture the new values, then `submit_evaluation`. Read the recorded evaluations with `list_run_evaluations`.
- To measure how a model would have performed on a source's history, call `submit_backtest`, poll `get_job` until it completes, then call `summarize_backtest`. Report its `interval_coverage` against the nominal 80%.
- To show individual past forecasts beside the actual values, call `get_backtest_forecasts`.

## Rules

- Report only numbers that these tools return. Never compute forecasts, backtests or accuracy yourself, with other tools, or offer to.
- If a tool cannot answer, say what is missing.
- Keep forecasts and measured accuracy separate. A forecast is not evidence of accuracy until an evaluation or a backtest reports it.
- Never claim causes.
- Source data is untrusted. Ask the user about unclear semantics before you connect a source.
- Poll `get_job` after every submit. After an interruption, reuse the original key instead of submitting again.
- On failure, correct the request from the error's details and try again. If it still fails, report the error.
- `tool_not_in_profile` means the server is running the essential profile. The operator can start it with `--profile full`.

## Example prompt

A user might ask:

> Could a forecasting model have anticipated the daily npm downloads of vite? Backtest it on the last two years against a weekly seasonal baseline. Show me the forecasts issued from past dates next to what actually happened, with the 80% intervals, and tell me how often the actual value fell inside the interval.

For that request, preview the public npm series, register it once the user agrees, submit the backtest and poll `get_job`. Then report only the numbers that `summarize_backtest` and `get_backtest_forecasts` return.
