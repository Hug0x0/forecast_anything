---
name: setup
description: Install, set up, repair or upgrade the Forecast Anything program behind this plugin, with the user's approval. Use when the forecast-anything MCP server failed to connect (a failed status or CONNECTION_CLOSED usually means the program is not installed yet), when its tools are missing, or when the user has just installed the plugin.
---

# Set up Forecast Anything

The plugin holds no program and no model. It starts the `forecast-anything` command, which runs on this machine. Set that up once, in this order. Run nothing that installs or downloads before the user approves step 2.

## 1. Check what is already there

Run only these read-only checks:

- The system: `uname -s`. Forecast Anything supports macOS and Linux. On Windows, say that it is not supported yet and stop.
- uv: `command -v uv`.
- git: `git --version`. uv needs it to fetch the pinned model code.
- The command: `ls ~/.local/bin/forecast-anything`.
- The workspace: `ls "$HOME/Library/Application Support/Forecast Anything/config.json"` on macOS, or `ls "${XDG_DATA_HOME:-$HOME/.local/share}/forecast-anything/config.json"` on Linux.

If the command and the workspace are both there, do not install again. Run `forecast-anything doctor --config <that config path>`, report what it says, and follow its recovery steps.

If uv or git is missing, do not install it yourself. Point the user to https://docs.astral.sh/uv/getting-started/installation/ or to their system's git package, and continue when they have it.

## 2. Say what setup does, and ask

Tell the user all of this, then wait for a clear yes:

- It installs the `forecast-anything` package from PyPI in its own environment, with PyTorch. That takes about 700 MB on macOS and 900 MB on Linux.
- It downloads the Chronos-3 Small weights from Hugging Face (about 0.3 GB, Apache-2.0) and the pinned model code from PyPI, both at pinned revisions.
- The Chronos-3 Small weights are Apache-2.0. If you choose Timestral, its weights are Modified MIT: a company with more than USD 20 million in global consolidated monthly revenue needs a separate license from Mistral. The text is at https://huggingface.co/mistralai/Timestral-28M/blob/main/LICENSE.
- It adds a background service that starts at login and listens only on this machine, at 127.0.0.1, on port 8000 or the next free one.
- CSV files and forecasts are stored on this machine. The results that the tools return appear in this conversation, like any tool result.

If the user says no, stop. Nothing has changed.

## 3. Install

Run these two commands one at a time, and let the user approve each one. Both can take several minutes, so give them a long timeout.

```sh
uv tool install --python 3.12 "forecast-anything[mcp]"
```

```sh
~/.local/bin/forecast-anything setup --client none --prepare-model
```

Keep `--client none`: the plugin already registers the server, and another client option would add it twice.

Setup prints a JSON report. It worked when `ready` is true. Otherwise, report its `code` and its `recovery` text, and follow that text. If the port is taken, ask the user for a free one and run setup again with `--port`.

## 4. Connect

The server could not start before setup, so it needs a reconnect. Ask the user to run `/mcp`, choose `forecast-anything` and then **Reconnect**. Do not suggest a restart instead: Claude Code remembers the failed connection for about 15 minutes, across restarts too, and only **Reconnect** clears it. Then call `get_diagnostics` and confirm that `ready` is true.

Finish with one suggestion the user can try right away: "Forecast the daily npm downloads of vite for the next 7 days."

## Upgrade

Show the user these two commands and run them after they agree:

```sh
uv tool install --python 3.12 --upgrade --refresh "forecast-anything[mcp]"
```

```sh
~/.local/bin/forecast-anything setup --client none --prepare-model
```

## Remove

Only when the user asks. This stops and removes the background service, then the program. Past forecasts stay in the workspace folder, and the user decides whether to delete it.

```sh
~/.local/bin/forecast-anything service remove --config <config path>
```

```sh
uv tool uninstall forecast-anything
```
