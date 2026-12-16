"""Local CSV-to-ledger CLI; stdout is a RunRecord, stderr structured errors."""

import json
import os
import signal
import socket
import sqlite3
import sys
import time
from contextlib import nullcontext
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

from pydantic import ValidationError

from .cli_arguments import build_parser
from .connectors.csv import load_csv
from .contracts import DomainError, GraphSpec
from .graph import SourceConfig, parse_node_config
from .model_commands import _forecast_model, verify_default_model
from .providers.configuration import (
    MODELS,
    TIMESTRAL_CHECKPOINT,
    TIMESTRAL_MODELS,
    configured_providers,
    primary_provider_ids,
)
from .providers.models import LEGACY_MODEL, NEW_WORKSPACE_MODEL
from .runtime import Runtime
from .store import Ledger
from .temporal import freeze


def _stop_continuous_worker(signum, frame):
    raise KeyboardInterrupt


def _forecast_ledger(path, providers, required_provider=LEGACY_MODEL):
    ledger = Ledger(path)
    provider = providers.get("timestral")
    # Only the legacy Timestral default binds a checkpoint; catalog IDs carry their own.
    if provider is not None and required_provider == LEGACY_MODEL:
        ledger.bind_forecast_checkpoint(provider.checkpoint)
    return ledger


def _run(args):
    origin = datetime.fromisoformat(args.as_of)
    if origin.tzinfo is None or origin.utcoffset() is None:
        raise DomainError("naive_timestamp", {"field": "as_of"})
    origin = origin.astimezone(UTC)
    spec = GraphSpec.model_validate_json(args.graph.read_text(encoding="utf-8"))
    sources = [parse_node_config(node) for node in spec.nodes if node.kind == "source"]
    # A single --data file has no source discriminator. Require one unambiguous
    # declared binding rather than silently assigning a file to several sources.
    if len(sources) != 1 or not isinstance(sources[0], SourceConfig):
        raise DomainError(
            "ambiguous_csv_binding",
            {"reason": "--data requires exactly one source node"},
        )
    snapshot = freeze(load_csv(args.data), origin)
    snapshots = {sources[0].source_id: snapshot}
    content = {
        "graph": spec.model_dump(mode="json"),
        "as_of": origin.isoformat(),
        "snapshots": {
            name: value.model_dump(mode="json") for name, value in snapshots.items()
        },
    }
    if args.primary_node_id is not None:
        content["primary_node_id"] = args.primary_node_id
    providers = configured_providers()
    provider = providers.get("timestral")
    if provider is not None and provider.checkpoint != TIMESTRAL_CHECKPOINT:
        content["provider_revision"] = provider.capabilities().provider_revision
    # Newer models are pinned by revision in the key; Timestral keeps its key unchanged.
    new_models = sorted(
        name
        for name in (
            _forecast_model(node) for node in spec.nodes if node.kind == "forecast"
        )
        if name in MODELS and MODELS[name].family != "timestral"
    )
    if new_models:
        content["model_revisions"] = {
            name: providers[name].capabilities().provider_revision
            for name in new_models
        }
    key = sha256(
        json.dumps(
            content, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
    ).hexdigest()
    return Runtime(
        _forecast_ledger(args.db, providers),
        providers,
        {},
        lambda: datetime.now(UTC),
        required_provider="timestral",
        primary_providers=primary_provider_ids(),
    ).run(spec, snapshots, origin, key, primary_node_id=args.primary_node_id)


def _use_default_workspace() -> None:
    """Configure ``mcp`` without ``--config`` from the workspace that setup creates.

    An operator who configures the adapter through the environment keeps control.
    """
    from .setup_local import default_workspace
    from .workspace_config import apply_workspace, load_workspace

    if any(
        name in os.environ
        for name in (
            "FORECAST_ANYTHING_WORKSPACE_TOKEN",
            "FORECAST_ANYTHING_MCP_API_URL",
        )
    ):
        return
    config = default_workspace() / "config.json"
    if not config.exists():
        raise DomainError(
            "workspace_not_set_up",
            {
                "recovery": "Review the model licence, then run once: forecast-anything setup --client none --prepare-model. Reconnect this server afterwards. Use --config for a workspace in another folder."
            },
        )
    apply_workspace(load_workspace(config))


def main() -> int:  # noqa: C901 - predates the limit; split it when you change it
    args = build_parser(TIMESTRAL_MODELS).parse_args()
    if args.command == "demo":
        from .demo import run_demo

        return run_demo(args)
    if args.command in {"setup", "service", "doctor"}:
        from .diagnostics import diagnose_workspace
        from .setup_local import default_workspace, setup, user_service
        from .workspace_config import load_workspace

        try:
            executable = Path(sys.argv[0]).resolve()
            if args.command in {"setup", "service"} and (
                executable.name != "forecast-anything"
                or not os.access(executable, os.X_OK)
            ):
                raise DomainError(
                    "installed_entrypoint_required",
                    {
                        "recovery": "Run the installed forecast-anything executable from its environment bin directory."
                    },
                )
            if args.command == "setup":
                result = setup(
                    args.workspace or default_workspace(),
                    args.csv_root,
                    args.port,
                    args.client_bin,
                    args.mcp_name,
                    args.prepare_model,
                    executable,
                    timestral_model=args.timestral_model,
                    model=args.model,
                    client=args.client,
                )
            elif args.command == "service":
                result = user_service(args.config, executable).run(args.action)
            else:
                result = diagnose_workspace(load_workspace(args.config))
        except DomainError as error:
            print(error.model_dump_json(), file=sys.stderr)
            return 2
        except (OSError, ValueError, sqlite3.Error):
            print(
                json.dumps(
                    {
                        "code": "local_configuration_error",
                        "details": {
                            "recovery": "Check that the workspace config is valid and the workspace and service directories are accessible."
                        },
                    }
                ),
                file=sys.stderr,
            )
            return 2
        print(json.dumps(result))
        if args.command == "setup":
            registered = result["mcp"]["registration"] in {
                "added",
                "existing",
                "printed",
            }
            return 0 if result["ready"] and registered else 1
        if args.command == "doctor" or args.action == "status":
            return 0 if result["ready"] else 1
        return 0
    if args.command == "permissions":
        from .workspace_config import manage_source_permissions

        try:
            result = manage_source_permissions(
                args.config, args.permission_action, getattr(args, "source_id", None)
            )
        except (OSError, ValueError) as error:
            print(
                json.dumps(
                    {"code": "permission_error", "details": {"message": str(error)}}
                ),
                file=sys.stderr,
            )
            return 2
        print(json.dumps(result))
        return 0
    if args.command in {"init", "status", "up", "mcp"}:
        from .workspace_config import apply_workspace, create_workspace, load_workspace

        try:
            if args.command == "init":
                path = create_workspace(
                    args.workspace,
                    args.csv_root,
                    args.port,
                    timestral_model=args.timestral_model,
                    model=args.model
                    or (None if args.timestral_model else NEW_WORKSPACE_MODEL),
                )
                print(json.dumps({"config": str(path)}))
                return 0
            if getattr(args, "config", None):
                config = load_workspace(args.config)
                apply_workspace(config)
            if args.command == "status":
                from .workspace_config import check_api

                result = check_api(config)
                print(json.dumps(result))
                return (
                    0
                    if result["api"] == "available" and result["worker"] == "running"
                    else 1
                )
            if args.command == "up" and args.config:
                if args.port is not None:
                    raise ValueError("--port cannot be used with --config")
                args.db, args.port = Path(config["db"]), config["port"]
        except FileExistsError:
            print(
                "Workspace config already exists; it was not changed.", file=sys.stderr
            )
            return 2
        except DomainError as error:
            print(error.model_dump_json(), file=sys.stderr)
            return 2
        except (OSError, ValueError, sqlite3.Error) as error:
            print(f"Workspace configuration error: {error}", file=sys.stderr)
            return 2
    if args.command == "up":
        from .local_services import run_services

        try:
            return run_services(
                args.db,
                "127.0.0.1",
                args.port if args.port is not None else 8000,
                verify_model=args.verify_model,
            )
        except DomainError as error:
            print(error.model_dump_json(), file=sys.stderr)
            return 2
        except (OSError, sqlite3.Error) as error:
            print(
                json.dumps({"code": "input_error", "details": {"message": str(error)}}),
                file=sys.stderr,
            )
            return 2
    if args.command == "mcp":
        try:
            from .mcp_adapter.server import run_stdio
        except ImportError:
            print(
                "Install forecast-anything[mcp] to use the MCP stdio server.",
                file=sys.stderr,
            )
            return 2
        if args.config is None:
            try:
                _use_default_workspace()
            except DomainError as error:
                print(error.model_dump_json(), file=sys.stderr)
                return 2
            except (OSError, ValueError) as error:
                print(f"Workspace configuration error: {error}", file=sys.stderr)
                return 2
        if args.profile:
            os.environ["FORECAST_ANYTHING_MCP_PROFILE"] = args.profile
        return run_stdio()
    try:
        if args.command == "model":
            from .model_commands import run_command

            return run_command(args)
        if args.command in {"serve", "worker"}:
            from .local_services import worker_lock
            from .operators import register_builtin_operators

            ownership = (
                worker_lock(args.db) if args.command == "worker" else nullcontext()
            )
            with ownership:
                providers = configured_providers()
                from .workspace_config import default_model_from_environment

                default_model = default_model_from_environment()
                ledger = _forecast_ledger(args.db, providers, default_model)
                runtime = Runtime(
                    ledger,
                    providers,
                    register_builtin_operators(),
                    lambda: datetime.now(UTC),
                    required_provider=default_model,
                    primary_providers=primary_provider_ids(),
                )
                if args.command == "serve":
                    import uvicorn

                    from .api.app import create_app

                    app = create_app(
                        ledger,
                        runtime,
                        os.environ.get("FORECAST_ANYTHING_WORKSPACE_TOKEN", ""),
                        agent_token=os.environ.get(
                            "FORECAST_ANYTHING_AGENT_CORE_TOKEN"
                        ),
                        expected_worker_id=os.environ.get(
                            "FORECAST_ANYTHING_SUPERVISOR_ID"
                        ),
                        supervisor_pid=int(
                            os.environ["FORECAST_ANYTHING_SUPERVISOR_PID"]
                        )
                        if "FORECAST_ANYTHING_SUPERVISOR_PID" in os.environ
                        else None,
                        console_origins=tuple(
                            origin.strip()
                            for origin in os.environ.get(
                                "FORECAST_ANYTHING_CONSOLE_ORIGINS", ""
                            ).split(",")
                            if origin.strip()
                        ),
                    )
                    if args.socket_fd is None:
                        uvicorn.run(
                            app, host=args.host, port=args.port, access_log=False
                        )
                    else:
                        with socket.socket(fileno=args.socket_fd) as listener:
                            uvicorn.Server(uvicorn.Config(app, access_log=False)).run(
                                sockets=[listener]
                            )
                    return 0
                from .discovery.agent_gateway import AgentGateway
                from .jobs import JobQueue
                from .worker import Worker

                if args.poll_seconds <= 0:
                    raise DomainError("invalid_poll_interval", {})
                agent_url = os.environ.get("FORECAST_ANYTHING_AGENT_URL")
                bridge_token = os.environ.get("FORECAST_ANYTHING_AGENT_BRIDGE_TOKEN")
                if bool(agent_url) != bool(bridge_token):
                    raise DomainError("agent_gateway_config_incomplete", {})
                gateway = (
                    AgentGateway(agent_url, token=bridge_token)
                    if agent_url and bridge_token
                    else None
                )
                worker = Worker(
                    runtime,
                    JobQueue(ledger),
                    discovery_gateway=gateway,
                    lease_seconds=args.lease_seconds,
                    execution_timeout_handler=lambda: os._exit(124),
                )
                if owner := os.environ.get("FORECAST_ANYTHING_SUPERVISOR_ID"):
                    worker.owner = owner
                if args.once:
                    if args.verify_model:
                        verify_default_model(runtime)
                    completed = worker.run_due(runtime.clock(), limit=args.limit)
                    print(json.dumps({"job_ids": completed}))
                    return 0
                from .forecast_policy import model_readiness

                previous_sigterm = signal.signal(
                    signal.SIGTERM, _stop_continuous_worker
                )
                try:
                    model_error = None
                    if args.verify_model:
                        try:
                            verify_default_model(runtime)
                        except DomainError as error:
                            model_error = error.code
                    with worker.liveness(
                        model_status=lambda: (
                            model_error or model_readiness(runtime)["status"]
                        )
                    ):
                        while True:
                            worker.run_due(runtime.clock(), limit=args.limit)
                            time.sleep(args.poll_seconds)
                finally:
                    signal.signal(signal.SIGTERM, previous_sigterm)
        record = (
            _run(args)
            if args.command == "run"
            else Ledger(args.db).get_run(args.run_id)
        )
        print(record.model_dump_json())
        return 0 if record.state == "completed" else 1
    except KeyboardInterrupt:
        return 0
    except DomainError as error:
        print(error.model_dump_json(), file=sys.stderr)
    except ValidationError as error:
        print(
            json.dumps(
                {
                    "code": "validation_error",
                    "details": {
                        "errors": error.errors(include_context=False, include_url=False)
                    },
                }
            ),
            file=sys.stderr,
        )
    except (OSError, ValueError, sqlite3.Error) as error:
        print(
            json.dumps({"code": "input_error", "details": {"message": str(error)}}),
            file=sys.stderr,
        )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
