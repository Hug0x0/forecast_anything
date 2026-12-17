"""A watch on an admissible model survives a default change; a non-admissible one is paused (B6)."""

from test_worker import T, registered_watch
from test_worker import setup as watch_setup

from forecast_anything.jobs import JobQueue
from forecast_anything.providers.models import primary_provider_ids
from forecast_anything.worker import Worker


def test_watch_on_an_admissible_model_is_not_paused_by_a_default_change(tmp_path):
    ledger, _, runtime = watch_setup(tmp_path)
    registered_watch(tmp_path, ledger, forecast_provider="timestral")
    runtime.required_provider = "chronos_3_small"
    # The product policy: every catalog model may be the primary forecaster.
    runtime._primary_override = frozenset(primary_provider_ids())
    Worker(runtime, JobQueue(ledger)).run_due(T)
    watch = ledger.get_watch("watch")
    assert watch.lifecycle != "paused"
    assert watch.migration_reason is None


def test_watch_on_a_non_admissible_model_is_still_paused(tmp_path):
    ledger, _, runtime = watch_setup(tmp_path)
    registered_watch(tmp_path, ledger, forecast_provider="timestral")
    runtime.required_provider = "chronos_3_small"
    runtime._primary_override = frozenset({"chronos_3_small"})
    Worker(runtime, JobQueue(ledger)).run_due(T)
    watch = ledger.get_watch("watch")
    assert watch.lifecycle == "paused"
    assert watch.migration_reason == "required_provider_migration"
