# Contributing

Thank you for looking at Forecast Anything. Contributions are welcome, from a typo fix to a new data source. Everyone taking part follows the [code of conduct](CODE_OF_CONDUCT.md). Report vulnerabilities privately through [SECURITY](SECURITY.md), never in a public issue.

## Where to start

- Issues labelled [`good first issue`](https://github.com/francescogabrieli/forecast_anything/labels/good%20first%20issue) are scoped, with a fixture and acceptance criteria. Comment on one before you start, so two people do not do the same work.
- Want a new public series, such as another npm, PyPI or Wikipedia provider? Read [adding a public source](docs/adding-a-public-source.md). The [open issues titled "Public source"](https://github.com/francescogabrieli/forecast_anything/issues?q=is%3Aissue%20is%3Aopen%20%22Public%20source%22%20in%3Atitle) describe ready candidates.
- Have a question, or a receipt to show? Use [Discussions](https://github.com/francescogabrieli/forecast_anything/discussions).
- For a larger change, open an issue first and describe the behavior you want. A short discussion saves a rewrite.
- The [generated reference](docs/reference.md) lists what exists today: MCP tools, providers, operators, source kinds and assistant clients. The [capability matrix](docs/capabilities.md) states the limits of each.

## Set up from a clean clone

You need Python 3.12+, [uv](https://docs.astral.sh/uv/) and `git`. The development group installs Timestral from its pinned commit on GitHub, so `uv sync` needs access to github.com.

```sh
git clone https://github.com/francescogabrieli/forecast_anything.git
cd forecast_anything
uv sync --locked --extra dev --extra mcp --extra statistical
scripts/check.sh
```

`scripts/check.sh` runs the lint, format, module-boundary, file-length, type, contract, reference and test checks that CI runs. It does not build the distributions or run CI's dependency audit. Routine checks need no model weights, no network model calls and no private data. To try a real Timestral forecast, see [installing and preparing the model](docs/implementation/timestral.md#install-and-prepare-the-model). The console (Node 24.5+) and its browser tests are in [development details](docs/development.md).

## Run the checks

CI runs the Python checks below on Python 3.12 and 3.14. It also builds the wheel and source distribution, verifies the built artifact, and runs a dependency audit that is reported for information only. `scripts/check.sh` runs the checks in this order. Pass pytest arguments to narrow the test run, for example `scripts/check.sh -k csv`.

```sh
uv run --locked --extra dev --extra mcp --extra statistical ruff check src tests scripts
uv run --locked --extra dev --extra mcp --extra statistical ruff format --check src tests scripts
uv run --locked --extra dev --extra mcp --extra statistical lint-imports --no-logo
uv run --locked --extra dev --extra mcp --extra statistical python scripts/check_python_file_lengths.py
uv run --locked --extra dev --extra mcp --extra statistical python scripts/check_types.py
uv run --locked --extra dev --extra mcp --extra statistical python scripts/export_contracts.py contracts/v1 --check
uv run --locked --extra dev --extra mcp --extra statistical python scripts/export_contracts.py apps/console/src/api --check
uv run --locked --extra dev --extra mcp --extra statistical python scripts/export_reference.py --check
uv run --locked --extra dev --extra mcp --extra statistical pytest -q
```

To run one test file or one test:

```sh
uv run --locked --extra dev --extra mcp --extra statistical pytest -q tests/unit/test_graph.py
uv run --locked --extra dev --extra mcp --extra statistical pytest -q tests/unit/test_graph.py -k name_fragment
```

The console and the site share one linter, [Biome](https://biomejs.dev/), configured in `biome.json`. Run `npm run lint` in `apps/console` or `site`. It checks for mistakes and does not format.

`.pre-commit-config.yaml` runs the fast checks (Ruff, module boundaries, file lengths and Biome) on the files you commit. It is optional, because CI runs the same checks. To use it, run `uvx pre-commit install` once, and `npm ci` in `apps/console` or `site` before you commit changes there. The formatting hook rewrites files: stage them again and repeat the commit.

## Where things live

| Path | Responsibility |
| --- | --- |
| `src/forecast_anything/graph.py`, `runtime.py` | Validate a forecast graph and run it |
| `src/forecast_anything/connectors/`, `sources/` | Read sources and freeze them into point-in-time snapshots |
| `src/forecast_anything/providers/` | Forecasting models (`ForecastProvider`) |
| `src/forecast_anything/operators/` | Composition of forecasts (`Operator`) |
| `src/forecast_anything/store.py`, `migrations/` | The immutable SQLite ledger |
| `src/forecast_anything/api/` | The local FastAPI service |
| `src/forecast_anything/mcp_adapter/` | The MCP server. It computes nothing and calls the API |
| `src/forecast_anything/mcp_clients.py` | Registration with assistant clients |
| `apps/console/` | The optional React console |

The README's [how it works](README.md#how-it-works) section shows how these parts fit together, and the [core implementation notes](docs/implementation/core.md) record the decisions behind the runtime.

## Add a source connector

1. Add the transport under `src/forecast_anything/connectors/`. Read it in `sources/reading.py` and profile it in `sources/profiling.py`.
2. Add the new kind to `SourceKind` in `src/forecast_anything/_contracts/sources.py`.
3. Regenerate the contracts and the reference page (see [Generated files](#generated-files)).
4. Test inspection and ingestion with a small synthetic fixture, including an unresolved mapping, a late revision, missing values, timezone ambiguity, an unavailable source and bounded reads.

Every observation needs an explicit `event_time` and `available_at`. Credentials never appear in locations, profiles, errors or logs. The [connector guide](docs/connectors.md) has the full rules, and [adding a public source](docs/adding-a-public-source.md) covers the named-series path.

## Add an operator

1. Implement `Operator` in `src/forecast_anything/operators/`: `contract()` declares the representations it accepts and returns, and `apply()` computes the result.
2. Register it in `register_builtin_operators()` in `operators/__init__.py`.
3. Test the correct result and lineage, and that incompatible inputs are refused: different units, timestamps or sample groups.

An operator must not do arithmetic on a representation it does not truly support. For example, marginal quantiles cannot be added or turned into joint paths. See [operator semantics](docs/implementation/operators.md).

## Add an assistant client

`forecast-anything setup --client` registers the MCP server. To support a new client, add it to `CLIENTS` in `src/forecast_anything/mcp_clients.py`, with a check and a registration step. Never overwrite an existing entry that differs. Test it with the client binary or config file simulated, as `tests/unit/test_mcp_clients.py` does.

## Generated files

Do not edit these by hand:

| File | Regenerate with |
| --- | --- |
| `contracts/v1/*` | `uv run --locked --extra dev --extra mcp --extra statistical python scripts/export_contracts.py contracts/v1` |
| `apps/console/src/api/*` (contracts) | `uv run --locked --extra dev --extra mcp --extra statistical python scripts/export_contracts.py apps/console/src/api` |
| `apps/console/src/api/schema.generated.ts` | `npm run generate:types` in `apps/console`, after exporting the console contracts |
| `docs/reference.md` | `uv run --locked --extra dev --extra mcp --extra statistical python scripts/export_reference.py` |

A change to a contract the console uses also needs the console types regenerated; CI checks them with `npm run check:types`. Keep `uv.lock` and `apps/console/package-lock.json` in sync with any dependency change.

## Things that surprise newcomers

- `SourceSpec.mapping` is a free-form object, so a new mapping key changes no generated contract. A new source `kind` does.
- CI fails any Python file under `src/`, `tests/` or `scripts/` that is longer than 450 lines. Split a file by responsibility before it grows past the limit. `sources/profiling.py` is at 431 lines.
- Ruff refuses a new function with a cyclomatic complexity above 20. The functions that were already above it carry a `noqa: C901`. Split a function instead of adding one. Every `noqa` for a security rule (`S`) states why the code is safe.
- `lint-imports` enforces the module boundaries listed under `[tool.importlinter]` in `pyproject.toml`: for example, the core never imports the API or the MCP adapter, and the adapter never imports the runtime or the ledger.
- `check_types.py` passes while reporting existing diagnostics. It fails only when a file has more than its baseline in `config/mypy-baseline.json`. Lower the baseline when you remove diagnostics.

## Rules the code relies on

- `event_time` is what an observation describes, `available_at` is when it became usable. Nothing that was unavailable at `as_of` enters a forecast.
- Issued runs are never rewritten. A correction creates a new record.
- Source text and model output are untrusted. Numerical evidence comes from the runtime, never from model prose.
- A skipped model test is not evidence that a provider works.

## Open a pull request

Use the pull request template. Describe the behavior before and after, give a minimal reproducer or fixture, list the commands you ran with their results, and name any path you could not test. Update the documentation when observable behavior changes. Keep unrelated refactors in a separate pull request. Write documentation in English.

For a bug, use the bug report form. It asks for the output of `forecast-anything doctor`, which you should run with your workspace config and paste after removing private paths and tokens.

## Licensing

Project code is under the [Apache License 2.0](LICENSE). By contributing you agree that your contribution is licensed the same way. State the source and license of any external material you add. Dataset and model-weight terms are separate; see [NOTICE](NOTICE).
