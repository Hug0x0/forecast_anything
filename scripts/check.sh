#!/usr/bin/env sh
# Run the Python checks that CI runs, in the same order. Pass pytest
# arguments to narrow the test run, for example: scripts/check.sh -k csv
set -eu
cd "$(dirname "$0")/.."
run() { uv run --locked --extra dev --extra mcp --extra statistical "$@"; }
run ruff check src tests scripts
run ruff format --check src tests scripts
run lint-imports --no-logo
run python scripts/check_python_file_lengths.py
run python scripts/check_types.py
run python scripts/export_contracts.py contracts/v1 --check
run python scripts/export_contracts.py apps/console/src/api --check
run python scripts/export_reference.py --check
run pytest -q "$@"
