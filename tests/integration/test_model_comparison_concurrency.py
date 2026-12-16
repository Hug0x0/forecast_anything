"""Two identical comparison requests sent at the same time create one job (review-3 B3)."""

import sqlite3
import threading

from test_backtest_api import AUTH, setup
from test_model_comparison_api import _comparison_request, _register_models


def test_two_simultaneous_identical_requests_create_one_job(tmp_path):
    ledger, runtime, _, _, client = setup(tmp_path)
    _register_models(runtime)
    body = _comparison_request()
    start = threading.Barrier(2)
    results = []
    lock = threading.Lock()

    def send():
        start.wait()
        response = client.post("/v1/jobs", json=body, headers=AUTH)
        with lock:
            results.append((response.status_code, response.json()))

    threads = [threading.Thread(target=send) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(results) == 2
    statuses = [status for status, _ in results]
    assert all(status in {200, 202} for status in statuses), results
    job_ids = {payload["job_id"] for _, payload in results}
    assert len(job_ids) == 1, results
    with sqlite3.connect(ledger.path) as connection:
        count = connection.execute(
            "SELECT COUNT(*) FROM jobs WHERE logical_key = ?", ("api/compare-evidence",)
        ).fetchone()[0]
    assert count == 1
