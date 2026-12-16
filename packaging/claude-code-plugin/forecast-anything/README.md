# Forecast Anything for Claude Code

Ask Claude for a forecast, see how often the same model was right on past data, and score the forecast when the real values arrive. The forecasting runs on your machine with a local model (Chronos-3 Small by default). Claude assembles the requests, and the local program computes every number.

## Start

1. Install the plugin. From this repository's marketplace:

   ```text
   /plugin install forecast-anything --marketplace francescogabrieli/forecast_anything
   ```

2. Run `/forecast-anything:setup`, or just ask for a forecast. Claude checks what is missing, tells you what it would install, and asks before it runs anything.
3. Reconnect the server from `/mcp`, then ask:

   > Forecast the daily npm downloads of vite for the next 7 days.

You need macOS or Linux, [uv](https://docs.astral.sh/uv/getting-started/installation/) and git. Windows is not supported yet.

## What the plugin contains

- **An MCP server entry.** A short shell script, `scripts/start-mcp.sh`, starts the `forecast-anything` command installed on your machine. If the command or its workspace is missing, the script says so and exits. It never downloads or installs anything.
- **The `forecast-anything` skill.** The steps for forecasting a CSV file or a public series, and for measuring accuracy.
- **The `setup` skill.** The steps for installing, upgrading and removing the program, each with your approval.

## What setup installs

Setup happens only after you agree to it:

- the [`forecast-anything`](https://pypi.org/project/forecast-anything/) package from PyPI, with PyTorch, in its own uv environment;
- the Chronos-3 Small weights from Hugging Face (Apache-2.0) and the pinned model code from PyPI, both at pinned revisions;
- a background service that starts at login and listens only on 127.0.0.1.

Chronos-3 Small's weights are Apache-2.0. Timestral's weights have a separate [Modified MIT license](https://huggingface.co/mistralai/Timestral-28M/blob/main/LICENSE). A company with more than USD 20 million in global consolidated monthly revenue needs its own license from Mistral.

## Data and network

Your CSV files and forecasts stay on your machine. When you ask for a public series, the local program requests it by name from npm, PyPI Stats or Wikimedia. The results that the tools return go into your conversation with Claude, like any other tool result. The plugin has no telemetry and needs no account or API key.

## More

[Source, documentation and measured results](https://github.com/francescogabrieli/forecast_anything). The code is under the Apache-2.0 license.
