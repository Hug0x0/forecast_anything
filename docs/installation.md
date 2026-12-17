# Local installation and maintenance

The guided route uses a login service (a macOS user LaunchAgent, or a systemd user unit on Linux), an installed wheel, a local SQLite workspace and a stdio MCP entry in your assistant. It needs Python 3.12+, uv and, for `--client codex` or `--client claude-code`, that client's CLI on PATH. The tested machines are Apple Silicon (LaunchAgent), the Ubuntu GitHub runner (systemd lifecycle, without model weights) and a clean Ubuntu 22.04 arm64 container (systemd, with the model). The foreground route uses POSIX process supervision. The acceptance run here used macOS. See [models](models.md) and the [model guide](implementation/timestral.md) for the separate weights licences and pins.

## Quick install

With [uv](https://docs.astral.sh/uv/) installed, from the folder that holds the wheel:

```sh
uv tool install --python 3.12 "forecast-anything[mcp]"
forecast-anything setup --client claude-desktop --prepare-model
```

`--python 3.12` makes uv download that Python if your machine lacks it. Without it, uv can pick an older system Python, such as the 3.9 that comes with Apple's command line tools, and stop with "No solution found". `uv tool install` puts `forecast-anything` on your PATH in its own environment, with the MCP extra. The same install runs `forecast-anything demo` without an assistant or a workspace; it needs the pinned model prepared first (`forecast-anything model prepare`). See [Try it in one command](quickstart.md#try-it-in-one-command). The rest of this page is the reproducible route: checksums, the exact locked dependency set and a versioned environment.

### Upgrade

```sh
uv tool install --python 3.12 --upgrade --refresh "forecast-anything[mcp]"
forecast-anything setup --client claude-desktop --prepare-model
```

Then quit and reopen the client. Upgrading replaces the tool's environment, which removes the separately installed model code (Chronos, TimesFM and Timestral); `--prepare-model` reinstalls the workspace model's code and reuses the cached weights, and `forecast-anything model list` shows which other models need preparing again. `setup` restarts a service that is still running the previous version. Until it does, MCP tools stop with `service_outdated` and name the restart command.

### Run without a login service

To try it without installing a service, create a workspace and run it in the foreground. The CSV folder must exist first:

```sh
mkdir -p "$HOME/forecast-data"
forecast-anything init --workspace "$HOME/forecast-workspace" --csv-root "$HOME/forecast-data" --port 8000
forecast-anything model prepare --config "$HOME/forecast-workspace/config.json"
forecast-anything up --config "$HOME/forecast-workspace/config.json" --verify-model
```

`up` keeps the API and worker running until you stop it. Register the stdio server with your assistant yourself, for example in Claude Desktop's `claude_desktop_config.json` (use absolute paths; `which forecast-anything` gives the command):

```json
{"mcpServers": {"forecast-anything": {"command": "/absolute/path/to/forecast-anything", "args": ["mcp", "--config", "/absolute/path/to/forecast-workspace/config.json"]}}}
```

Put your CSV or Excel files in the folder you passed to `--csv-root`. The assistant sees that folder and the files in it through `get_diagnostics`, shown as `~/...` so your account name is not sent to the model.

## Install as a Claude Desktop extension

The `.mcpb` file from each GitHub release is a Claude Desktop extension. Claude Desktop lists it under extensions, not under "Local dev". It contains no Python code and no model weights. It starts the `forecast-anything` command you install with uv, and that command connects to the background service that `setup` installs. The extension is for macOS, where the default workspace path below applies.

1. Install the command and the service once:

   ```sh
   uv tool install --python 3.12 "forecast-anything[mcp]"
   forecast-anything setup --client none --prepare-model
   ```

   `--client none` writes nothing to Claude Desktop's configuration. The setup report it prints includes a generic MCP snippet.

2. Open `forecast-anything-<version>.mcpb` from the release page and confirm it. The extension starts `~/.local/bin/forecast-anything`, where `uv tool install` puts the command, with the workspace `setup` creates by default, `~/Library/Application Support/Forecast Anything/config.json`. Claude Desktop does not read your shell PATH, so these paths are fixed. If you installed the command elsewhere or passed `--workspace` to `setup`, use `setup --client claude-desktop` instead of the extension.

3. If you earlier registered Forecast Anything with `setup --client claude-desktop`, remove that entry before using the extension. That command writes a `forecast-anything` entry into `claude_desktop_config.json`, and `--client none` does not. With both present, Claude Desktop runs two servers. Delete the `forecast-anything` key under `mcpServers` in that file and restart Claude Desktop. `setup` writes that file only when it is run with `--client claude-desktop`.

After you upgrade `forecast-anything`, open the new `.mcpb` from the matching release as well. Its tool list follows the release it came from.

## Install as a Claude Code plugin

The Claude Code plugin gives Claude Code the `forecast-anything` MCP server and two skills: one teaches the forecasting steps and the rules for reporting results, the other sets the program up. It contains no Python code and no model weights, and it never installs anything by itself. It starts the `forecast-anything` command that uv installs, and its setup skill installs that command with your approval.

1. In Claude Code, add this repository as a marketplace and install the plugin:

   ```text
   /plugin marketplace add francescogabrieli/forecast_anything
   /plugin install forecast-anything@forecast-anything
   ```

   Claude Code 2.1.275 or later can do both in one step: `/plugin install forecast-anything --marketplace francescogabrieli/forecast_anything`.

2. Run `/forecast-anything:setup`, or ask for a forecast. Claude checks for uv, git, the command and the workspace. It tells you what setup installs, including the separate weights license, and waits for your yes. Then it runs the two commands below, each with your approval. You can also run them yourself in a terminal:

   ```sh
   uv tool install --python 3.12 "forecast-anything[mcp]"
   forecast-anything setup --client none --prepare-model
   ```

3. Run `/mcp`, choose `forecast-anything` and then **Reconnect**. The server cannot start before setup, so Claude Code shows it as failed until then. A restart alone is not enough: Claude Code remembers the failed connection for about 15 minutes.

The plugin's launcher starts `forecast-anything mcp --config` with the default workspace config: `~/Library/Application Support/Forecast Anything/config.json` on macOS and `~/.local/share/forecast-anything/config.json` on Linux. It runs `~/.local/bin/forecast-anything`, where uv puts the command, or the `forecast-anything` on your PATH if that file is missing.

Do not also run `setup --client claude-code`. That command registers the same server with `claude mcp add-json --scope user`, so using both creates two `forecast-anything` entries and two servers. Choose one route. To remove the user-scope entry, run `claude mcp list` to find its name, then `claude mcp remove <name> --scope user`.

After you upgrade the command, run `/plugin marketplace update forecast-anything` in Claude Code and update the plugin on the **Installed** tab of `/plugin`. Plugins from a marketplace that is not Anthropic's official one do not update automatically unless you turn auto-update on.

## Install the local artifact

Obtain the wheel, source archive, `uv.lock`, `requirements-mcp.txt` and `SHA256SUMS` from the same reviewed build. Run the following from a directory holding those files. Use a new, stable environment path for each version and keep it available to launchd and Codex.

```sh
shasum -a 256 -c SHA256SUMS
runtime="$HOME/Library/Application Support/Forecast Anything/runtimes/0.6.0"
uv venv --python 3.14 "$runtime"
uv pip sync --python "$runtime/bin/python" requirements-mcp.txt
uv pip install --no-deps --python "$runtime/bin/python" forecast_anything-0.6.0-py3-none-any.whl
forecast_cli="$runtime/bin/forecast-anything"
```

Build locally from the reviewed source with `uv build --out-dir dist` and `uv export --locked --no-dev --extra mcp --no-emit-project --format requirements-txt --output-file dist/requirements-mcp.txt`. Copy the reviewed `uv.lock` to `dist/uv.lock`, then run `(cd dist && shasum -a 256 *.whl *.tar.gz uv.lock requirements-mcp.txt > SHA256SUMS)`. The source archive excludes local environments, frontend dependencies and test outputs. The wheel installs the runtime and MCP uses the exported locked dependency set. Model code is provisioned separately by `forecast-anything model prepare` or `setup --prepare-model`. A console build is a separate optional path.

## Set up the workspace and Codex

After reviewing the weights license, run this in Terminal as the logged-in desktop user:

```sh
workspace="$HOME/Library/Application Support/Forecast Anything/workspace"
"$forecast_cli" setup --workspace "$workspace" --prepare-model
workspace_config="$workspace/config.json"
"$forecast_cli" doctor --config "$workspace_config"
```

`setup` creates a private configuration and a `sources` folder on the first run. It loads the workspace's pinned model (Chronos-3 Small for a new workspace), installs and starts a user service, then registers its stdio server with `codex mcp add`. It prints the server name and confirms authenticated API access, a current worker heartbeat and a model loaded in that worker. On retry, it reuses the workspace config and an identical Codex registration. `--prepare-model` explicitly allows installing the pinned inference package and downloading missing weights. Omit it to require a usable cache. The worker uses its prepared cache offline.

A new workspace uses port 8000, or the next free one if another program holds it. Set `--port` to choose it yourself. If a workspace already exists, setup keeps its stored port, source grants and token. Rerun setup with `--port` to move a workspace that is not running; stop the service first if it is. `--csv-root` accepts an existing directory. Keep `config.json` private. The plist and the assistant entry contain the path to the config, and the credentials remain in that file.

### Choose your assistant

`--client` selects where setup registers the stdio server. The default is `codex` for compatibility.

| `--client` | What setup does | Check it |
| --- | --- | --- |
| `codex` | Runs `codex mcp add` | `codex mcp list` |
| `claude-code` | Runs `claude mcp add-json --scope user`; reads `~/.claude.json` only to detect an existing entry | `claude mcp list` |
| `claude-desktop` | Adds an entry under `mcpServers` in `~/Library/Application Support/Claude/claude_desktop_config.json`, preserving every other setting | Restart Claude Desktop |
| `none` | Registers nothing and prints a generic `mcpServers` entry in the `mcp.config` field of the report | Paste it into any client that accepts that shape |

`--client-bin` points to the client CLI when it is not on PATH (`--codex-bin` remains an alias). The default server name is `forecast-anything`. A workspace already registered under the older name derived from its config path (`forecast-anything-<id>`) keeps that name, and a second workspace gets the derived name when another entry already holds the plain one. `--mcp-name` chooses another (`--codex-name` remains an alias). Setup never replaces a different entry with the same name: it stops with `mcp_entry_conflict` and leaves the client configuration untouched. Rerunning setup with the same workspace reports `existing`. [OpenAI MCP configuration](https://learn.chatgpt.com/docs/extend/mcp?surface=cli)

In Codex Desktop, open the MCP settings and confirm the returned name is enabled. Restart the app if it was already running when you registered the entry. Ask it to call `get_diagnostics` on that named MCP server. A ready response means the adapter can reach the local API with its workspace credentials and the worker has loaded the workspace's default model. The [assistant workflow](implementation/mcp.md) shows how to map an authorized CSV and submit a forecast.

## Connect other assistants

Every snippet below starts the same local stdio server, `forecast-anything mcp --config <workspace config.json>`. Each one needs the background service that `setup --client none --prepare-model` installs, so run that first. It registers nothing with any client.

Use absolute paths, because GUI apps do not read your shell PATH. The examples use the macOS defaults: the command that `uv tool install` puts in `~/.local/bin` (check with `which forecast-anything`), and the workspace config `~/Library/Application Support/Forecast Anything/config.json`. On Linux the default config is `~/.local/share/forecast-anything/config.json`. Replace `/Users/you` with your home folder.

The status line under each heading records the last live check. Snippets marked "documented, not tested" were not run on the date given; see the [compatibility matrix](capabilities.md).

### Codex

Status on 2026-12-08: tested live with codex-cli 0.167.0.

`setup --client codex` runs the registration below for you. To add the entry by hand, run this and then check it with `codex mcp list`:

```sh
codex mcp add forecast-anything -- /Users/you/.local/bin/forecast-anything mcp --config "/Users/you/Library/Application Support/Forecast Anything/config.json"
```

The same entry in `~/.codex/config.toml`:

```toml
[mcp_servers.forecast-anything]
command = "/Users/you/.local/bin/forecast-anything"
args = ["mcp", "--config", "/Users/you/Library/Application Support/Forecast Anything/config.json"]
```

Codex is also the OpenAI route for a local server. See [ChatGPT](#chatgpt) below.

### Claude Code

Status on 2026-12-08: tested live with Claude Code 2.1.332, without the plugin.

For the plugin route, follow [Install as a Claude Code plugin](#install-as-a-claude-code-plugin). Use one route or the other, not both. For the CLI route, add the server at user scope:

```sh
claude mcp add --scope user forecast-anything -- /Users/you/.local/bin/forecast-anything mcp --config "/Users/you/Library/Application Support/Forecast Anything/config.json"
claude mcp list
```

`setup --client claude-code` runs the same registration.

### Gemini CLI

Status on 2026-12-08: not passed. Google retired the Gemini CLI for Google AI Pro and Ultra subscribers and for free Gemini Code Assist users on June 18, 2026. It still works with paid Gemini API keys. Google's successor is Antigravity CLI, and this snippet has not been checked against it. The announcement is in the [Google Developers Blog](https://developers.googleblog.com/an-important-update-transitioning-gemini-cli-to-antigravity-cli/).

Documented, not tested. Put this in `~/.gemini/settings.json`, or in `.gemini/settings.json` for one project:

```json
{
  "mcpServers": {
    "forecast-anything": {
      "command": "/Users/you/.local/bin/forecast-anything",
      "args": ["mcp", "--config", "/Users/you/Library/Application Support/Forecast Anything/config.json"]
    }
  }
}
```

### Cursor

Status on 2026-12-08: not tested. The installed `cursor-agent` was not signed in on this Mac.

Documented, not tested. Put this in `~/.cursor/mcp.json` for all projects, or in `.cursor/mcp.json` for one project.

```json
{
  "mcpServers": {
    "forecast-anything": {
      "command": "/Users/you/.local/bin/forecast-anything",
      "args": ["mcp", "--config", "/Users/you/Library/Application Support/Forecast Anything/config.json"]
    }
  }
}
```

### VS Code

Status on 2026-12-08: not tested.

Documented, not tested. Put this in `.vscode/mcp.json` at the workspace root. VS Code uses the top-level key `servers`, and each stdio entry needs `"type": "stdio"`. The [VS Code MCP configuration reference](https://code.visualstudio.com/docs/copilot/reference/mcp-configuration) also describes a workspace-root `.mcp.json` with a top-level `mcpServers` key for new Copilot setups. Use that shape if VS Code asks for it.

```json
{
  "servers": {
    "forecast-anything": {
      "type": "stdio",
      "command": "/Users/you/.local/bin/forecast-anything",
      "args": ["mcp", "--config", "/Users/you/Library/Application Support/Forecast Anything/config.json"]
    }
  }
}
```

### Windsurf

Status on 2026-12-08: not tested.

Documented, not tested. Windsurf's documentation is not consistent about which file Cascade reads. Open Cascade's MCP menu and choose **Open MCP config file** to confirm the path before you edit. The usual location is `~/.codeium/windsurf/mcp_config.json`:

```json
{
  "mcpServers": {
    "forecast-anything": {
      "command": "/Users/you/.local/bin/forecast-anything",
      "args": ["mcp", "--config", "/Users/you/Library/Application Support/Forecast Anything/config.json"]
    }
  }
}
```

### ChatGPT

The ChatGPT app, on desktop and on the web, does not connect to this local stdio server. OpenAI's help article on connectors and MCP says of local servers: "Not directly. ChatGPT connects to remote MCP servers." Its custom MCP setup asks for a public HTTPS endpoint. OpenAI's developer documentation also mentions a Secure MCP Tunnel that can reach a stdio server, but this project does not document or test that route. The help article is written for the web client. Its general statement about remote servers is the only source here for the desktop app. Source: [Developer mode, apps and full MCP connectors in ChatGPT](https://help.openai.com/en/articles/12584461-developer-mode-apps-and-full-mcp-connectors-in-chatgpt-beta).

For a local stdio server, use Codex, which is OpenAI's route, or one of the assistants above.

## Choose a model

New workspaces use Chronos-3 Small by default. Pass `--model` to `setup` or `init` to choose another default: `chronos_3_mini`, `timesfm_2_5` or `timestral`. TimesFM 3 cannot be a default, and its licence must be accepted with `model prepare timesfm_3 --accept-license timesfm-non-commercial-license-v1.0`. An existing workspace switches with `forecast-anything model use MODEL --config PATH` and a service restart. See [models](models.md). To use Timestral-123M, review the
[pinned weights terms](https://huggingface.co/mistralai/Timestral-123M/blob/5a147287addda85f6acd8da3fb8858fe9af7e8f7/LICENSE)
and create a workspace with its own directory and free port:

```sh
workspace="$HOME/Library/Application Support/Forecast Anything/workspace-123m"
"$forecast_cli" setup --workspace "$workspace" --port 8001 --timestral-model 123m --prepare-model
"$forecast_cli" model status --config "$workspace/config.json"
```

For foreground operation, pass `--timestral-model 123m` to `init`, then use
`model prepare --config PATH` and `up --config PATH --verify-model` with that
workspace's configuration. MCP `get_capabilities` reports the active checkpoint.
The guided setup reuses a workspace's saved choice. The ledger rejects a different checkpoint even when opened directly with `--db`. Use a new workspace when
choosing a different checkpoint so jobs, watches and evidence retain their
original model. Keep both workspaces on distinct ports if running them together.

Version 0.1.1 migrates an existing ledger to schema 14. Before upgrading a
workspace you may need to roll back, stop its service and back up the workspace
configuration and ledger together. Restore that backup when using an older
runtime that supports only schema 13.

## Operate the service

```sh
"$forecast_cli" service status --config "$workspace_config"
"$forecast_cli" service stop --config "$workspace_config"
"$forecast_cli" service start --config "$workspace_config"
"$forecast_cli" service restart --config "$workspace_config"
"$forecast_cli" service remove --config "$workspace_config"
```

`service install` writes the service definition in a disabled state until `start` enables it. `start` enables and bootstraps the job, and `restart` stops and starts it. Use `doctor` or `service status` to wait for readiness after starting. `stop` persists the disabled state across logins, then unloads the job. `remove` unloads and removes the managed plist. The configuration, sources and ledger remain available. To remove the assistant connection as a separate operation, use `codex mcp remove SERVER_NAME` and reopen Codex.

The enabled LaunchAgent is designed to run independently of Codex during the current macOS login session. It stops at logout. After a logout or reboot, macOS loads it when the same user next logs in. Availability before login is outside this mode. Keep the machine awake for scheduled work. [Apple launchd lifecycle](https://developer.apple.com/library/archive/documentation/MacOSX/Conceptual/BPSystemStartup/Chapters/CreatingLaunchdJobs.html)

The worker holds an OS lock keyed to the canonical ledger path, including one-shot execution. Use a local filesystem and one ledger path. A leftover `.worker.lock` file is normal; ownership is released by the OS when the process exits.

| Finding | Recovery |
| --- | --- |
| API unreachable | Run `service start` and check `runtime.stderr.log` beside the config. MCP `get_diagnostics` still returns a report while the API is stopped. The diagnostic probe authenticates with a signed challenge and does not send the bearer token. |
| Wrong process on port or `port_in_use` | Stop the process occupying that port, or choose another port for a new workspace. Retry setup with the existing workspace after freeing the configured port. |
| Invalid config or rejected authentication | Use the same private config for setup, service and Codex. Restore it from backup if malformed. Restart the MCP adapter after changes. |
| Worker stale or already running | Stop the other worker or supervisor for the same ledger. Start one service and check its logs. |
| Model missing, incompatible or unloadable | Run `model status --config PATH`. Reinstall the pinned dependencies if needed, run `model prepare --config PATH` with the intended cache, then restart the service. |
| Source permissions missing | Copy CSV or Excel files into an approved root. For a source already registered, use `permissions grant SOURCE_ID --config "$workspace_config"` and reopen the adapter. |
| Runtime version mismatch | Use the same installed wheel for the service and MCP. |
| `mcp_entry_conflict` | Review the existing entry in the named client or choose a different `--mcp-name`. Unrelated entries remain available. |

For an upgrade, stop the previous service and worker, make a private consistent SQLite backup, install the new wheel in a new runtime directory, and replace the managed plist and Codex registration deliberately. Migration 010 adds worker diagnostics. For rollback to an artifact that predates migration 010, stop the new service and restore the pre-upgrade backup before starting the older version. Never start a second supervisor against the same workspace.

### Linux

On Linux, `setup` and `service` manage a systemd user unit, `~/.config/systemd/user/forecast-anything-<id>.service`, that runs `forecast-anything up --config … --verify-model`. The default workspace is `~/.local/share/forecast-anything` (or `$XDG_DATA_HOME/forecast-anything`). The same commands apply: `service status|start|stop|restart|remove --config PATH`. Setup never replaces a different existing unit with the same name.

A user unit stops when your last session ends. To keep the workspace running for scheduled work after logout or a reboot, enable lingering once:

```sh
loginctl enable-linger "$USER"
```

Claude Desktop has no official Linux build; on Linux use `--client claude-code`, `--client codex`, or `--client none` and paste the printed entry into your client.

## Portable foreground mode

Use the installed CLI `init`, `model prepare --config PATH`, `up --verify-model`, and `doctor` commands. Supply the same private config to `up`, `doctor`, and `mcp`. The terminal remains responsible for the supervisor. For checkout development and the optional console, see the [quickstart](quickstart.md).
