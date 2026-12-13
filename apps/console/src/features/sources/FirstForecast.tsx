import { useEffect, useRef, useState } from "react";
import type { ApiClient } from "../../api/client";
import type { Candidate, JobView, Snapshot, SourceRegistration } from "../../api/schema.generated";
import { formatUtc } from "../../format";

type Client = Pick<ApiClient, "getJob" | "getCandidate" | "getSnapshot" | "submitRun" | "getRun" | "refreshSource">;
type Props = { client: Client; registration: SourceRegistration; onRunReady: (runId: string) => void };
type Ready = { candidate: Candidate; snapshot: Snapshot; provider: string };
type Issued = { runId: string; series: string; value: number; unit: string; timestamp: string };

class FailedJobError extends Error {}

function wait(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal.aborted) { reject(new DOMException("Aborted", "AbortError")); return; }
    const timer = setTimeout(() => { signal.removeEventListener("abort", abort); resolve(); }, ms);
    function abort() { clearTimeout(timer); reject(new DOMException("Aborted", "AbortError")); }
    signal.addEventListener("abort", abort, { once: true });
  });
}

async function completedJob(client: Client, jobId: string, signal: AbortSignal): Promise<JobView> {
  for (let attempt = 0; attempt < 60; attempt += 1) {
    if (signal.aborted) throw new DOMException("Aborted", "AbortError");
    const job = await client.getJob(jobId);
    if (signal.aborted) throw new DOMException("Aborted", "AbortError");
    if (job.state === "completed") return job;
    if (job.state === "failed") throw new FailedJobError("The calculation failed. Try again.");
    await wait(500, signal);
  }
  throw new Error("The calculation is taking longer than expected. Try again later.");
}

function stringArray(value: unknown): string[] {
  return Array.isArray(value) && value.every((item) => typeof item === "string") ? value : [];
}

function requestKey(prefix: string): string {
  const id = globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`;
  return `${prefix}:${id}`;
}

function targetIsFuture(candidate: Candidate, snapshot: Snapshot, sourceId: string): boolean {
  const forecast = candidate.graph.nodes.find((node) => node.node_id === "forecast" && node.kind === "forecast");
  const source = candidate.graph.nodes.find((node) => node.node_id === forecast?.config.history && node.kind === "source");
  const series = stringArray(source?.config.series_ids);
  const frequency = typeof forecast?.config.frequency === "string" ? /^(\d+)([hd])$/.exec(forecast.config.frequency) : null;
  const asOf = Date.parse(snapshot.as_of);
  const now = Date.now();
  if (!forecast || !source || source.config.source_id !== sourceId || !series.length || !frequency || !Number.isFinite(asOf)) return false;
  const amount = Number(frequency[1]);
  if (!Number.isSafeInteger(amount) || amount <= 0) return false;
  const step = amount * (frequency[2] === "d" ? 86_400_000 : 3_600_000);
  return series.every((id) => {
    const times = snapshot.observations.filter((observation) => observation.series_id === id).map((observation) => Date.parse(observation.event_time));
    if (!times.length || times.some((time) => !Number.isFinite(time))) return false;
    const latest = times.reduce((current, time) => Math.max(current, time), -Infinity);
    return latest <= asOf && latest + step > Math.max(asOf, now);
  });
}

export function FirstForecast({ client, registration, onRunReady }: Props) {
  const [currentRegistration, setCurrentRegistration] = useState(registration);
  const [ready, setReady] = useState<Ready>();
  const [status, setStatus] = useState("Looking for a proposal for this source…");
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);
  const [retry, setRetry] = useState(0);
  const [canRefresh, setCanRefresh] = useState(false);
  const [issuedForecast, setIssuedForecast] = useState<Issued>();
  const active = useRef<AbortController | undefined>(undefined);
  const refreshKey = useRef<string | undefined>(undefined);
  const runKey = useRef<string | undefined>(undefined);

  // biome-ignore lint/correctness/useExhaustiveDependencies: reset only when the registration changes identity, not on every new object
  useEffect(() => {
    setCurrentRegistration(registration);
  }, [registration.job_id, registration.epoch_id, registration.source_id, registration.revision]);

  useEffect(() => {
    const controller = new AbortController();
    active.current = controller;
    runKey.current = undefined;
    setReady(undefined);
    setIssuedForecast(undefined);
    setError(undefined);
    setBusy(false);
    setCanRefresh(false);
    setStatus("Looking for a proposal for this source…");
    async function prepare() {
      try {
        const job = await completedJob(client, currentRegistration.job_id, controller.signal);
        setCanRefresh(true);
        const ids = stringArray(job.result?.candidate_ids);
        const snapshotIds = stringArray(job.result?.source_snapshot_ids);
        if (snapshotIds.length !== 1) { setStatus("No data ready for this source."); return; }
        const [snapshot, candidates] = await Promise.all([
          client.getSnapshot(snapshotIds[0]),
          Promise.all(ids.map((id) => client.getCandidate(id))),
        ]);
        if (controller.signal.aborted) return;
        const candidate = candidates.find((item) => item.template_id === "expected_deviation" && item.executable === true
          && item.epoch_id === currentRegistration.epoch_id && item.source_ids.length === 1 && item.source_ids[0] === currentRegistration.source_id
          && item.graph.nodes.some((node) => node.node_id === "forecast" && node.kind === "forecast" && typeof node.config.provider === "string" && node.config.horizon === 1));
        if (!candidate || snapshot.snapshot_id !== snapshotIds[0]) { setStatus("No forecast is available for this source."); return; }
        if (!targetIsFuture(candidate, snapshot, currentRegistration.source_id)) { setStatus("Data is too old for a future forecast: refresh the source and check the device clock."); return; }
        const provider = candidate.graph.nodes.find((node) => node.node_id === "forecast")!.config.provider as string;
        setReady({ candidate, snapshot, provider });
        setStatus("Proposal ready.");
      } catch (reason) {
        if (!controller.signal.aborted) {
          setStatus("The forecast could not be prepared.");
          setCanRefresh(true);
          setError(reason instanceof Error ? reason.message : "Try again later.");
        }
      }
    }
    void prepare();
    return () => controller.abort();
  }, [client, currentRegistration.job_id, currentRegistration.epoch_id, currentRegistration.source_id, retry]);

  async function refresh() {
    if (busy || !active.current) return;
    const signal = active.current.signal;
    setBusy(true);
    setError(undefined);
    setStatus("Refreshing data…");
    try {
      refreshKey.current ??= requestKey("source-refresh");
      const updated = await client.refreshSource(currentRegistration.source_id, refreshKey.current);
      if (signal.aborted) return;
      if (updated.source_id !== currentRegistration.source_id) throw new Error("The source could not be refreshed.");
      refreshKey.current = undefined;
      setCurrentRegistration(updated);
    } catch (reason) {
      if (!signal.aborted) {
        setStatus("The data was not refreshed.");
        setError(reason instanceof Error ? reason.message : "Try again later.");
      }
    } finally {
      if (!signal.aborted) setBusy(false);
    }
  }

  async function calculate() {
    if (!ready || busy || !active.current) return;
    const signal = active.current.signal;
    if (!targetIsFuture(ready.candidate, ready.snapshot, currentRegistration.source_id)) {
      setReady(undefined);
      setStatus("Data is too old for a future forecast: refresh the source and check the device clock.");
      return;
    }
    setBusy(true);
    setError(undefined);
    setStatus("Calculating the forecast…");
    try {
      runKey.current ??= requestKey("first-forecast");
      const submitted = await client.submitRun({
        kind: "run", key: runKey.current, graph: ready.candidate.graph,
        snapshot_ids: { [currentRegistration.source_id]: ready.snapshot.snapshot_id }, as_of: ready.snapshot.as_of,
      });
      const finished = await completedJob(client, submitted.job_id, signal);
      const runId = finished.result?.run_id;
      if (typeof runId !== "string") throw new Error("The forecast could not be recorded.");
      const run = await client.getRun(runId);
      if (signal.aborted) return;
      const forecast = run.results.forecast;
      const issued = Date.parse(run.as_of);
      const value = forecast?.point?.[0]?.[0];
      if (run.run_id !== runId || run.state !== "completed" || run.graph_id !== ready.candidate.graph.graph_id
        || !run.snapshot_ids.includes(ready.snapshot.snapshot_id) || issued !== Date.parse(ready.snapshot.as_of)
        || forecast?.provider_id !== ready.provider || forecast.series_ids.length !== 1 || forecast.units.length !== 1
        || forecast.timestamps.length !== 1 || forecast.point?.length !== 1 || forecast.point[0]?.length !== 1
        || typeof value !== "number" || !Number.isFinite(value) || !Number.isFinite(issued)
        || forecast.timestamps.some((time) => !Number.isFinite(Date.parse(time)) || Date.parse(time) <= Math.max(issued, Date.now()))) {
        throw new Error("The calculation did not produce a verifiable future forecast.");
      }
      setIssuedForecast({ runId, series: forecast.series_ids[0], value, unit: forecast.units[0], timestamp: forecast.timestamps[0] });
      setStatus("Forecast ready: the details are in the Observatory below.");
      onRunReady(runId);
    } catch (reason) {
      if (!signal.aborted) {
        if (reason instanceof FailedJobError) runKey.current = undefined;
        setStatus("The forecast was not completed.");
        setError(reason instanceof Error ? reason.message : "Try again later.");
      }
    } finally {
      if (!signal.aborted) setBusy(false);
    }
  }

  return <section className="first-forecast" aria-labelledby="first-forecast-title">
    <div>
      <h2 id="first-forecast-title">The first forecast</h2>
      <p>An initial estimate for the next interval, calculated by the model named in the proposal. It is provisional and not yet evaluated against real data.</p>
      {ready && <p>Model: {ready.provider}</p>}
      {ready && <p className="first-forecast-meta">Source {currentRegistration.source_id} · data available as of {formatUtc(ready.snapshot.as_of)}</p>}
      {issuedForecast && <div className="first-forecast-result" role="group" aria-label="Initial forecast">
        <p className="first-forecast-value"><strong>{issuedForecast.value}</strong> {issuedForecast.unit}</p>
        <p>{issuedForecast.series} · {formatUtc(issuedForecast.timestamp)}</p>
      </div>}
    </div>
    <div className="first-forecast-action">
      <p role="status">{status}</p>
      {error && <p role="alert">{error}</p>}
      {!ready && error && <button type="button" className="button button-dark" onClick={() => setRetry((value) => value + 1)}>Retry</button>}
      {ready && !issuedForecast && <button type="button" className="button button-dark" onClick={() => void calculate()} disabled={busy}>{busy ? "Calculating…" : "Calculate the first forecast"}</button>}
      {canRefresh && <button type="button" className="first-forecast-refresh" onClick={() => void refresh()} disabled={busy}>Refresh data</button>}
      {/* biome-ignore lint/a11y/useValidAnchor: the target is a real fragment; the handler opens the run before moving focus */}
      {issuedForecast && <a href="#run-details-title" onClick={(event) => { event.preventDefault(); onRunReady(issuedForecast.runId); }}>Go to details</a>}
    </div>
  </section>;
}
