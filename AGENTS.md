# Repository Guidelines

## Project Structure & Module Organization

The Python runtime lives in `src/forecast_anything/`; API, connectors, backtesting, operators, migrations, and evaluation code are grouped by module. `apps/console/` contains the React/Vite workspace. Python tests are under `tests/unit`, `tests/integration`, and `tests/model`; console tests live with the app. Shared contracts are in `contracts/`, examples in `examples/`, docs in `docs/`, and the public site in `site/`.

## Build, Test, and Development Commands

Use Python 3.12+ and `uv`; the apps require Node 24.5+.

```sh
uv sync --locked --extra dev --extra mcp --extra statistical
scripts/check.sh
uv build
```

`scripts/check.sh` runs the same Python checks as CI; [CONTRIBUTING](CONTRIBUTING.md#run-the-checks) lists them individually. For the console, run `cd apps/console && npm ci && npm test -- --run && npm run build`; run `npm run test:e2e` for browser coverage.

## Coding Style & Naming Conventions

Keep every Python file under `src/`, `tests/`, and `scripts/` at 450 lines or fewer. When a change would cross that limit, split the implementation or tests by responsibility as part of the change. `scripts/check.sh` enforces it.

Follow existing module boundaries and nearby patterns; `lint-imports` enforces the boundaries declared in `pyproject.toml`. Python is formatted and linted with Ruff (four-space indentation, double quotes; lint checks include import sorting). The console and the site are linted with Biome (`npm run lint`, shared `biome.json`). Use descriptive `snake_case` names in Python and the existing TypeScript conventions (`camelCase` functions, `PascalCase` React components). Regenerate or check contract outputs with the scripts documented in `CONTRIBUTING.md`; do not hand-edit generated files.

Use `SourceSpec` and the existing ingestion contracts for connectors, `ForecastProvider` for providers, and `Operator` for operators. Declare the representations the implementation supports and preserve units and lineage. Keep generated contracts and dependency locks synchronized with the source changes that affect them.

## Design

[DESIGN.md](DESIGN.md) is the design system for every public surface: the site, the receipt (MCP view, PNG, demo HTML and terminal), the Hugging Face Space, sharing images and any new page. Read it before any visual change to one of them, and follow its tokens and components instead of a framework's defaults. The console in `apps/console` keeps its own stylesheet unless a console redesign is requested.

## Testing Guidelines

Add focused tests for behavior changes and failure cases. Name Python tests `test_*.py`; TypeScript tests use `*.test.ts` or `*.test.tsx`. Keep fixtures deterministic and synthetic where possible. Routine checks should not require live model calls or private data; model-specific acceptance limits are documented separately.

When working on benchmarks, keep datasets, model weights, and generated run artifacts in ignored local locations. Keep reserved holdouts out of tuning and routine evaluation. Report real-model acceptance checks separately from offline tests and identify any skipped checks in the handoff.

## Commit & Pull Request Guidelines

Recent commits use short conventional prefixes such as `feat:`, `fix:`, and `docs:`. Keep each commit focused. Pull requests should explain the before/after behavior, provide a reproducer or fixture, list verification commands and results, and disclose untested paths. Update docs and generated contracts when observable behavior changes. Keep credentials and private observations out of commits, fixtures, and screenshots; report vulnerabilities through `SECURITY.md`.
