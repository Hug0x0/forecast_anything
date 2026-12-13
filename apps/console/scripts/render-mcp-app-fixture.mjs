// Renders the built MCP App view in headless Chromium against a fake host that
// speaks the MCP Apps JSON-RPC handshake and serves synthetic fixtures. It saves
// screenshots and the exported PNG, and reports the tool calls, the opened links
// and any network request the view made. It touches no workspace.
//
//   npm run build:mcp-app
//   node scripts/render-mcp-app-fixture.mjs /absolute/output/folder
import { mkdir, readFile } from "node:fs/promises";
import { join, resolve } from "node:path";
import { chromium } from "@playwright/test";

const outputDir = process.argv[2];
if (!outputDir?.startsWith("/")) throw new Error("Pass an absolute output folder.");
await mkdir(outputDir, { recursive: true });

const root = new URL("../", import.meta.url).pathname;
const viewHtml = await readFile(resolve(root, "../../src/forecast_anything/mcp_adapter/ui_dist/context.html"), "utf8");
const fixture = async name => JSON.parse(await readFile(resolve(root, "src/mcp-app/fixtures", name), "utf8"));
const reportPresentation = await fixture("report-presentation.json");
const reportPages = [await fixture("report-forecasts-page-1.json"), await fixture("report-forecasts-page-2.json")];
const runPresentation = await fixture("run-presentation.json");
const questionPresentation = await fixture("question-presentation.json");

const browserOrigin = "http://127.0.0.1:4173";
const workspace = "a".repeat(32);
const scenarios = {
  report: {
    data: { kind: "report", browser_link: { url: `${browserOrigin}/#/w/${workspace}/report/${reportPresentation.summary.report_id}`, workspace_id: workspace, resource_id: reportPresentation.summary.report_id }, presentation: reportPresentation },
    widths: [1440, 390],
  },
  run: {
    data: { kind: "run", browser_link: { url: `${browserOrigin}/#/w/${workspace}/run/${runPresentation.run_id}`, workspace_id: workspace, resource_id: runPresentation.run_id }, presentation: runPresentation },
    widths: [1440, 390],
  },
  question: {
    data: { kind: "question", browser_link: null, presentation: questionPresentation },
    widths: [1440],
  },
};

// The host half of the handshake. It runs in the page, not in the view.
function installFakeHost() {
  const frame = document.getElementById("view");
  window.__opened = [];
  window.__calls = [];
  const send = message => frame.contentWindow.postMessage({ jsonrpc: "2.0", ...message }, "*");
  window.addEventListener("message", event => {
    if (event.source !== frame.contentWindow) return;
    const message = event.data;
    if (message?.jsonrpc !== "2.0") return;
    const reply = result => send({ id: message.id, result });
    if (message.method === "ui/initialize") {
      reply({ protocolVersion: message.params.protocolVersion, hostInfo: { name: "fake-host", version: "1.0.0" }, hostCapabilities: {}, hostContext: { theme: "light", displayMode: "inline", platform: "web" } });
    } else if (message.method === "ui/notifications/initialized") {
      send({ method: "ui/notifications/tool-result", params: { content: [{ type: "text", text: "fixture" }], structuredContent: window.__envelope, isError: false } });
    } else if (message.method === "tools/call") {
      const { name, arguments: args = {} } = message.params;
      window.__calls.push(`${name} offset=${args.offset} partition=${args.partition}`);
      const page = window.__pages[args.offset === 0 ? 0 : 1];
      if (name === "get_backtest_forecasts" && page) {
        reply({ content: [{ type: "text", text: "page" }], structuredContent: { ok: true, data: page }, isError: false });
      } else {
        reply({ content: [{ type: "text", text: "unavailable" }], structuredContent: { ok: false, code: "not_found" }, isError: true });
      }
    } else if (message.method === "ui/open-link") {
      window.__opened.push(message.params.url);
      reply({});
    } else if (message.id !== undefined) {
      reply({});
    }
  });
}

const pngSize = buffer => ({ width: buffer.readUInt32BE(16), height: buffer.readUInt32BE(20) });

const browser = await chromium.launch({ headless: true });
const report = { files: {}, requests: [], console: [] };
try {
  for (const [name, scenario] of Object.entries(scenarios)) {
    for (const width of scenario.widths) {
      const context = await browser.newContext({ viewport: { width, height: 900 }, deviceScaleFactor: 1 });
      await context.grantPermissions(["clipboard-read", "clipboard-write"]).catch(() => undefined);
      const page = await context.newPage();
      page.on("console", message => { if (message.type() === "error" || message.type() === "warning") report.console.push(`${name}-${width}: ${message.text()}`); });
      page.on("pageerror", error => report.console.push(`${name}-${width} pageerror: ${error.message}`));
      page.on("request", request => { if (!/^(about|data|blob):/.test(request.url())) report.requests.push(`${name}-${width}: ${request.url()}`); });
      await page.setContent('<!doctype html><html><body style="margin:0"><iframe id="view" allow="clipboard-write" style="border:0;width:100%;height:900px"></iframe></body></html>');
      await page.evaluate(installFakeHost);
      await page.evaluate(({ envelope, pages }) => { window.__envelope = envelope; window.__pages = pages; }, { envelope: { ok: true, data: scenario.data }, pages: reportPages });
      await page.evaluate(html => { document.getElementById("view").srcdoc = html; }, viewHtml);

      const frame = page.frameLocator("#view");
      await frame.locator("h1, [role=alert]").first().waitFor({ timeout: 15000 });
      if (name === "report") await frame.locator("figure svg").first().waitFor({ timeout: 15000 });
      const contentFrame = await (await page.locator("#view").elementHandle()).contentFrame();
      const height = await contentFrame.evaluate(() => document.documentElement.scrollHeight);
      await page.setViewportSize({ width, height: height + 8 });
      await page.locator("#view").evaluate((element, px) => { element.style.height = `${px}px`; }, height);
      await page.waitForTimeout(300);
      const shot = join(outputDir, `${name}-${width}.png`);
      await page.screenshot({ path: shot, fullPage: true });
      report.files[`${name}-${width}`] = shot;

      if (name === "report" && width === 1440) {
        const [download] = await Promise.all([
          page.waitForEvent("download", { timeout: 15000 }).catch(() => null),
          frame.getByRole("button", { name: "Save as image" }).click(),
        ]);
        if (download) {
          const exported = join(outputDir, "report-export.png");
          await download.saveAs(exported);
          const buffer = await readFile(exported);
          report.files.exportedPng = { path: exported, ...pngSize(buffer), bytes: buffer.length, suggestedFilename: download.suggestedFilename() };
        } else {
          report.files.exportedPng = "no download event";
        }
        await page.waitForTimeout(500);
        await frame.getByRole("button", { name: "Copy image" }).click();
        await page.waitForTimeout(1200);
        report.copyStatus = await frame.locator("[role=status].status").textContent();
        await frame.getByRole("button", { name: "Open in browser" }).click();
        await page.waitForTimeout(200);
        report.openedUrls = await page.evaluate(() => window.__opened);
        report.toolCalls = await page.evaluate(() => window.__calls);
      }
      await context.close();
    }
  }
} finally {
  await browser.close();
}
console.log(JSON.stringify(report, null, 2));
