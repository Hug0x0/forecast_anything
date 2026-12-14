---
name: setup
description: Guide the user through installing, connecting, repairing, upgrading or removing the Forecast Anything program that this plugin's skills need. Use when the Forecast Anything tools are missing or failed to connect, or when the user has just installed the plugin. Claude checks and explains; the user runs the install commands.
---

# Set up Forecast Anything

This plugin holds instructions only. The forecasting is done by a separate open-source program, Forecast Anything, that the user installs on this machine. Once it is set up, Claude Code has its tools.

The user runs every command that installs, changes or removes something, in their own terminal. Do not run those commands for them. You may run the read-only checks in step 1.

## 1. Check what is already there

If the Forecast Anything tools are available, call `get_diagnostics`. When it reports that everything is ready, there is nothing to set up: say so and stop.

Otherwise run only these read-only checks:

- The system: `uname -s`. Forecast Anything supports macOS and Linux. On Windows, say that it is not supported yet and stop.
- uv: `command -v uv`.
- git: `git --version`. uv needs it to fetch the pinned model code.
- The Claude Code command: `command -v claude`. Setup uses it to add the server.
- The program: `ls ~/.local/bin/forecast-anything`.

If uv or git is missing, point the user to https://docs.astral.sh/uv/getting-started/installation/ or to their system's git package. If `claude` is missing, point them to https://code.claude.com/docs/en/setup. Continue when they have what was missing.

If the program is there but its tools are not, the second command in step 3 is enough.

## 2. Explain what will be installed

Tell the user all of this before you show any install command, and ask whether they want to go on:

- The `forecast-anything` package comes from PyPI and gets its own environment, with PyTorch. That takes about 700 MB on macOS and 900 MB on Linux.
- Setup downloads the Chronos-3 Small weights from Hugging Face (about 0.3 GB, Apache-2.0) and the pinned model code from PyPI, both at pinned revisions.
- The Chronos-3 Small weights are Apache-2.0. If you choose Timestral, its weights are Modified MIT: a company with more than USD 20 million in global consolidated monthly revenue needs a separate license from Mistral. The text is at https://huggingface.co/mistralai/Timestral-28M/blob/main/LICENSE.
- Setup adds a background service that starts at login and listens only on this machine, at 127.0.0.1, on port 8000 or the next free one.
- Setup adds one local MCP server, `forecast-anything`, to the user's own Claude Code configuration, so it is available in every project.
- CSV files and forecasts are stored on this machine. The results that the tools return appear in this conversation, like any tool result.

If the user says no, stop. Nothing has changed.

## 3. The user installs it

Show the user these two commands and ask them to run them in a terminal, one after the other. Each can take several minutes.

```sh
uv tool install --python 3.12 "forecast-anything[mcp]"
```

```sh
~/.local/bin/forecast-anything setup --client claude-code --prepare-model
```

The second command prints a JSON report. It worked when `ready` is true. Otherwise ask the user for the report's `code` and `recovery` text, and help them follow it. If the port is taken, they can choose a free one with `--port`.

## 4. Start a new session

Claude Code loads the new server when it starts. Ask the user to restart Claude Code, then to ask for a forecast. In the new session, call `get_diagnostics` and confirm that `ready` is true.

Suggest one request to try: "Forecast the daily npm downloads of vite for the next 7 days."

## Upgrade

The user runs these two commands, then restarts Claude Code:

```sh
uv tool install --python 3.12 --upgrade --refresh "forecast-anything[mcp]"
```

```sh
~/.local/bin/forecast-anything setup --client claude-code --prepare-model
```

## Remove

Uninstalling this plugin leaves the program, its service and the MCP server in place. When the user wants to remove them, they run these three commands in this order. Past forecasts stay in the workspace folder, and the user decides whether to delete it. If setup had to choose another server name, `claude mcp list` shows it.

```sh
claude mcp remove forecast-anything --scope user
```

```sh
~/.local/bin/forecast-anything service remove --config <config path>
```

```sh
uv tool uninstall forecast-anything
```

The config path is `~/Library/Application Support/Forecast Anything/config.json` on macOS and `~/.local/share/forecast-anything/config.json` on Linux. The first one contains spaces, so it needs quotes and `$HOME` instead of `~`.
