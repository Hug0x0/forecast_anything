"""Admissible primary models: any catalog model may be primary; baselines and unknown models may not."""

import pytest

from forecast_anything.contracts import DomainError, GraphSpec, Node
from forecast_anything.forecast_policy import (
    admissible_models,
    ensure_models_ready,
    model_readiness,
    primary_models,
    validate_primary_provider,
    validate_selection,
)
from forecast_anything.providers.models import primary_provider_ids
from forecast_anything.runtime import Runtime


def graph(primary="chronos_3_small", *, baseline=True):
    nodes = [
        Node(node_id="source", kind="source", inputs=(), config={}),
        Node(
            node_id="forecast",
            kind="forecast",
            inputs=("source",),
            config={"provider": primary},
        ),
    ]
    if baseline:
        nodes.append(
            Node(
                node_id="reference",
                kind="forecast",
                inputs=("source",),
                config={"provider": "seasonal_naive"},
            )
        )
    nodes.append(
        Node(node_id="question", kind="transform", inputs=("forecast",), config={})
    )
    return GraphSpec(graph_id="admissible", version=1, nodes=tuple(nodes))


class Model:
    """A model double with a readiness report; capabilities are not needed here."""

    def __init__(self, ready: bool):
        self.ready = ready

    def check_model(self):
        return {
            "cached": self.ready,
            "ready": self.ready,
            "status": "loaded" if self.ready else "weights_missing",
            "prepare_command": "forecast-anything model prepare chronos_3_small",
        }


def admissible_set():
    return primary_provider_ids()


def test_default_admissible_set_is_only_the_required_provider():
    assert admissible_models("timestral") == frozenset({"timestral"})
    assert admissible_models(None) == frozenset()


def test_catalog_model_is_admissible_as_primary():
    resolved = validate_primary_provider(
        graph("chronos_3_small"), "timestral", admissible=admissible_set()
    )
    assert resolved == "question"


def test_seasonal_baseline_cannot_be_primary():
    with pytest.raises(DomainError, match="required_forecast_provider"):
        validate_primary_provider(
            graph("seasonal_naive"), "timestral", admissible=admissible_set()
        )


def test_unknown_model_cannot_be_primary():
    with pytest.raises(DomainError, match="required_forecast_provider"):
        validate_primary_provider(
            graph("made_up_model"), "timestral", admissible=admissible_set()
        )


def test_error_details_list_the_admissible_models():
    with pytest.raises(DomainError) as error:
        validate_primary_provider(
            graph("seasonal_naive"), "timestral", admissible=admissible_set()
        )
    assert "chronos_3_small" in error.value.details["admissible"]


def test_primary_models_are_those_that_feed_the_output():
    # The baseline reference is not an ancestor of the primary output.
    assert primary_models(graph("chronos_3_small"), "question") == frozenset(
        {"chronos_3_small"}
    )
    assert primary_models(graph("chronos_3_small"), None) == frozenset()


def test_model_not_prepared_names_the_model_and_the_command():
    providers = {"chronos_3_small": Model(ready=False)}
    runtime = Runtime(None, providers, {}, lambda: None, required_provider="timestral")
    with pytest.raises(DomainError) as error:
        ensure_models_ready(runtime, {"chronos_3_small"})
    assert error.value.code == "model_not_prepared"
    assert error.value.details["provider"] == "chronos_3_small"
    assert "model prepare chronos_3_small" in error.value.details["prepare_command"]


def test_ready_model_passes_and_statistical_providers_are_not_checked():
    providers = {"chronos_3_small": Model(ready=True), "ets": object()}
    runtime = Runtime(
        None, providers, {}, lambda: None, required_provider="chronos_3_small"
    )
    ensure_models_ready(runtime, {"chronos_3_small", "ets"})


def test_selection_accepts_admissible_model_and_rejects_others():
    providers = {"chronos_3_small": Model(ready=True), "seasonal_naive": object()}
    runtime = Runtime(
        None,
        providers,
        {},
        lambda: None,
        required_provider="chronos_3_small",
        primary_providers=admissible_set(),
    )

    class Selection:
        def __init__(self, provider):
            self.provider = provider

    validate_selection(runtime, Selection("timestral"))  # admissible, not prepared
    with pytest.raises(DomainError) as error:
        validate_selection(runtime, Selection("seasonal_naive"))
    assert error.value.code == "required_forecast_provider"


def test_the_default_follows_the_required_provider_without_an_explicit_set():
    runtime = Runtime(None, {}, {}, lambda: None, required_provider="timestral")
    assert runtime.primary_providers == frozenset({"timestral"})
    runtime.required_provider = "chronos_3_small"
    assert runtime.primary_providers == frozenset({"chronos_3_small"})


def test_model_readiness_reports_the_default_only():
    providers = {"chronos_3_small": Model(ready=True)}
    runtime = Runtime(
        None, providers, {}, lambda: None, required_provider="chronos_3_small"
    )
    assert model_readiness(runtime)["ready"] is True
