"""Tool discovery order and dispatch registration."""

from __future__ import annotations

from dataclasses import replace

from . import (
    agent_descriptions,
    context_views,
    forecast_tools,
    operation_tools,
    question_tools,
    receipt_image,
    source_tools,
    watch_tools,
    workspace_tools,
)

_GROUPS = (
    context_views,
    receipt_image,
    workspace_tools,
    operation_tools,
    question_tools,
    source_tools,
    watch_tools,
    forecast_tools,
)
_DEFINITIONS = {
    tool.name: replace(
        tool,
        description=agent_descriptions.DESCRIPTIONS.get(tool.name, tool.description),
    )
    for group in _GROUPS
    for tool in group.TOOLS
}
DELEGATES = {tool.name: group.delegate for group in _GROUPS for tool in group.TOOLS}

# Discovery preserves the server's existing presentation order.
TOOLS = tuple(
    _DEFINITIONS[name]
    for name in (
        "open_context_view",
        "get_browser_link",
        "get_diagnostics",
        "get_capabilities",
        "create_operation",
        "update_operation",
        "list_operations",
        "get_operation",
        "submit_operation",
        "resume_operation",
        "create_question",
        "list_questions",
        "list_inbox_events",
        "list_source_subscriptions",
        "set_source_subscription",
        "create_webhook_subscription",
        "list_webhook_subscriptions",
        "update_webhook_subscription",
        "list_webhook_deliveries",
        "get_question",
        "update_question",
        "revise_question",
        "list_question_revisions",
        "get_question_revision",
        "link_question_reference",
        "list_question_references",
        "list_sources",
        "create_watch",
        "list_watches",
        "get_watch",
        "update_watch",
        "get_watch_history",
        "summarize_watch_change",
        "preview_csv_source",
        "confirm_csv_source",
        "register_csv_source",
        "preview_public_source",
        "register_public_source",
        "get_source_profile",
        "refresh_source",
        "get_job",
        "get_candidate",
        "submit_forecast",
        "submit_configured_forecast",
        "submit_backtest",
        "submit_model_comparison",
        "get_backtest",
        "get_model_comparison",
        "get_backtest_presentation",
        "summarize_backtest",
        "get_backtest_forecasts",
        "list_backtest_origins",
        "get_run",
        "get_forecast_presentation",
        "get_question_presentation",
        "get_graph",
        "get_snapshot",
        "summarize_snapshot",
        "list_snapshot_series",
        "list_run_evaluations",
        "get_evaluation",
        "submit_evaluation",
        "get_events",
        "save_receipt_image",
    )
)
CATALOG = {tool.name: tool for tool in TOOLS}

# The default profile covers the core journey: connect a CSV, forecast it,
# check the result later and compare against a baseline. Every definition is
# loaded into the assistant's context, so the full catalog is opt-in.
ESSENTIAL = (
    "get_diagnostics",
    "list_sources",
    "preview_csv_source",
    "confirm_csv_source",
    "preview_public_source",
    "register_public_source",
    "refresh_source",
    "get_job",
    "submit_configured_forecast",
    "get_forecast_presentation",
    "submit_evaluation",
    "list_run_evaluations",
    "submit_backtest",
    "summarize_backtest",
    "get_backtest_forecasts",
    "submit_model_comparison",
    "get_model_comparison",
    "open_context_view",
    "get_browser_link",
)
# App-only tools are listed in every profile so the MCP view can call them, but
# hosts hide them from the assistant. They are not part of any profile count.
APP_ONLY = frozenset(tool.name for tool in TOOLS if not tool.model_visible)
PROFILES = {
    "essential": tuple(
        tool for tool in TOOLS if tool.name in ESSENTIAL or tool.name in APP_ONLY
    ),
    "full": TOOLS,
}
