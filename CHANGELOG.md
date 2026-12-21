# Changelog

All notable changes are listed here. The project follows [semantic versioning](https://semver.org/) from its first PyPI release.

## 1.1.0 (2026-12-21)

Confirming a file now says which rows were stored, a scored forecast says first whether it beat the seasonal baseline, and public Google Sheets tabs work as a source.

- A public Google Sheets tab works as a source, with no API key: register it from the console or the API with the spreadsheet ID and the tab ID. New source kind: `google_sheets`. The assistant's tools cannot register one yet, and it cannot be used for backtests or model comparisons. See `docs/connectors.md`. Thanks to Sinkleberg.
- Confirming a CSV or Excel file now reports what it did with each row: rows read, rows stored, rows left out because they were not yet available at the cutoff, rows merged as identical duplicates or superseded revisions, missing values, and the first and last stored value. The response's new `capture` field carries these counts. Before this change, a 51-row file that stored 39 rows gave no account of the other 12.
- The README states the essential profile's tool count correctly: 19 tools.
- Recorded evaluations carry a `baseline_comparison` and a `verdict_text`, derived when the record is read. The verdict says first whether the model did better, worse or the same as the seasonal baseline on that forecast, and names the average error of each. Stored evaluations and their identifiers do not change. `GET /v1/runs/{run_id}/evaluations` and `list_run_evaluations` return them; `get_evaluation` still returns the stored record alone.
- Backtest summaries carry a `verdict_text`, the same headline the demo receipt prints.
- For contributors: `scripts/check_number_provenance.py` labels where each number in an assistant's saved answer came from. See `docs/number-provenance.md`.
- **After upgrading, restart your assistant.** An MCP server left running from the previous version can reject the new fields: `capture` on confirmed files, and `baseline_comparison` and `verdict_text` on evaluations and backtest summaries.

## 1.0.0 (2026-12-18)

Forecast Anything now runs more than one local model. Upgrading from 0.6 keeps your workspace, forecasts and watches as they are.

- Correction to 0.6: a configured forecast sent again with the same graph under a new key now creates a new job. In 0.6 it failed with 409 `immutable_identity`, because the stored and the new graph differed only in list-versus-tuple form. The same key with a different body is still refused.
- Forecasts can use more than one local model. Chronos-3 Small and Mini (Amazon, Apache-2.0) and TimesFM 2.5 (Google, Apache-2.0) join Timestral. A new workspace uses Chronos-3 Small. `forecast-anything model list`, `model status`, `model prepare` and `model use` manage them; `setup` and `init` take `--model`. See `docs/models.md`.
- A workspace keeps its model in `config.json` under `model`. Existing workspaces keep Timestral and work unchanged. **Compatibility:** a workspace with a `model` key, and a database that has been opened with this version, cannot be read by version 0.6. Keep a copy of the workspace folder before upgrading if you may want to go back.
- `model_comparison` jobs and the `submit_model_comparison` and `get_model_comparison` tools compare 2 to 5 ready models on the same held-out origins, against the seasonal rule. The verdict names a model only when it was best in both held-out periods. A comparison is descriptive: it qualifies no watch and changes no default.
- The demo uses Chronos-3 Small when it is ready, else Timestral 28M; `demo --model` chooses another ready model, and the receipt names the model that ran. The results published for 12 of 25 public series are still Timestral 28M's.
- `get_diagnostics` and `GET /v1/capabilities` report the workspace default model and every catalog model's readiness, without paths or tokens.
- Timestral's pins, outputs, error codes and options are unchanged. The Timestral 123M model keeps its `timestral` ID under `timestral_model`, and gains the `timestral_123m` ID for a workspace default.
- Parquet files work as a local source, with the optional `parquet` extra and the same column mapping as CSV. They can be backtested. The guided MCP registration tools do not read them yet. New source kind: `parquet`. Thanks to maoji-y.
- A CSV source can declare a semicolon or tab delimiter with `"delimiter": {"constant": ";"}` in its mapping. Comma stays the default. Thanks to gndakota.
- New public series `unique_devices`: daily estimated unique devices of a Wikipedia language edition. Thanks to gulshairdev.

## 1.0.0rc1 (2026-12-16)

Release candidate. Everything in it is in 1.0.0, except TimesFM 3: the candidate included it, and 1.0.0 leaves it out because its non-commercial licence made it a special case the product could not support well. A workspace never had it as its default.

## 0.6.0 (2026-12-13)

- Excel files (`.xlsx`, `.xlsm`) work wherever a CSV does: the assistant lists them, previews the mapping and asks which sheet to read when there are several. A formula without a saved result is refused instead of read as an empty cell. New source kind: `excel`.
- The test on 25 public series that the README quotes is now published: `benchmarks/public-series-results.md` has the rules, all 25 results and the limits.

## 0.5.1 (2026-12-13)

- Every install command now passes `--python 3.12`. On a machine whose only Python is older, such as a Mac with Apple's 3.9, uv picked that one and the install stopped with "No solution found". The MCP Registry entry passes it to `uvx` too.
- `setup` no longer gets stuck on a busy port. A new workspace takes port 8000 or the next free one, a busy `--port` is refused before anything is written, and `--port` moves an existing workspace that is not running. Before, a failed first setup stored port 8000 and then rejected every other port.
- `model prepare` installs the CPU build of PyTorch on Linux. In the tested Ubuntu install this cut the program from 5.5 GB to 0.9 GB, because the PyPI build brings NVIDIA libraries that a CPU model never uses. Set `UV_TORCH_BACKEND` to choose another build.
- The package depends on `tzdata`. On Linux images without a system time zone database, `demo` stopped with `unresolved_source_mapping`.
- The Claude Code plugin's setup skill asks for **Reconnect** in `/mcp` and no longer offers a restart. Claude Code remembers a failed connection for about 15 minutes, across restarts too.
- The README, the website and the Hugging Face page name what you need first (uv and git) and list `model prepare` before the demo. The website's footer links wrap on 320-pixel screens.
- `packaging/claude-directory-plugin/` holds a version of the Claude Code plugin for Anthropic's plugin directory, which accepts local servers and scripts only from Verified organizations. It contains skills and no code: the user runs the install commands, and `setup --client claude-code` adds the MCP server. The plugin in this repository's marketplace is unchanged.
- `docs/privacy.md` says what the program stores, where, and what leaves the machine, and what the website does. The site's footer links it. No public page loads fonts from Google: the unpublished Gradio Space now embeds the site's own files.
- Contributors get more automatic checks, and the program behaves the same. Ruff also looks for security and performance problems and refuses new functions above a complexity of 20. import-linter enforces the module boundaries. The numerical core, providers, operators and connectors declare every type. Biome lints the console and the site, CodeQL scans the code, and Dependabot follows the npm packages. `.pre-commit-config.yaml` runs the fast checks before a commit and is optional.
- The development lock files move `filelock`, `opentelemetry-api` and `cross-spawn` to versions without known vulnerabilities. Four functions that nothing used are gone.

## 0.5.0 (2026-12-12)

- `forecast-anything demo` also forecasts the days ahead. After the backtest it issues one forecast from the latest published day with the same model, horizon and weekly baseline, reaching as far as the backtest scored (skipped leads plus the 7-day horizon). The terminal receipt and the HTML receipt open with the days that had not started at issue (median and 10–90% band), then the backtest. The HTML receipt adds the backtest's overall coverage beside the forecast and the recent actual values to its chart; it computes no number of its own. The static receipt payload gains an optional `forecast` presentation. If the forecast fails, the demo says so and keeps the backtest receipt.
- Every receipt names the project and links the repository: the MCP receipt view, the saved PNG, the demo's HTML file and its terminal text.
- README: the first screen is the promise, a 16-second clip of Claude Desktop opening a receipt, the one-command demo and "Why not just ask your assistant?"; the vite example follows the quick start.
- The Claude Code plugin works on a machine without Forecast Anything. Its new `setup` skill checks what is missing, says what would be installed and under which weights license, and runs the install only after the user agrees. While the program is missing, the skills tell Claude to set it up instead of estimating a forecast itself. The launcher names `/forecast-anything:setup` when the command or the workspace is missing. The plugin folder has a README.
- The release workflow publishes `server.json` to the official MCP Registry as `io.github.francescogabrieli/forecast-anything`.
- `forecast-anything mcp` without `--config` uses the default workspace that `setup` creates. If there is none, it exits with `workspace_not_set_up` and names the setup command. The `FORECAST_ANYTHING_*` environment configuration keeps working as before.
- A free Hugging Face Space shows real `demo` receipts for eight public series (npm, PyPI, Wikipedia) and is listed on the Timestral 28M model page; the README links it. `packaging/huggingface-space/build.py` rebuilds the gallery, and `packaging/huggingface-space-gradio/` keeps an interactive version for a paid Space.
- DESIGN.md is the design system for every public surface (site, receipt, Hugging Face Space, sharing images, new pages), with form fields and rules for third-party frameworks; AGENTS.md and CLAUDE.md point to it.
- The public site lists every install route (the CLI with `setup` for Claude Desktop, Claude Code, Codex or none, the terminal `demo`, the Claude Desktop extension and the Claude Code plugin), adds a social preview image and a canonical link, and loads the real plate's data only when that figure nears the viewport.

## 0.4.0 (2026-12-08)

- The repository no longer carries internal material: planning drafts and launch drafts under `output/`, early design sketches under `.impeccable/decision/`, a third-party skills lock file and the pre-launch publication checklist. They remain in the git history. NOTICE now states the Apache-2.0 license plainly.
- `docs/installation.md` has a "Connect other assistants" section with a config snippet for Codex, Claude Code, Gemini CLI, Cursor, VS Code and Windsurf, and says that the ChatGPT app does not connect to this local stdio server. Codex is the OpenAI route.
- `docs/capabilities.md` records the live harness checks of 2026-12-08. Codex CLI 0.167.0 and Claude Code 2.1.332 each called `get_diagnostics` on the local server and got `ready: true`. Gemini CLI and Cursor Agent could not run on this Mac, and their snippets, like the VS Code and Windsurf ones, are documented, not tested.
- Contributing: [CONTRIBUTING](CONTRIBUTING.md) gives clean-clone setup steps, the test commands that CI runs and where to start. [Adding a public source](docs/adding-a-public-source.md) describes how to add a named-series provider.
- The code of conduct is the Contributor Covenant 2.1, with a private GitHub route for reports. SECURITY describes GitHub's private vulnerability reporting, and no longer calls the project a release candidate.
- Issue and pull request forms: the bug report asks for `forecast-anything doctor` output, and a new data source request form covers forecasting a public series by name. The pull request template is `PULL_REQUEST_TEMPLATE.md`, and its checklist names `scripts/check.sh`.
- The [roadmap](docs/roadmap.md) lists what has shipped, the next work and the known limits. The MCP guide, PRODUCT.md and the quality roadmap no longer describe registration as CSV-only, the project as unpublished on PyPI, or CI as a shorter list of checks.
- `forecast-anything demo` backtests a public daily series in one command, with no workspace and no assistant: `demo` (npm `vite`), `demo npm <package>`, `demo pypi <project>` and `demo wikipedia <language:Title>`. It runs the product's public-series backtest in-process on a throwaway ledger (pinned Timestral 28M against a weekly seasonal baseline, 7-day horizon, up to 50 origins per partition), prints a short text receipt with the verdict, relative MAE and 10–90% band coverage per partition and overall, and writes one self-contained HTML receipt to Downloads. The file is never overwritten. `--open` opens it in the browser. Without a prepared model, it prints the prepare command and the weights license line, then exits non-zero without downloading anything.
- The MCP receipt view has a static mode. A page that embeds its presentation and final-partition forecast pages renders without an MCP host, and "Save as image" there is a normal browser download. Host-only actions are not offered.
- `execute_backtest` takes an optional `on_origin` progress callback, which observes a run without changing its outcomes. The Downloads helpers moved from the MCP adapter to `forecast_anything/downloads.py`, so the core can write receipt files without importing the MCP SDK.
- A configured forecast no longer fails when a missing day falls in the last season. The seasonal-naive baseline (`seasonal_naive`, used as the comparison node) raised `missing_observation` and failed the whole job, so no forecast was produced, not even the primary model's. A target whose same-season source is missing now takes the most recent observed value at that seasonal position, looking back whole periods (t-p, t-2p, ...) for at most four periods. It fails with `missing_observation` only when all four are missing. A forecast that used a fallback says so in its assumptions (`seasonal_naive missing_day_fallback`). Forecasts without a missing value in the repeated season are unchanged. Backtests are unchanged: they still skip origins whose history has a missing value.
- The console is in English: navigation, labels, buttons, aria labels, status and error messages, the page title and the `lang` attribute. The disconnect button reads "Disconnect this browser". Dates keep the same `dd/mm/yyyy` output, now formatted with the `en-GB` locale. The qualification and requalification notes that the worker writes to the question inbox are in English too. Only new records use the English wording; stored records and migrations are unchanged.

## 0.3.6 (2026-12-08)

- "Save as image" in the MCP view asks the host to save the PNG through the MCP Apps download method (`ui/download-file`) when the host advertises it. Otherwise an app-only `save_receipt_image` tool writes it to the Downloads folder (or the home folder when Downloads is missing) as `forecast-anything-<kind>-<id>.png`, never overwriting a file. The view reports only what happened: the earlier "Download started" message was shown in hosts that block downloads, where no file was written. Claude Desktop is not verified until the user retests.
- `save_receipt_image` accepts only a PNG of at most 8 MiB whose chunks and CRCs parse, and only an identifier that is a plain name, never a path. It is listed with `_meta.ui.visibility: ["app"]`, so the assistant does not see it. It is outside the profile counts (essential 17, full 61) and the Claude Desktop extension's tool list.
- `open_context_view` without `browser_url` no longer invites the assistant to ask for a console origin. The text and the `browser_url` and `get_browser_link` descriptions say that a browser link needs the optional local console, which runs only when the user starts it.

## 0.3.5 (2026-12-07)

- The project presents itself as "Forecast anything, and check it later." instead of "Timestral, from your assistant." Timestral stays the default model and is named as such in the README, the PyPI description, the site, the MCP server description and the Claude Desktop extension. A scope line says what it works on today: series with a time, a value and an availability time.
- A Claude Code plugin, `packaging/claude-code-plugin/forecast-anything`, gives Claude Code the `forecast-anything` MCP server and a `forecast-anything` skill in one install. After `uv tool install "forecast-anything[mcp]"` and `forecast-anything setup --client none --prepare-model`, run `/plugin marketplace add francescogabrieli/forecast_anything` and `/plugin install forecast-anything@forecast-anything`. The marketplace is `.claude-plugin/marketplace.json` at the repository root. The plugin's launcher passes the default workspace config, because `forecast-anything mcp` applies a workspace's token and API URL only with `--config`.
- `tests/unit/test_claude_code_plugin.py` checks that the plugin version equals `pyproject.toml`, that the marketplace points at the plugin, that the launcher starts the installed command at the default config on macOS and Linux, and that the skill names only tools in the MCP catalog.
- The MCP view for a stored result is a receipt in English, set on the paper and ink palette of the project. A backtest report shows the verdict against the seasonal baseline, the final-partition relative MAE, the 10–90% interval coverage per partition and overall, a forecast-against-actuals chart, a partition table, provenance and the scores' limit. A run shows its forecast with the 10–90% range, periods that had started before issue, the issue time, model revision and baseline. Numbers are formatted for reading (for example 1.12M) while the structured data keeps full precision.
- The receipt can be saved as a PNG ("Save as image") or copied ("Copy image"). Hosts that block downloads or clipboard writes show a short message instead.
- `open_context_view` joins the essential profile, which now has 17 tools. `browser_url` is optional: without it the result has no browser link and the summary and view still work. `get_browser_link` still requires it.
- For kind `report`, `resource_id` is the `report_id` that `summarize_backtest` returns, not the `backtest_id`. The tool description says so.
- Run presentations record the `provider_revision` of each provider (`get_forecast_presentation`).
- The text summary returned by `open_context_view` is in English.

## 0.3.4 (2026-12-05)

- The Claude Desktop extension starts `~/.local/bin/forecast-anything` with the default workspace directly. Claude Desktop does not expand `${HOME}` inside an extension's settings defaults, so the first build looked for a file literally named `${HOME}/.local/bin/forecast-anything` and could not start.
- The README opens with a question a reader can check. It shows the vite npm backtest prompt, the numbers the core returned for it, and the result on 25 public series: Timestral passed on 12 and failed on 13. The quick start comes next, then the reasons to trust the numbers and the V1 holdout.
- The capability table says that backtests report relative MAE and 80% interval coverage. The V1 holdout is listed separately.
- A Claude Desktop extension, `forecast-anything-<version>.mcpb`, is attached to each GitHub release. Claude Desktop installs it as an extension, not as a configuration entry labelled "Local dev". It contains no Python code: it starts the `forecast-anything` command installed with uv, through `forecast-anything mcp --config`, at its default path with the default workspace. `scripts/build_mcpb.py` builds it from `packaging/mcpb/manifest.json`, reading the version from `pyproject.toml` and the tool list from the essential profile. The extension is macOS only. `setup --client claude-desktop` is unchanged.
- The PyPI upload still holds only the wheel and source distribution. The `.mcpb` is a separate artifact in the publish workflow.

## 0.3.3 (2026-12-02)

- Upgrades no longer leave the service on the previous version. A service keeps the code it started with even after the installed files change, so a new MCP adapter talked to an old API and failed with `invalid_response` or `not_found`. `/health` now reports the version the service loaded, not the one on disk. `setup` restarts a service running another version, and MCP tools stop with `service_outdated`, naming both versions and the restart command, until the service runs the installed version.
- `setup` without `--prepare-model` after an upgrade now says to rerun it with `--prepare-model`. Upgrading removes the separately installed Timestral code; the cached weights stay.
- `get_backtest_forecasts` adds `last_observed` to each origin: the last period the forecast saw. With the issuance time it shows why scoring starts after the periods that had already begun.
- The installation guide has an upgrade section.

## 0.3.2 (2026-12-02)

- Backtests report interval coverage. `summarize_backtest` and the backtest presentation add `partition_interval_coverage`: per partition, how many scored periods had their actual inside the model's 0.1 to 0.9 quantile band (`covered_cells` of `interval_cells`, with `interval_coverage`). The band is nominally 80%. The rate is `null` with `interval_coverage_reason` when the model returned no 0.1 and 0.9 quantiles, as seasonal naive does. The core computes it from the stored runs and the frozen actuals.
- New MCP tool `get_backtest_forecasts`, in the essential profile (16 tools), and the route `GET /v1/backtests/{backtest_id}/forecasts`. It returns a bounded page of evaluated origins: each scored period's actual, the model's point or median, its 0.1 and 0.9 quantiles, the baseline point and whether the actual was inside the band. Filter with `partition`; a page holds at most 10 origins and about 80 periods, and `next_offset` continues it.
- `submit_backtest` rejects unsupported model options when it is submitted, with `unsupported_options` and the same `options` details that a forecast reports. Before, the backtest was accepted and every origin failed with `execution_error`. Providers expose the check as `validate_options`, which their own forecasts also use.
- MCP errors keep the `options` detail, so an assistant can see which option to remove.
- The MCP instructions tell the assistant to report only numbers its tools return, and never to compute forecasts, backtests or accuracy itself, with other tools or elsewhere.

## 0.3.1 (2026-12-01)

- npm outage handling no longer hides real counts. 0.3.0 treated any day with a zero registry-wide total as missing, but npm also reports a zero total on days when packages were counted (for example nine days between April and July 2025). Every later backtest origin was then excluded for `missing_history`. A day is now missing only when the package's own count and the registry total are both zero.
- The MCP server introduces itself as **Forecast Anything**, with a description, the project link and an icon (SVG and PNG, sent inline), so clients that show server details no longer fall back to the raw entry name. The site, its touch icon and the console use the same mark.
- `setup` registers the MCP server as `forecast-anything` instead of `forecast-anything-<id>`. A workspace already registered under its derived name keeps it, so rerunning setup adds no second entry. A second workspace falls back to the derived name.

## 0.3.0 (2026-12-01)

Ask for a forecast of a public series by name, and check it against the past right away.

- Public series by name, with no file to prepare: npm downloads, PyPI downloads and Wikipedia pageviews. The MCP tools `preview_public_source` and `register_public_source` join the essential profile, which now has 15 tools. The API adds `POST /v1/sources/public-preview` and `POST /v1/sources/public`, and sources gain the kind `public`.
- The core fixes each public series' URL, mapping and availability: a daily value is usable one full day after its day closes.
- npm counter outages are missing values, not zeros. npm reports zero downloads for every package on days its counter was down (for example 14, 19 and 20 October 2026). The connector reads the registry-wide total for each range and keeps a day whose total is zero as missing, so forecasts, backtests and evaluations no longer treat an outage as a real collapse.
- Backtests on public series. A forecast is issued when its origin's value is published; periods that had already started by then are forecast but not scored, so the scored horizon starts after the publication lag. The report's assumptions state the lead, the backtest summary adds `scored_lead_steps`, and CSV backtests are unchanged.
- Forecast presentations flag points whose period had already started at issuance (`started_before_issue`). Evaluations score only periods that start after the forecast's `as_of`, so a live forecast of a public series can be checked later; before, such a forecast failed evaluation with `invalid_forecast_calendar`.

## 0.2.1 (2026-12-01)

Never tagged or published to PyPI; these changes ship in 0.3.0.

- The links on the PyPI project page work: the README now uses absolute URLs.
- The README no longer includes the animated code map.
- The website no longer flashes the finished chart before its drawing animation, and the forecast lines no longer jitter while they appear.

No changes to the package code.

## 0.2.0 (2026-11-29)

The first release on PyPI, as `forecast-anything`.

### For people using an assistant

- `setup --client` registers the MCP server with Claude Desktop, Claude Code or Codex; `--client none` prints a snippet for any other stdio client.
- Linux support: `setup` and `service` manage a systemd user unit, matching the macOS LaunchAgent.
- The default **essential** profile exposes 13 tools for the core journey; `--profile full` exposes all 58.
- The assistant sees the approved CSV folders and their files as `~/...` paths, never the account name. It can refer to a file by its name.
- Failures carry their specific code and safe details. Examples: `unresolved_source_mapping` with the missing roles, a failed run's node and error, and `source_forbidden` with how to grant access.
- Daily date-only values are calendar days, so daylight-saving changes no longer break a daily grid.
- Availability delays: `{"column": "date", "delay": "20h"}` declares when each value becomes known.
- Forecast presentations keep the quantiles nearest 0.1, 0.5 and 0.9.

### Forecasting and evidence

- Backtests issue each forecast when its origin's value is first published. A value published once its target has started is excluded with `history_published_after_target_start`.
- `summarize_backtest` reports how many origins were not scored, and why.
- The seasonal-naive baseline needs only its last season observed, so a few earlier gaps no longer fail a forecast.
- Automatic model choice (`pipeline_auto`) across Timestral 28M and 123M, their ensemble and residual-corrected pipelines. It uses a stability rule fixed on development data, plus a reliability indicator.
- Experimental joint paths from Timestral quantiles (`options.joint_paths`), with no calibration claim.
- The [V1 holdout](benchmarks/v1-holdout-results.md): a pre-registered, single-use evaluation on four public domains, passed in all four.

### For contributors

- `docs/reference.md` is generated from the code and checked in CI.
- A shorter CONTRIBUTING, a code of conduct, issue and pull request templates, and `scripts/check.sh`.
- Ten scoped good first issues.

## 0.1.1

First tagged release candidate: local API, worker, SQLite ledger, MCP stdio adapter, console, and the macOS LaunchAgent.
