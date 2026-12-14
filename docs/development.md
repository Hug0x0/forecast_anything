# Development details

The [contributing guide](../CONTRIBUTING.md) covers setup, the checks and the common extension paths. This page holds the details that most changes do not need.

## Python test environment

CI targets Python 3.12 and 3.14 and retains both extras on Python validation commands. MCP integration tests launch real loopback API, worker and stdio processes; the artifact test builds a wheel and installs its locked MCP dependency set in a temporary environment outside the checkout. Keep network/cache access and local socket binding available for those checks. SDK-dependent modules skip explicitly without the optional extra; ordinary CLI/missing-extra coverage remains runnable. See the [MCP guide](implementation/mcp.md) for the tool catalog, root/source permissions, reconnect behavior and output bounds. The SDK is the reference client. See the [compatibility matrix](capabilities.md) for Desktop support.

Keep dependency locks and generated contracts synchronized with intentional changes. Do not hand-edit generated schemas or use a skipped model test as evidence that the provider works. The Timestral real-model test is gated; see [its acceptance conditions](implementation/timestral.md). Routine tests require neither model weights nor paid API calls.

## Console and browser checks

Use Node 24.5+ and the console's lockfile:

```sh
cd apps/console
npm ci
npm run check:types
npm run lint
npm run typecheck
npm test -- --run
npm run build
npx playwright install chromium
npm run test:e2e
```

The Playwright configuration starts a Python API/worker and builds/serves the production Vite console on free loopback ports: 18000, 18001 and 14173 by default (set `FA_E2E_API_PORT`, `FA_E2E_USABILITY_PORT` and `FA_E2E_CONSOLE_PORT` to change them). It never reuses a server already running on those ports, so a busy port stops the run instead of testing someone else's service. Its synthetic source, fixed clock and seasonal-naive provider exercise the browser/API path, guided mapping, browser-history navigation, SSE reconnect and scenario comparison without external model calls. They do not validate live LLM discovery, Timestral quality or real-world data freshness.

For a development console on port 5173, configure the API with `FORECAST_ANYTHING_CONSOLE_ORIGINS=http://127.0.0.1:5173,http://localhost:5173`. Origins must match the browser's scheme, host and port. Keep workspace tokens in memory and out of URLs, browser storage, logs and screenshots.

## Reproduce the site demo

See the [design system](../DESIGN.md) for typography, color and component conventions.

The [release demo guide](release-demo.md) documents the checked-in synthetic CSV, local Timestral requirements, MCP stdio journey, generated record and accuracy limits. To preview the static site without starting an API or running inference, use the [site preview instructions](../site/README.md). The page retains its recorded content without JavaScript. When changing the demo schema or values, update its source fixture, assumptions, sanitized `site/demo-data.json` record and focused checks together. The static HTML is generated from React; run the browser checks described in the site preview instructions.
