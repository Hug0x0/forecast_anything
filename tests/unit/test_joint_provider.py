from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from forecast_anything.contracts import (
    DomainError,
    ForecastRequest,
    ForecastResult,
    Observation,
)
from forecast_anything.temporal import freeze
from forecast_anything.uncertainty.joint_provider import (
    apply_joint_paths,
    joint_summary_from_assumptions,
    parse_joint_options,
)

AS_OF = datetime(2026, 11, 1, tzinfo=UTC)
LEVEL_KEYS = [
    "0.01",
    "0.05",
    "0.1",
    "0.15",
    "0.2",
    "0.25",
    "0.3",
    "0.35",
    "0.4",
    "0.45",
    "0.5",
    "0.55",
    "0.6",
    "0.65",
    "0.7",
    "0.75",
    "0.8",
    "0.85",
    "0.9",
    "0.95",
    "0.99",
]
GOOD = {
    "method": "seasonal_naive_gaussian_copula",
    "samples": 200,
    "seed": 3,
    "seasonal_period": 24,
}


def _history(series_ids, hours, rng):
    shared = rng.normal(size=hours).cumsum() * 0.1
    observations = []
    for index, sid in enumerate(series_ids):
        own = rng.normal(size=hours) * 0.2
        values = 10 + index + shared + own
        observations.extend(
            Observation(
                series_id=sid,
                event_time=AS_OF - timedelta(hours=hours - step),
                available_at=AS_OF - timedelta(hours=hours - step),
                revision="1",
                value=float(values[step]),
                unit="kW",
            )
            for step in range(hours)
        )
    return observations


def _request(series_ids, hours=200, seed=0):
    rng = np.random.default_rng(seed)
    snapshot = freeze(tuple(_history(series_ids, hours, rng)), AS_OF)
    return ForecastRequest(
        snapshot=snapshot,
        horizon=3,
        frequency="1h",
        known_future=None,
        options={},
    )


def _base(series_ids, horizon=3):
    # The forecast starts one hour after the last observed value (AS_OF - 1h).
    times = tuple(AS_OF + timedelta(hours=k) for k in range(horizon))
    point = tuple(tuple(10.0 + k for k in range(horizon)) for _ in series_ids)
    quantiles = {
        key: tuple(
            tuple(float(10.0 + k + (float(key) - 0.5) * 4.0) for k in range(horizon))
            for _ in series_ids
        )
        for key in LEVEL_KEYS
    }
    return ForecastResult(
        provider_id="quantile_fixture",
        provider_revision="1",
        series_ids=tuple(series_ids),
        timestamps=times,
        units=tuple("kW" for _ in series_ids),
        point=point,
        quantiles=quantiles,
        paths=None,
        sample_group_id=None,
        assumptions=("fixture marginals",),
    )


def test_joint_paths_have_one_row_per_series_and_lead_and_declared_samples():
    series = ("a", "b")
    result = apply_joint_paths(_base(series), _request(series), GOOD)

    assert len(result.paths) == GOOD["samples"]
    assert all(len(sample) == 2 and len(sample[0]) == 3 for sample in result.paths)
    assert result.quantiles is None
    assert result.sample_group_id is not None


def test_same_inputs_give_the_same_sample_group_and_paths():
    series = ("a", "b")
    first = apply_joint_paths(_base(series), _request(series), GOOD)
    again = apply_joint_paths(_base(series), _request(series), GOOD)

    assert first.sample_group_id == again.sample_group_id
    assert first.paths == again.paths


def test_series_order_in_the_request_does_not_change_the_identity_of_each_series():
    series = ("a", "b")
    first = apply_joint_paths(_base(series), _request(series), GOOD)
    reversed_series = ("b", "a")
    other = apply_joint_paths(_base(reversed_series), _request(reversed_series), GOOD)

    assert (
        first.sample_group_id != other.sample_group_id
    )  # the series order is part of the identity
    assert np.allclose(
        np.array(first.paths)[:, 0, :].mean(axis=0),
        np.array(other.paths)[:, 1, :].mean(axis=0),
        atol=0.5,
    )


def test_assumptions_record_method_samples_panels_and_marginal_source():
    series = ("a", "b")
    result = apply_joint_paths(_base(series), _request(series), GOOD)

    assert joint_summary_from_assumptions(result.assumptions) == (
        "seasonal_naive_gaussian_copula",
        200,
    )
    assert any(
        item.startswith("joint_marginals_from=quantile_fixture@1")
        for item in result.assumptions
    )


def test_short_history_is_an_explicit_insufficient_support_error():
    series = ("a", "b")
    with pytest.raises(DomainError) as error:
        apply_joint_paths(_base(series), _request(series, hours=40), GOOD)
    assert error.value.code == "insufficient_joint_support"


def test_missing_history_for_a_series_is_explicit():
    with pytest.raises(DomainError) as error:
        apply_joint_paths(_base(("a", "ghost")), _request(("a", "b")), GOOD)
    assert error.value.code == "insufficient_joint_support"
    assert error.value.details["series_without_history"] == ["ghost"]


def test_option_validation_rejects_unsupported_or_incomplete_requests():
    with pytest.raises(DomainError) as method_error:
        parse_joint_options({**GOOD, "method": "timestral_error_schaake"})
    assert method_error.value.code == "unsupported_joint_method"

    with pytest.raises(DomainError) as unknown_error:
        parse_joint_options({**GOOD, "extra": 1})
    assert unknown_error.value.code == "invalid_config"

    with pytest.raises(DomainError):
        parse_joint_options({**GOOD, "seed": "3"})
    with pytest.raises(DomainError):
        parse_joint_options({**GOOD, "samples": 0})
    with pytest.raises(DomainError):
        parse_joint_options({k: v for k, v in GOOD.items() if k != "seasonal_period"})


def test_declared_quantile_levels_are_required_for_joint_paths():
    series = ("a", "b")
    base = _base(series)
    partial = base.model_copy(update={"quantiles": {"0.5": base.quantiles["0.5"]}})
    with pytest.raises(DomainError) as error:
        apply_joint_paths(partial, _request(series), GOOD)
    assert error.value.code == "invalid_joint_support"


def test_forecast_grid_must_start_one_step_after_as_of():
    series = ("a", "b")
    base = _base(series)
    shifted = base.model_copy(
        update={"timestamps": tuple(t + timedelta(hours=1) for t in base.timestamps)}
    )
    with pytest.raises(DomainError) as error:
        apply_joint_paths(shifted, _request(series), GOOD)
    assert error.value.code == "invalid_joint_support"


def test_presentation_states_the_joint_method_and_sample_count_only_for_joint_results():
    from forecast_anything.contracts import RunRecord
    from forecast_anything.presentations import present_run

    series = ("a", "b")
    joint = apply_joint_paths(_base(series), _request(series), GOOD)
    run = RunRecord(
        primary_node_id="model",
        run_id="run",
        graph_id="user-defined",
        graph_version=1,
        as_of=AS_OF,
        snapshot_ids=(),
        requested_provider={"model": "quantile_fixture"},
        actual_provider={"model": "quantile_fixture"},
        state="succeeded",
        results={"model": joint},
        evidence_ids=(),
        scenario_id=None,
        parent_run_id=None,
    )
    presentation = present_run(run)
    assert presentation.joint_method == "seasonal_naive_gaussian_copula"
    assert presentation.joint_sample_count == GOOD["samples"]

    marginal = present_run(run.model_copy(update={"results": {"model": _base(series)}}))
    assert marginal.joint_method is None and marginal.joint_sample_count is None
    assert "joint_method" not in marginal.model_dump(mode="json")
