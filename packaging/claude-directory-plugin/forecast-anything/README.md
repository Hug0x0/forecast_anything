# Forecast Anything

Ask Claude Code for a forecast, see how often the same model was right on past data, and score the forecast when the real values arrive. The forecasting runs on your machine with a local model (Chronos-3 Small by default). Claude assembles the requests, and the local program computes every number.

**This plugin contains instructions only.** The forecasting needs the open-source Forecast Anything program, which you install yourself with the two commands below. The plugin runs no code, starts no server and installs nothing.

## Start

You need Claude Code on macOS or Linux, [uv](https://docs.astral.sh/uv/getting-started/installation/) and git. Windows is not supported yet.

1. Run `/forecast-anything:setup`. Claude checks what is missing and explains what the next two commands install.
2. Run them in your terminal. Each can take several minutes:

   ```sh
   uv tool install --python 3.12 "forecast-anything[mcp]"
   ~/.local/bin/forecast-anything setup --client claude-code --prepare-model
   ```

3. Restart Claude Code and ask:

   > Forecast the daily npm downloads of vite for the next 7 days.

Other requests to try:

> Could a forecasting model have anticipated the daily npm downloads of vite? Backtest it on the last two years against a weekly seasonal baseline.

> Forecast the next 14 days from the sales file in my Forecast Anything folder, and show me the 80% interval.

> Check last week's forecast against what actually happened.

## What the two commands install

- The [`forecast-anything`](https://pypi.org/project/forecast-anything/) package from PyPI, with PyTorch, in its own uv environment: about 700 MB on macOS and 900 MB on Linux.
- The Chronos-3 Small weights from Hugging Face (Apache-2.0) and the pinned model code from PyPI, both at pinned revisions.
- A background service that starts at login and listens only on 127.0.0.1.
- One local MCP server, `forecast-anything`, in your Claude Code user configuration.

Chronos-3 Small's weights are Apache-2.0. Timestral's weights have a separate [Modified MIT license](https://huggingface.co/mistralai/Timestral-28M/blob/main/LICENSE). A company with more than USD 20 million in global consolidated monthly revenue needs its own license from Mistral.

## What the plugin contains

- **The `forecast-anything` skill.** The steps for forecasting a CSV file or a public series, and for measuring accuracy.
- **The `setup` skill.** Read-only checks, an explanation of what would be installed, and the commands for you to run to install, upgrade or remove the program.

## Data and network

The plugin sends nothing. The program keeps your CSV files and forecasts on your machine. When you ask for a public series, it requests that series by name from npm, PyPI Stats or Wikimedia. The results that its tools return go into your conversation with Claude, like any other tool result. There is no telemetry, and no account or API key. The [privacy page](https://github.com/francescogabrieli/forecast_anything/blob/main/docs/privacy.md) has the details.

## Remove

Uninstalling the plugin leaves the program in place. Run `/forecast-anything:setup` and ask to remove it, or follow the [installation guide](https://github.com/francescogabrieli/forecast_anything/blob/main/docs/installation.md).

## More

[Source, documentation and measured results](https://github.com/francescogabrieli/forecast_anything). Questions and problems go to the [issue tracker](https://github.com/francescogabrieli/forecast_anything/issues). The code is under the Apache-2.0 license.
