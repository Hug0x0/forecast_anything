import { useEffect, useState } from "react";
import type { ApiClient } from "../../api/client";
import type { SourceView } from "../../api/schema.generated";

const sourceLabels: Record<SourceView["kind"], string> = {
  csv: "CSV",
  excel: "Excel",
  parquet: "Parquet",
  http_json: "HTTP JSON",
  public: "Public series",
  google_sheets: "Google Sheets",
};

export function SourcesCatalog({ client, reloadKey, onSelect }: { client: ApiClient; reloadKey: number; onSelect: (id: string) => void }) {
  const [sources, setSources] = useState<SourceView[]>();
  const [error, setError] = useState<string>();
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    let active = true;
    setSources(undefined); setError(undefined);
    void client.getSources().then((values) => { if (active) setSources(values); }, (reason: unknown) => { if (active) setError(reason instanceof Error ? reason.message : "Try again later."); });
    return () => { active = false; };
  }, [client, reloadKey, retry]);
  return <section className="source-catalog" aria-labelledby="source-catalog-title"><h2 id="source-catalog-title">Registered sources</h2>
    {error ? <div><p role="alert">Sources unavailable: {error}</p><button type="button" className="text-button" onClick={() => setRetry((value) => value + 1)}>Retry source list</button></div> : sources === undefined ? <p role="status">Loading sources…</p> : sources.length === 0 ? <p className="muted">No source connected. Start with the form below.</p> : <ul>{sources.map((source) => <li key={source.source_id}><div><strong>{source.source_id}</strong><span>{sourceLabels[source.kind]} · every {source.refresh_seconds} s</span></div><button type="button" className="text-button" aria-label={`Open ${source.source_id}`} onClick={() => onSelect(source.source_id)}>Open <span aria-hidden="true">↗</span></button></li>)}</ul>}
  </section>;
}
