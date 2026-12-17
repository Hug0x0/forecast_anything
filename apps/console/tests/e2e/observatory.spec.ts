import { expect, test, type Page } from "@playwright/test";
import { mkdir, writeFile } from "node:fs/promises";
import { dirname, resolve } from "node:path";

const sourceCsv = resolve(process.cwd(), "../../tests/fixtures/console-e2e-actuals.csv");

// Free ports for the end-to-end servers, set in playwright.config.ts (never the usual 8000 or 4173).
const API_URL = `http://127.0.0.1:${process.env.FA_E2E_API_PORT ?? "18000"}`;
const USABILITY_URL = `http://127.0.0.1:${process.env.FA_E2E_USABILITY_PORT ?? "18001"}`;
const CONSOLE_URL = `http://127.0.0.1:${process.env.FA_E2E_CONSOLE_PORT ?? "14173"}`;

async function visualSnapshot(page: Page, name: string) {
  if (!process.env.FA_VISUAL_OUTPUT) return;
  const directory = resolve(process.env.FA_VISUAL_OUTPUT);
  await mkdir(directory, { recursive: true });
  const html = await page.evaluate(() => {
    const copy = document.documentElement.cloneNode(true) as HTMLElement;
    copy.querySelectorAll("script").forEach((element) => element.remove());
    const originals = document.querySelectorAll("input, select, textarea");
    copy.querySelectorAll("input, select, textarea").forEach((element, index) => {
      const original = originals[index];
      if (element instanceof HTMLSelectElement && original instanceof HTMLSelectElement) {
        [...element.options].forEach((option, i) => option.toggleAttribute("selected", original.options[i].selected));
      } else if (element instanceof HTMLTextAreaElement && original instanceof HTMLTextAreaElement) {
        element.textContent = original.value;
      } else if (element instanceof HTMLInputElement && original instanceof HTMLInputElement) {
        if (element.type !== "password") element.setAttribute("value", original.value);
        element.toggleAttribute("checked", original.checked);
      }
    });
    copy.querySelectorAll('input[type="password"]').forEach((element) => element.removeAttribute("value"));
    const base = document.createElement("base");
    base.href = "http://127.0.0.1:4175/";
    copy.querySelector("head")!.prepend(base);
    return `<!doctype html>${copy.outerHTML}`;
  });
  await writeFile(resolve(directory, `${name}.html`), html);
  await page.screenshot({ path: resolve(directory, `${name}.png`), fullPage: true });
}

async function navigate(page: Page, label: string) {
  const menu = page.getByRole("button", { name: "Open navigation" });
  if (await menu.isVisible()) await menu.click();
  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name: label, exact: true }).click();
}

test("connects a source and issues its first forecast through the worker", async ({ page, request }) => {
  await page.addInitScript(() => { Date.now = () => Date.parse("2026-10-24T12:00:00Z"); });
  await page.goto("/#workspace");
  await page.getByLabel("API address").fill(API_URL);
  await page.getByLabel("Workspace token").fill("wrong-token");
  await page.getByRole("button", { name: /Open workspace/ }).click();
  await expect(page.getByRole("alert")).toContainText("Workspace token is not valid");
  await page.getByLabel("Workspace token").fill("local-e2e-token");
  await page.getByRole("button", { name: /Open workspace/ }).click();
  await page.getByLabel("Source ID").fill("first-sales");
  await page.getByLabel("Path or URL").fill(sourceCsv);
  await page.getByLabel("Observation date — field", { exact: true }).fill("time");
  await page.getByLabel("Value — field", { exact: true }).fill("value");
  await page.getByRole("combobox", { name: /^Available from — type/ }).selectOption("column");
  await page.getByLabel("Available from — field", { exact: true }).fill("available_at");
  await page.getByLabel("Series — field", { exact: true }).fill("first-sales");
  await page.getByLabel("Unit — field", { exact: true }).fill("count");
  await page.getByRole("button", { name: "Analyze source" }).click();
  await expect(page.getByText("Profile ready for review.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Activate source" })).toBeDisabled();
  await page.getByLabel("Frequency", { exact: true }).fill("1d");
  await page.getByLabel("Time zone", { exact: true }).fill("UTC");
  await page.getByLabel("Revision — field", { exact: true }).fill("1");
  await page.getByRole("button", { name: "Analyze source" }).click();
  await expect(page.getByRole("button", { name: "Activate source" })).toBeEnabled();
  await visualSnapshot(page, "sources");
  await page.getByRole("button", { name: "Activate source" }).click();
  const calculate = page.getByRole("button", { name: "Calculate the first forecast" });
  await expect(calculate).toBeVisible();
  await page.getByLabel("Path or URL").fill(`${sourceCsv}.changed`);
  await expect(calculate).toHaveCount(0);
  await page.getByLabel("Path or URL").fill(sourceCsv);
  await page.getByRole("button", { name: "Analyze source" }).click();
  await page.getByRole("button", { name: "Activate source" }).click();
  await expect(calculate).toBeVisible();
  const refresh = page.waitForResponse((response) =>
    response.url().endsWith("/v1/sources/first-sales/refresh") && response.request().method() === "POST");
  await page.getByRole("button", { name: "Refresh data" }).click();
  expect((await refresh).status()).toBe(202);
  await expect(calculate).toBeVisible();
  await calculate.click();
  await expect(page.getByRole("heading", { name: "Observatory", exact: true })).toBeVisible();

  const api = `${API_URL}/v1`;
  const headers = { Authorization: "Bearer local-e2e-token" };
  const events = await (await request.get(`${api}/events?limit=1000`, { headers })).json();
  const started = events.find((event: { kind: string; payload: { source_bindings?: Record<string, string> } }) =>
    event.kind === "run_started" && event.payload.source_bindings?.["first-sales"]);
  expect(started).toBeTruthy();
  const run = await (await request.get(`${api}/runs/${started.run_id}`, { headers })).json();
  expect(run.state).toBe("completed");
  expect(run.snapshot_ids).toContain(started.payload.source_bindings["first-sales"]);
  expect(run.results.forecast.point).toEqual([[3]]);
  expect(new Date(run.results.forecast.timestamps[0]).getTime()).toBeGreaterThan(new Date(run.as_of).getTime());
  await expect(page.locator(".run-card").getByText(`Run ID: ${run.run_id}`)).toBeVisible();
  await expect(page.locator(".run-card .forecast-summary")).toContainText("first-sales");
  await navigate(page, "Home");
  await expect(page.getByRole("heading", { name: "Home", exact: true })).toBeVisible();
  await expect(page.locator(".recent-run-list")).toContainText("first-sales");
  await visualSnapshot(page, "home-connected");
  await page.goBack();
  await expect(page.getByRole("heading", { name: "Observatory", exact: true })).toBeVisible();
  await expect(page.locator(".run-card").getByText(`Run ID: ${run.run_id}`)).toBeVisible();
  await navigate(page, "Sources");
  await page.getByRole("link", { name: "Go to details", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Observatory", exact: true })).toBeVisible();
  await expect(page.locator(".run-card").getByText(`Run ID: ${run.run_id}`)).toBeVisible();
});

test("reviews two-source evaluation, revision notification and immutable scenario", async ({ page, request }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  let interruptedStream = false;
  let replayRequests = 0;
  page.on("request", (request) => {
    if (request.url().includes("/v1/events?")) replayRequests += 1;
  });
  await page.route("**/v1/events/stream?**", async (route) => {
    if (!interruptedStream) {
      interruptedStream = true;
      await route.abort();
      return;
    }
    await route.continue();
  });
  await page.goto("/#workspace");
  await page.getByLabel("API address").fill(API_URL);
  await page.getByLabel("Workspace token").fill("local-e2e-token");
  await page.getByRole("button", { name: /Open workspace/ }).click();
  await page.getByLabel("Source ID").fill("sales");
  await navigate(page, "Observatory");
  await expect(page.getByRole("heading", { name: "Watches and history" })).toBeVisible();
  const api = `${API_URL}/v1`;
  const headers = { Authorization: "Bearer local-e2e-token" };
  const initialEvents = await (await request.get(`${api}/events?limit=1000`, { headers })).json();
  const baseRunId = initialEvents.find((event: { kind: string }) => event.kind === "run_completed").run_id;
  const initialRunIds = new Set(initialEvents.filter((event: { kind: string }) => event.kind === "run_completed").map((event: { run_id: string }) => event.run_id));
  const baseRun = await (await request.get(`${api}/runs/${baseRunId}`, { headers })).json();
  const baseGraph = await (await request.get(`${api}/graphs/${baseRun.graph_id}`, { headers })).json();
  expect(baseGraph.nodes.filter((node: { kind: string }) => node.kind === "source")
    .map((node: { config: { source_id: string } }) => node.config.source_id).sort()).toEqual(["activity", "sales"]);
  const bindings = initialEvents.find((event: { kind: string; run_id: string }) => event.kind === "run_started" && event.run_id === baseRunId).payload.source_bindings;
  expect(Object.keys(bindings).sort()).toEqual(["activity", "sales"]);
  expect(baseRun.snapshot_ids.slice().sort()).toEqual(Object.values(bindings).sort());
  // Period 2 repeats sales=2; the known-future activity fixture adds 10.
  expect(baseRun.results.forecast.point).toEqual([[12]]);
  expect(baseRun.results.reference.point).toEqual([[13]]);
  await expect(page.getByText(`${initialEvents.length} unique events`)).toBeVisible();
  await page.getByText("History", { exact: true }).click();
  await page.locator(".event-list li").filter({ hasText: "run completed" }).getByRole("button", { name: `Open run ${baseRunId}`, exact: true }).click();
  await expect(page.locator(".run-card").getByText(`Run ID: ${baseRunId}`)).toBeVisible();
  expect(interruptedStream).toBe(true);
  await page.getByRole("button", { name: "Mute notifications" }).click();
  await expect(page.getByRole("button", { name: "Unmute notifications" })).toBeVisible();

  await page.getByRole("button", { name: "Unmute notifications" }).click();
  await expect(page.getByRole("button", { name: "Mute notifications" })).toBeVisible();
  await navigate(page, "Sources");
  await page.getByLabel("Source ID").fill("sales");
  await page.getByLabel("Path or URL").fill(sourceCsv);
  await page.getByText("Advanced mapping", { exact: true }).click();
  await page.getByLabel("JSON mapping").fill(JSON.stringify({
    event_time: "time",
    value: "value",
    available_at: "available_at",
    revision: { constant: "2" },
    series_id: { constant: "sales" },
    unit: { constant: "count" },
    frequency: { constant: "1d" },
    timezone: { constant: "UTC" },
    calendar: { constant: "gregorian" },
    missing_values: { constant: [""] },
  }, null, 2));
  await page.getByRole("button", { name: "Analyze source" }).click();
  await expect(page.getByText("Profile ready for review.")).toBeVisible();
  await page.getByRole("button", { name: "Activate source" }).click();
  await expect(page.getByText("Source active. Profile re-read from the service.")).toBeVisible();
  await navigate(page, "Observatory");

  await expect.poll(async () => {
    const events = await (await request.get(`${api}/events?limit=1000`, { headers })).json();
    return events.filter((event: { kind: string; run_id: string }) => event.kind === "run_completed" && !initialRunIds.has(event.run_id)).length;
  }).toBe(1);
  const revisedEvents = await (await request.get(`${api}/events?limit=1000`, { headers })).json();
  const notification = revisedEvents.find((event: { kind: string; run_id: string }) => event.kind === "run_completed" && !initialRunIds.has(event.run_id));
  expect(notification.payload.node_ids.slice().sort()).toEqual(["forecast", "question", "reference"]);
  const revisionBinding = revisedEvents.find((event: { kind: string; run_id: string }) => event.kind === "run_started" && event.run_id === notification.run_id).payload.source_bindings;
  expect(revisionBinding.sales).not.toBe(bindings.sales);
  await expect(page.locator(".event-list li").filter({ hasText: "run completed" }).filter({ hasText: notification.run_id })).toHaveCount(1);
  await expect(page.getByText(`New result available: ${notification.run_id}. Open it from the history.`)).toBeVisible();
  await expect(page.locator(".run-card").getByText(`Run ID: ${baseRunId}`)).toBeVisible();
  await expect(page.locator(".run-card").getByText(`Run ID: ${notification.run_id}`)).toHaveCount(0);
  await page.locator(".event-list li").filter({ hasText: "run completed" }).getByRole("button", { name: `Open run ${notification.run_id}`, exact: true }).click();
  await expect(page.locator(".run-card").getByText(`Run ID: ${notification.run_id}`)).toBeVisible();
  await expect(page.locator('.graph-node[data-modified="true"]')).toHaveCount(3);
  for (const id of ["forecast", "question", "reference"]) {
    await expect(page.locator(`[data-node-id="${id}"]`)).toHaveAttribute("data-modified", "true");
    await expect(page.getByRole("button", { name: new RegExp(`^${id}, .*modified$`) })).toBeVisible();
  }
  const watches = await (await request.get(`${api}/watches`, { headers })).json();
  expect(watches).toHaveLength(2);
  expect(watches.some((watch: { candidate_invalidated: boolean; quality: string }) => watch.candidate_invalidated && watch.quality === "stale")).toBe(true);
  const staleWatch = page.locator(".watch-list li").filter({ has: page.getByText("Expired", { exact: true }) });
  await expect(staleWatch).toBeVisible();
  await expect(staleWatch).toContainText("Evaluating");
  await expect.poll(() => replayRequests).toBeGreaterThan(1);
  expect(new Set(revisedEvents.map((event: { cursor: number }) => event.cursor)).size).toBe(revisedEvents.length);
  await expect(page.locator(".event-list li")).toHaveCount(revisedEvents.length);
  await expect(page.getByText(`${revisedEvents.length} unique events`)).toBeVisible();

  // Each event has an open action; choose the single run-completion entry.
  const runButton = page.locator(".event-list li").filter({ hasText: "run completed" })
    .getByRole("button", { name: `Open run ${baseRunId}`, exact: true });
  await expect(runButton).toBeVisible();
  await runButton.click();
  await expect(page.getByRole("heading", { name: "How the future is built" })).toBeVisible();
  await expect(page.locator(".run-card")).toBeVisible();
  expect(baseRun.evidence_ids).toEqual([]);
  const evaluations = await (await request.get(`${api}/runs/${baseRunId}/evaluations`, { headers })).json();
  expect(evaluations).toHaveLength(1);
  const evaluation = evaluations[0];
  const actuals = await (await request.get(`${api}/snapshots/${evaluation.actuals_snapshot_id}`, { headers })).json();
  expect(actuals.observations.every((observation: { series_id: string }) => observation.series_id === "sales")).toBe(true);
  expect(actuals.observations.find((observation: { event_time: string }) => observation.event_time.startsWith("2026-10-24")).value).toBe(4);
  expect(evaluation.status).toBe("evaluated");
  expect(evaluation.metrics.forecast.mae).toBe(8);
  expect(evaluation.run_id).toBe(baseRunId);
  await expect(page.getByRole("heading", { name: `Evaluation ${evaluation.evaluation_id}`, exact: true })).toBeVisible();
  await page.getByText("Inputs and method", { exact: true }).click();
  const actualsLink = page.getByRole("link", { name: "Open actuals snapshot", exact: true });
  await expect(actualsLink).toHaveAttribute("href", `#snapshot-${evaluation.actuals_snapshot_id}`);
  await actualsLink.click();
  await navigate(page, "Home");
  await page.goBack();
  await expect(page.getByRole("heading", { name: "Observatory", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: `Snapshot ${evaluation.actuals_snapshot_id}`, exact: true })).toBeInViewport();
  await page.evaluate(() => window.scrollTo(0, 0));
  await visualSnapshot(page, "observatory");
  // Reopen the same home request after a different run was selected inside the observer.
  await navigate(page, "Home");
  await page.locator(`button[data-run-id="${baseRunId}"]`).click();
  await expect(page.locator(".run-card").getByText(`Run ID: ${baseRunId}`)).toBeVisible();
  await page.locator(".event-list li").filter({ hasText: "run completed" })
    .getByRole("button", { name: `Open run ${notification.run_id}`, exact: true }).click();
  await expect(page.locator(".run-card").getByText(`Run ID: ${notification.run_id}`)).toBeVisible();
  await navigate(page, "Home");
  const actualsPath = `**/v1/snapshots/${evaluation.actuals_snapshot_id}`;
  await page.route(actualsPath, async (route) => {
    const response = await route.fetch();
    await new Promise((resolve) => setTimeout(resolve, 1500));
    await route.fulfill({ response });
  });
  await page.locator(`button[data-run-id="${baseRunId}"]`).click();
  await expect(page.locator(".run-card").getByText(`Run ID: ${baseRunId}`)).toBeVisible();
  await page.unroute(actualsPath);

  const forecastNode = page.getByRole("button", { name: /forecast, forecast/ });
  await forecastNode.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("status").filter({ hasText: "Selected:" })).toBeVisible();

  await page.getByText("Advanced options: snapshot JSON").click();
  const scenarioInput = page.getByLabel("Hypothetical snapshots per source");
  const current = JSON.parse(await scenarioInput.inputValue()) as Record<string, { observations: Array<{ value: number | null }> }>;
  const source = "sales";
  current[source].observations = current[source].observations.map((item) => ({ ...item, value: 8 }));
  await scenarioInput.fill(JSON.stringify(current, null, 2));
  await page.getByRole("button", { name: "Show proposed changes" }).click();
  await expect(page.getByRole("region", { name: "Proposed changes" })).toBeVisible();
  const scenarioResponse = page.waitForResponse((response) =>
    response.request().method() === "POST" && response.url() === `${api}/scenarios`,
  );
  await page.getByRole("button", { name: "Confirm and create scenario" }).click();
  const scenario = await scenarioResponse;
  expect(scenario.ok(), await scenario.text()).toBe(true);
  await expect(page.getByText("Scenario ready. The comparison uses only shared timestamps and units.")).toBeVisible({ timeout: 25_000 });
  await expect(page.getByRole("heading", { name: "Comparison on shared dates" })).toBeVisible();
  const comparison = page.locator(".scenario-card");
  await expect(comparison.getByRole("heading", { name: "Assumptions — scenario", exact: true })).toBeVisible();
  await expect(comparison.locator("li").filter({ hasText: "assumed:" })).toHaveCount(3);
  const forecastRow = comparison.getByRole("row").filter({ has: page.getByRole("cell", { name: "forecast", exact: true }) });
  await expect(forecastRow.getByRole("cell")).toHaveText(["forecast", "sales (count)", "24/10/2026", "12", "18", "+6"]);
  const unchanged = await (await request.get(`${api}/runs/${baseRunId}`, { headers })).json();
  expect(unchanged.run_id).toBe(baseRunId);
  expect(unchanged.results).toEqual(baseRun.results);
  expect(unchanged).toEqual(baseRun);
});

test("opens the linked run after a cold browser connection and retains it on reload", async ({ page, request }) => {
  const api = `${API_URL}/v1`;
  const headers = { Authorization: "Bearer local-e2e-token" };
  const workspaceResponse = await request.get(`${api}/workspace`, { headers });
  expect(workspaceResponse.ok()).toBeTruthy();
  const { workspace_id: workspaceId } = await workspaceResponse.json();
  const events = await (await request.get(`${api}/events?limit=1000`, { headers })).json();
  const runId = events.find((event: { kind: string }) => event.kind === "run_completed").run_id;
  const link = `/#/w/${workspaceId}/run/${encodeURIComponent(runId)}`;
  await page.goto(link);
  await expect(page.getByLabel("Workspace token")).toBeVisible();
  await page.getByLabel("API address").fill(API_URL);
  await page.getByLabel("Workspace token").fill("local-e2e-token");
  await page.getByRole("button", { name: /Open workspace/ }).click();
  await expect(page.locator(".run-card").getByText(`Run ID: ${runId}`)).toBeVisible();
  expect(new URL(page.url()).hash).toBe(link.slice(1));
  expect(page.url()).not.toContain("local-e2e-token");
  const streaming = page.waitForRequest(req => req.url().includes("/v1/events/stream?"));
  await page.reload();
  await expect(page.locator(".run-card").getByText(`Run ID: ${runId}`)).toBeVisible();
  await streaming;
  expect(new URL(page.url()).hash).toBe(link.slice(1));
  const original = await (await request.get(`${api}/runs/${runId}`, { headers })).json();
  const graph = await (await request.get(`${api}/graphs/${original.graph_id}?version=${original.graph_version}`, { headers })).json();
  const bindings = events.find((event: { kind: string; run_id: string }) => event.kind === "run_started" && event.run_id === runId).payload.source_bindings;
  const submitted = await request.post(`${api}/jobs`, { headers, data: { kind: "run", key: "browser-new-result", graph, snapshot_ids: bindings, as_of: original.as_of } });
  expect(submitted.status()).toBe(202);
  const jobId = (await submitted.json()).job_id;
  await expect.poll(async () => (await (await request.get(`${api}/jobs/${jobId}`, { headers })).json()).state, { timeout: 20000 }).toBe("completed");
  const newRunId = (await (await request.get(`${api}/jobs/${jobId}`, { headers })).json()).result.run_id;
  expect(newRunId).not.toBe(runId);
  await expect(page.getByRole("status").filter({ hasText: `New result available: ${newRunId}` })).toBeVisible();
  await expect(page.locator(".run-card").getByText(`Run ID: ${runId}`)).toBeVisible();
  await page.goto(`/#/w/${workspaceId}/run/missing`);
  await expect(page.getByRole("alert")).toContainText("Resource not found");
  await page.goto(`/#/w/${"f".repeat(32)}/run/${encodeURIComponent(runId)}`);
  await expect(page.getByLabel("Workspace token")).toBeVisible();
  await page.getByLabel("API address").fill(API_URL);
  await page.getByLabel("Workspace token").fill("local-e2e-token");
  await page.getByRole("button", { name: /Open workspace/ }).click();
  await expect(page.getByRole("alert")).toContainText("different workspace");
});

test("opens exact saved question and historical report across navigation and reload", async ({ page, request }, testInfo) => {
  const api = `${API_URL}/v1`;
  const headers = { Authorization: "Bearer local-e2e-token" };
  const sourcePath = testInfo.outputPath("browser-history.csv");
  await mkdir(dirname(sourcePath), { recursive: true });
  await writeFile(sourcePath, "time,value\n" + Array.from({ length: 20 }, (_, i) => `2026-10-${String(i + 1).padStart(2, "0")},${i + 1}\n`).join(""));
  const source = await request.post(`${api}/sources`, { headers, data: { source_id: "browser-history", kind: "csv", location: sourcePath, refresh_seconds: 86400, mapping: { event_time: "time", available_at: "time", value: "value", revision: { constant: "1" }, series_id: { constant: "sales" }, unit: { constant: "count" }, frequency: { constant: "1d" }, timezone: { constant: "UTC" }, calendar: { constant: "gregorian" }, missing_values: { constant: [""] } } } });
  expect(source.status()).toBe(201);
  const backtest = await request.post(`${api}/jobs`, { headers, data: { kind: "backtest", key: "browser-history-test", source_id: "browser-history", selection: { provider: "seasonal_naive", horizon: 2, options: { period: 2 } } } });
  expect(backtest.status()).toBe(202);
  const jobId = (await backtest.json()).job_id;
  await expect.poll(async () => (await (await request.get(`${api}/jobs/${jobId}`, { headers })).json()).state, { timeout: 20000 }).toBe("completed");
  const report = await (await request.get(`${api}/backtests/${jobId}`, { headers })).json();
  const questionResponse = await request.post(`${api}/questions`, { headers, data: { key: "browser-question", title: "Browser question", meaning: "Forecast sales", source_ids: ["browser-history"], selection: { provider: "seasonal_naive", horizon: 2 } } });
  expect(questionResponse.status()).toBe(201);
  const question = await questionResponse.json();
  const workspace = await (await request.get(`${api}/workspace`, { headers })).json();
  const questionLink = `/#/w/${workspace.workspace_id}/question/${question.question_id}`;
  const reportLink = `/#/w/${workspace.workspace_id}/report/${report.report_id}`;
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(questionLink);
  await page.getByLabel("API address").fill(API_URL);
  await page.getByLabel("Workspace token").fill("local-e2e-token");
  await page.getByRole("button", { name: /Open workspace/ }).click();
  await expect(page.getByText(`Question ID: ${question.question_id}`)).toBeVisible();
  await page.goto(reportLink);
  await expect(page.getByText(`Report ID: ${report.report_id}`)).toBeVisible();
  await expect(page.getByRole("table", { name: /Comparison and excluded origins/ })).toBeVisible();
  await page.reload();
  await expect(page.getByText(`Report ID: ${report.report_id}`)).toBeVisible();
  await page.goBack();
  await expect(page.getByText(`Question ID: ${question.question_id}`)).toBeVisible();
  await page.goForward();
  await expect(page.getByText(`Report ID: ${report.report_id}`)).toBeVisible();
  await page.goto("/#questions");
  await expect(page.getByRole("link", { name: "Browser question" })).toBeVisible();
  await page.getByRole("link", { name: "Browser question" }).click();
  await expect(page.getByText(`Question ID: ${question.question_id}`)).toBeVisible();
  expect(page.url()).not.toContain("local-e2e-token");
  // Navigation moves focus to the page heading, and the keyboard reaches the controls from there.
  await expect(page.getByRole("heading", { level: 1 })).toBeFocused();
  await page.keyboard.press("Shift+Tab");
  await expect(page.getByRole("link", { name: "Compact view" })).toBeFocused();
});

test("switches between separate workspaces and ignores a late rejected connection", async ({ page, request }) => {
  const headers = { Authorization: "Bearer local-e2e-token" };
  const first = await (await request.get(`${API_URL}/v1/workspace`, { headers })).json();
  const second = await (await request.get(`${USABILITY_URL}/v1/workspace`, { headers })).json();
  expect(second.workspace_id).not.toBe(first.workspace_id);
  const events = await (await request.get(`${USABILITY_URL}/v1/events?limit=1000`, { headers })).json();
  const runId = events.find((event: { kind: string }) => event.kind === "run_completed").run_id;
  await page.goto(`/#/w/${second.workspace_id}/run/${runId}`);
  await page.getByLabel("API address").fill(API_URL);
  await page.getByLabel("Workspace token").fill("local-e2e-token");
  await page.getByRole("button", { name: /Open workspace/ }).click();
  await expect(page.getByRole("alert")).toContainText("different workspace");
  await expect(page.getByText(`Run ID: ${runId}`)).toHaveCount(0);
  await page.getByLabel("API address").fill(USABILITY_URL);
  let release!: () => void;
  const held = new Promise<void>(resolve => { release = resolve; });
  let observed!: () => void;
  const started = new Promise<void>(resolve => { observed = resolve; });
  await page.route("**/v1/capabilities", async route => {
    if (route.request().headers().authorization === "Bearer wrong-late-token") { observed(); await held; }
    await route.continue();
  });
  await page.getByLabel("Workspace token").fill("wrong-late-token");
  await page.getByRole("button", { name: /Open workspace/ }).click();
  await started;
  await page.getByLabel("Workspace token").fill("local-e2e-token");
  await page.getByRole("button", { name: /Open workspace/ }).click();
  await expect(page.getByText(`Run ID: ${runId}`)).toBeVisible();
  release();
  await expect(page.getByText(`Run ID: ${runId}`)).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
  await page.reload();
  await expect(page.getByText(`Run ID: ${runId}`)).toBeVisible();
});

test("reuses and revokes the local connection across independent tabs", async ({ context, page, request }) => {
  const api = `${API_URL}/v1`;
  const headers = { Authorization: "Bearer local-e2e-token" };
  const { workspace_id: workspaceId } = await (await request.get(`${api}/workspace`, { headers })).json();
  const events = await (await request.get(`${api}/events?limit=1000`, { headers })).json();
  const runId = events.find((event: { kind: string }) => event.kind === "run_completed").run_id;
  const link = `/#/w/${workspaceId}/run/${encodeURIComponent(runId)}`;
  await page.goto("/#workspace");
  await page.evaluate((url) => {
    localStorage.setItem("forecast-anything.workspace-session.v1", JSON.stringify({ url, token: "legacy-secret" }));
    sessionStorage.setItem("forecast-anything.workspace-session.v1", JSON.stringify({ token: "legacy-secret" }));
  }, API_URL);
  await page.goto(link);
  await page.reload();
  await expect.poll(() => page.evaluate(() => [localStorage.getItem("forecast-anything.workspace-session.v1"), sessionStorage.getItem("forecast-anything.workspace-session.v1")])).toEqual([null, null]);
  await page.getByLabel("API address").fill(API_URL);
  await page.getByLabel("Workspace token").fill("local-e2e-token");
  await page.getByRole("button", { name: /Open workspace/ }).click();
  await expect(page.getByText(`Run ID: ${runId}`)).toBeVisible();
  const cookies = await context.cookies(API_URL);
  const browserCookie = cookies.find(cookie => cookie.name.startsWith("fa_browser_"));
  expect(browserCookie?.httpOnly).toBeTruthy();
  expect(browserCookie?.value).toBeTruthy();
  expect(browserCookie?.value).not.toBe("local-e2e-token");
  const staleCookie = `${browserCookie!.name}=${browserCookie!.value}`;
  expect(await page.evaluate(() => JSON.stringify(localStorage))).not.toContain("local-e2e-token");
  const questionResponse = await request.post(`${api}/questions`, { headers, data: { key: "cross-tab-question", title: "Cross-tab question", meaning: "Forecast sales", source_ids: ["sales"], selection: { provider: "seasonal_naive", horizon: 1 } } });
  expect(questionResponse.status()).toBe(201);
  const questionId = (await questionResponse.json()).question_id;
  const secondLink = `/#/w/${workspaceId}/question/${encodeURIComponent(questionId)}`;
  const other = await context.newPage();
  const apiRequests: string[] = [];
  other.on("request", req => { if (req.url().startsWith(`${API_URL}/v1/`)) apiRequests.push(req.headers().authorization ?? ""); });
  await other.goto(secondLink);
  await expect(other.getByText(`Question ID: ${questionId}`)).toBeVisible({ timeout: 4000 });
  expect(apiRequests.length).toBeGreaterThan(0);
  expect(apiRequests.every(header => header === "")).toBeTruthy();
  expect(other.url()).not.toContain("local-e2e-token");
  await page.goto("/#workspace");
  // click() resolves when the click is dispatched, not when the revoke request has reached the API.
  // Wait for the server's answer, then for the UI state the console only sets after that answer.
  const [revoke] = await Promise.all([
    page.waitForResponse(response => response.request().method() === "POST" && response.url().endsWith("/v1/browser-session/revoke")),
    page.getByRole("button", { name: "Disconnect this browser" }).click(),
  ]);
  expect(revoke.status()).toBe(200);
  await expect(page.getByRole("button", { name: "Disconnect this browser" })).toHaveCount(0);
  const rejected = await request.get(`${api}/workspace`, { headers: { Origin: CONSOLE_URL, Cookie: staleCookie } });
  expect(rejected.status()).toBe(401);
  await expect(page.getByLabel("Workspace token")).toBeVisible();
  await expect(other.getByLabel("Workspace token")).toBeVisible();
  await other.reload();
  await expect(other.getByLabel("Workspace token")).toBeVisible();
  await expect(other.getByText(`Question ID: ${questionId}`)).toHaveCount(0);
});
