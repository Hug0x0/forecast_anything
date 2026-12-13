#!/bin/sh
# Start the installed forecast-anything MCP adapter at the default workspace.
#
# The adapter applies the workspace token and API URL only when it gets
# --config, so this launcher always passes it. The paths match default_workspace()
# in src/forecast_anything/setup_local.py, and the command is the one that
# `uv tool install --python 3.12 "forecast-anything[mcp]"` puts in ~/.local/bin.
set -eu

case "$(uname -s)" in
  Darwin)
    config="$HOME/Library/Application Support/Forecast Anything/config.json"
    ;;
  *)
    config="${XDG_DATA_HOME:-$HOME/.local/share}/forecast-anything/config.json"
    ;;
esac

server="$HOME/.local/bin/forecast-anything"
if [ ! -x "$server" ]; then
  server="$(command -v forecast-anything || true)"
fi
if [ -z "$server" ]; then
  echo 'forecast-anything is not installed. Run /forecast-anything:setup in Claude Code, or: uv tool install --python 3.12 "forecast-anything[mcp]"' >&2
  exit 1
fi
if [ ! -f "$config" ]; then
  echo 'The forecast-anything workspace is not set up. Run /forecast-anything:setup in Claude Code, or: forecast-anything setup --client none --prepare-model' >&2
  exit 1
fi

exec "$server" mcp --config "$config"
