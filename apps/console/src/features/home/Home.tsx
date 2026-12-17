import { useEffect, useRef, useState } from "react";
import type { ApiClient } from "../../api/client";
import type { RunRecord, SourceRegistration, SourceView } from "../../api/schema.generated";
import { FirstForecast } from "../sources/FirstForecast";
import { formatUtc } from "../../format";

type Props = { client?: ApiClient; onRunReady: (id: string) => void; reloadKey?: number; active?: boolean };
const message = (reason: unknown) => reason instanceof Error ? reason.message : "Try again later.";

export function Home({ client, onRunReady, reloadKey = 0, active = true }: Props) {
  const [sources, setSources] = useState<SourceView[]>();
  const [runs, setRuns] = useState<RunRecord[]>();
  const [sourceError, setSourceError] = useState<string>();
  const [historyError, setHistoryError] = useState<string>();
  const [refreshError, setRefreshError] = useState<string>();
  const [selected, setSelected] = useState("");
  const [registration, setRegistration] = useState<SourceRegistration>();
  const [busy, setBusy] = useState(false);
  const [retry, setRetry] = useState(0);
  const generation = useRef(0);
  const refreshKey = useRef<{ source: string; key: string } | undefined>(undefined);
  useEffect(() => {
    generation.current += 1;
    setSources(undefined); setRuns(undefined); setSourceError(undefined); setHistoryError(undefined);
    setRegistration(undefined); setRefreshError(undefined); setSelected(""); setBusy(false); refreshKey.current = undefined;
    return () => { generation.current += 1; };
  }, [client]);
  useEffect(() => {
    let current = true;
    if (client && active) {
      setSourceError(undefined); setHistoryError(undefined);
      void client.getSources().then((values) => {
        if (current) { setSources(values); setSelected((previous) => values.some((source) => source.source_id === previous) ? previous : values[0]?.source_id ?? ""); }
      }, (reason: unknown) => { if (current) setSourceError(message(reason)); });
      void client.getRecentRuns(4).then((values) => {
        if (current) setRuns(values);
      }, (reason: unknown) => { if (current) setHistoryError(message(reason)); });
    }
    return () => { current = false; };
  }, [client, retry, reloadKey, active]);
  async function prepare() {
    if (!client || !selected || busy) return;
    const version = generation.current;
    const source = selected;
    if (refreshKey.current?.source !== source) refreshKey.current = { source, key: `source-refresh:${globalThis.crypto.randomUUID()}` };
    setBusy(true); setRefreshError(undefined); setRegistration(undefined);
    try {
      const value = await client.refreshSource(source, refreshKey.current.key);
      if (generation.current !== version) return;
      if (value.source_id !== source) throw new Error("The response does not match the selected source.");
      refreshKey.current = undefined; setRegistration(value);
    } catch (reason) { if (generation.current === version) setRefreshError(message(reason)); }
    finally { if (generation.current === version) setBusy(false); }
  }
  return <div className="home-content">
    <section className="forecast-start" aria-labelledby="start-title">
      <div className="section-heading"><h2 id="start-title">New forecast</h2></div>

      {!client ? <div className="start-empty"><p>Connect your core to start forecasting with your data.</p><a className="button button-dark" href="#workspace">Set up the workspace <span aria-hidden="true">↗</span></a></div> : <>
        {sourceError ? <div><p role="alert">Sources unavailable: {sourceError}</p><button type="button" className="text-button" onClick={() => setRetry((value) => value + 1)}>Try loading again</button></div> : sources === undefined ? <p role="status">Loading sources…</p> : sources.length === 0 ? <div className="start-empty"><p>No source connected.</p><a className="button button-dark" href="#sources">Connect a source <span aria-hidden="true">↗</span></a></div> : <div className="forecast-source-control">
          <label>Registered source<select value={selected} disabled={busy} onChange={(event) => { setSelected(event.target.value); setRegistration(undefined); setRefreshError(undefined); refreshKey.current = undefined; }}>{sources.map((source) => <option key={source.source_id} value={source.source_id}>{source.source_id}</option>)}</select></label>
          <button type="button" className="button button-dark" disabled={busy || !selected} onClick={() => void prepare()}>{busy ? "Refreshing source…" : "Prepare forecast"}</button>
        </div>}
        {refreshError && <p role="alert">{refreshError}</p>}
        {!registration && sources && sources.length > 0 && <p className="muted">You can review the proposal before it runs.</p>}
      </>}
    </section>
    {client && registration && <FirstForecast key={registration.job_id} client={client} registration={registration} onRunReady={onRunReady} />}
    <div className="home-secondary">
      <section className="recent-forecasts" aria-labelledby="recent-title"><div className="section-heading"><h2 id="recent-title">Recent forecasts</h2><a href="#observatory">Observatory <span aria-hidden="true">↗</span></a></div>
        {!client ? <p className="empty-copy">Forecasts recorded in the workspace will appear here.</p> : historyError ? <div><p role="alert">History unavailable: {historyError}</p><button type="button" className="text-button" onClick={() => setRetry((value) => value + 1)}>Try loading history again</button></div> : runs === undefined ? <p role="status">Loading history…</p> : runs.length === 0 ? <p className="empty-copy">No forecasts recorded yet.</p> : <ul className="recent-run-list">{runs.map((run) => {
          const forecast = run.results.forecast ?? run.results.model ?? Object.values(run.results)[0];
          return <li key={run.run_id}><button type="button" className="run-row" data-run-id={run.run_id} onClick={() => onRunReady(run.run_id)}><span><strong>{forecast?.series_ids.join(", ") || run.run_id}</strong><span className="muted">{formatUtc(run.as_of)} · {run.scenario_id ? "Scenario" : "Evaluation details"}</span></span><span className="run-row-value">{forecast?.point?.[0]?.[0] ?? "—"} <small>{forecast?.units[0]}</small><span aria-hidden="true"> ↗</span></span></button></li>;
        })}</ul>}
      </section>
      <aside className="method-note"><h2>From data to evaluation</h2><ol><li><strong>Connect</strong><span>CSV, Excel or Parquet readable by the server, or HTTP JSON.</span></li><li><strong>Forecast</strong><span>A first seasonal estimate, still provisional.</span></li><li><strong>Evaluate</strong><span>Results, original data and Future Graph.</span></li></ol><a href="#sources">Manage sources <span aria-hidden="true">↗</span></a></aside>
    </div>
  </div>;
}
