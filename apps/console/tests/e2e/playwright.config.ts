import { defineConfig, devices } from "@playwright/test";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

// Free ports, not the usual development ports (8000, 4173): a local run must never attach to a server someone already runs there.
process.env.FA_E2E_API_PORT ??= "18000";
process.env.FA_E2E_USABILITY_PORT ??= "18001";
process.env.FA_E2E_CONSOLE_PORT ??= "14173";
const API_PORT = process.env.FA_E2E_API_PORT;
const USABILITY_PORT = process.env.FA_E2E_USABILITY_PORT;
const CONSOLE_PORT = process.env.FA_E2E_CONSOLE_PORT;
const API_URL = `http://127.0.0.1:${API_PORT}`;
const USABILITY_URL = `http://127.0.0.1:${USABILITY_PORT}`;
const CONSOLE_URL = `http://127.0.0.1:${CONSOLE_PORT}`;

const configDirectory = new URL(".", import.meta.url);
const testDirectory = resolve(fileURLToPath(configDirectory), "../../../../tests/e2e");
// The variables go after "cd": a prefix before "cd ... &&" would not reach the server process.
const serveObservatory = (port: number) =>
  `cd ../../../.. && FA_SERVER_PORT=${port} FA_CONSOLE_ORIGIN=${CONSOLE_URL} uv run --locked --extra dev --extra mcp python tests/e2e/serve_observatory.py`;

// reuseExistingServer is false everywhere: if a port is busy, the run stops with an error and never tests someone else's server.
export default defineConfig({
  testDir: testDirectory,
  testMatch: ["observatory.spec.ts", "timestral.spec.ts"],
  timeout: 45_000,
  fullyParallel: false,
  reporter: "list",
  use: { baseURL: CONSOLE_URL, trace: "retain-on-failure", ...devices["Desktop Chrome"] },
  webServer: [
    { command: serveObservatory(API_PORT), url: `${API_URL}/health`, reuseExistingServer: false, timeout: 120_000 },
    { command: serveObservatory(USABILITY_PORT), url: `${USABILITY_URL}/health`, reuseExistingServer: false, timeout: 120_000 },
    { command: `npm run build && npm run preview -- --host 127.0.0.1 --port ${CONSOLE_PORT} --strictPort`, url: CONSOLE_URL, reuseExistingServer: false, timeout: 120_000 },
  ],
});
