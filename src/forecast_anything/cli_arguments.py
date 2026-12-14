"""Command and argument definitions for the local CLI."""

import argparse
from collections.abc import Collection
from pathlib import Path

from .mcp_clients import CLIENTS as MCP_CLIENTS
from .providers.models import MODELS, default_model_ids

DEFAULTABLE_MODELS = tuple(default_model_ids())

_OPEN_HELP = (
    "Open the receipt file in the default browser (the default is not to open it)"
)


def _demo_arguments(demo: argparse.ArgumentParser) -> None:
    """``demo`` with no source runs npm vite; ``--open`` works before or after a source."""
    demo.add_argument("--open", action="store_true", help=_OPEN_HELP)
    demo.add_argument(
        "--model",
        choices=tuple(MODELS),
        help="Forecasting model to use; default chronos_3_small when ready, else timestral",
    )
    demo.set_defaults(target=None)
    sources = demo.add_subparsers(dest="demo_source", metavar="{npm,pypi,wikipedia}")
    npm = sources.add_parser("npm", help="npm package downloads (default: vite)")
    npm.add_argument("target", nargs="?", default="vite", metavar="package")
    pypi = sources.add_parser("pypi", help="PyPI project downloads")
    pypi.add_argument("target", metavar="project")
    wikipedia = sources.add_parser("wikipedia", help="Wikipedia article pageviews")
    wikipedia.add_argument("target", metavar="language:Title")
    for source in (npm, pypi, wikipedia):
        # SUPPRESS keeps a flag given before the source from being reset here.
        source.add_argument(
            "--open", action="store_true", default=argparse.SUPPRESS, help=_OPEN_HELP
        )


def build_parser(timestral_models: Collection[str]) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="forecast-anything")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="Freeze CSV observations and emit a forecast")
    run.add_argument("graph", type=Path)
    run.add_argument("--data", type=Path, required=True)
    run.add_argument("--as-of", required=True, help="ISO 8601 origin with timezone")
    run.add_argument("--db", type=Path, required=True)
    run.add_argument(
        "--primary-node-id", help="Primary terminal output for a raw graph"
    )
    demo = commands.add_parser(
        "demo",
        help="Backtest a public series in one command, with no workspace or assistant",
    )
    _demo_arguments(demo)
    model = commands.add_parser(
        "model", help="List, check, prepare or choose the local forecasting models"
    )
    model_actions = model.add_subparsers(dest="model_action", required=True)
    model_list = model_actions.add_parser(
        "list", help="List models, readiness and licences"
    )
    model_list.add_argument("--config", type=Path)
    model_list.add_argument("--json", action="store_true")
    model_status = model_actions.add_parser(
        "status", help="Inspect dependency provenance and local cache without loading"
    )
    model_prepare = model_actions.add_parser(
        "prepare",
        help="Install pinned model code and download weights if needed; review the licence first",
    )
    model_prepare.add_argument(
        "--accept-license",
        metavar="LICENSE_ID",
        help="Record your acceptance of a licence that must be accepted (for TimesFM 3)",
    )
    for action in (model_status, model_prepare):
        action.add_argument("model", nargs="?", choices=tuple(MODELS))
        action.add_argument("--json", action="store_true")
        target_model = action.add_mutually_exclusive_group()
        target_model.add_argument("--config", type=Path)
        target_model.add_argument("--timestral-model", choices=timestral_models)
    model_use = model_actions.add_parser(
        "use",
        help="Make a prepared model the workspace default; restart the service afterwards",
    )
    model_use.add_argument("model", choices=tuple(MODELS))
    model_use.add_argument("--config", type=Path, required=True)
    show = commands.add_parser("show", help="Read a stored immutable emission")
    show.add_argument("run_id")
    show.add_argument("--db", type=Path, required=True)
    serve = commands.add_parser("serve", help="Serve the authenticated local API")
    serve.add_argument("--db", type=Path, required=True)
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--socket-fd", type=int, help=argparse.SUPPRESS)
    worker = commands.add_parser("worker", help="Process the shared durable queue")
    worker.add_argument("--db", type=Path, required=True)
    worker.add_argument("--once", action="store_true")
    worker.add_argument("--verify-model", action="store_true")
    worker.add_argument("--limit", type=int, default=10)
    worker.add_argument("--poll-seconds", type=float, default=1)
    worker.add_argument("--lease-seconds", type=int, default=60)
    init = commands.add_parser("init", help="Create a private local workspace")
    init.add_argument("--workspace", type=Path, required=True)
    init.add_argument("--csv-root", type=Path, required=True)
    init.add_argument("--port", type=int, default=8000)
    init_model = init.add_mutually_exclusive_group()
    init_model.add_argument("--timestral-model", choices=timestral_models)
    init_model.add_argument("--model", choices=DEFAULTABLE_MODELS)
    up = commands.add_parser("up", help="Run the local API and worker together")
    target = up.add_mutually_exclusive_group(required=True)
    target.add_argument("--db", type=Path)
    target.add_argument("--config", type=Path)
    up.add_argument("--port", type=int)
    up.add_argument(
        "--verify-model",
        action="store_true",
        help="Load the prepared default model in the worker at startup",
    )
    setup = commands.add_parser(
        "setup",
        help="Set up a login service (macOS LaunchAgent or systemd user unit) and register its MCP server with an assistant",
    )
    setup.add_argument(
        "--workspace",
        type=Path,
        default=None,
        help="Workspace folder (default: ~/Library/Application Support/Forecast Anything on macOS, ~/.local/share/forecast-anything on Linux)",
    )
    setup.add_argument("--csv-root", type=Path)
    setup.add_argument("--port", type=int)
    setup.add_argument(
        "--client",
        choices=MCP_CLIENTS,
        default="codex",
        help="Assistant to register with; 'none' prints a generic mcpServers entry",
    )
    setup.add_argument("--client-bin", "--codex-bin", dest="client_bin")
    setup.add_argument("--mcp-name", "--codex-name", dest="mcp_name")
    setup_model = setup.add_mutually_exclusive_group()
    setup_model.add_argument("--timestral-model", choices=timestral_models)
    setup_model.add_argument(
        "--model",
        choices=DEFAULTABLE_MODELS,
        help="Default forecasting model for a new workspace (default: chronos_3_small)",
    )
    setup.add_argument(
        "--prepare-model",
        action="store_true",
        help="Explicitly allow downloading pinned model weights after reviewing the model licence",
    )
    service = commands.add_parser(
        "service", help="Manage the login service (LaunchAgent or systemd user unit)"
    )
    service.add_argument(
        "action", choices=("install", "start", "status", "stop", "restart", "remove")
    )
    service.add_argument("--config", type=Path, required=True)
    doctor = commands.add_parser(
        "doctor", help="Diagnose the local workspace and suggest recovery"
    )
    doctor.add_argument("--config", type=Path, required=True)
    status = commands.add_parser(
        "status", help="Check the configured local API and worker"
    )
    status.add_argument("--config", type=Path, required=True)
    mcp = commands.add_parser("mcp", help="Serve optional MCP tools over stdio")
    mcp.add_argument(
        "--config",
        type=Path,
        help="Workspace config (default: the workspace setup creates, unless FORECAST_ANYTHING_* variables configure the adapter)",
    )
    mcp.add_argument(
        "--profile",
        choices=("essential", "full"),
        help="Tools to expose: essential (default, the core journey) or full",
    )
    permissions = commands.add_parser(
        "permissions", help="Manage persistent MCP source permissions"
    )
    permission_actions = permissions.add_subparsers(
        dest="permission_action", required=True
    )
    permission_list = permission_actions.add_parser("list", help="List source grants")
    permission_list.add_argument("--config", type=Path, required=True)
    permission_grant = permission_actions.add_parser("grant", help="Grant a source ID")
    permission_grant.add_argument("source_id")
    permission_grant.add_argument("--config", type=Path, required=True)
    permission_revoke = permission_actions.add_parser(
        "revoke", help="Revoke a source ID"
    )
    permission_revoke.add_argument("source_id")
    permission_revoke.add_argument("--config", type=Path, required=True)
    return parser
