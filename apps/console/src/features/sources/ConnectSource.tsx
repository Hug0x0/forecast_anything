import { useEffect, useMemo, useRef, useState } from "react";
import type { ApiClient } from "../../api/client";
import { SourceMappingForm } from "./SourceMappingForm";
import { ApiError } from "../../api/client";
import type { SourceProfile, SourceRegistration, SourceSpec } from "../../api/schema.generated";

type SourceClient = Pick<ApiClient, "inspectSource" | "previewSource" | "saveSource"> & Partial<Pick<ApiClient, "getSourceConfiguration">>;
type Props = { client: SourceClient; sourceId: string; onActivated?: (registration: SourceRegistration) => void; onDraftChange?: () => void };

const clarificationLabels: Record<string, string> = {
  event_time: "Observation date needs clarification",
  value: "Value needs clarification",
  available_at: "Data availability needs clarification",
  revision: "Data revision needs clarification",
  series_id: "Series identity needs clarification",
  unit: "Unit needs clarification",
  frequency: "Frequency needs clarification",
  timezone: "Time zone needs clarification",
  calendar: "Calendar needs clarification",
  missing_values: "Missing values need clarification",
  operational_limit: "Operational limit needs clarification",
};

const initialMapping = {
  event_time: "",
  value: "",
  available_at: "",
  revision: { constant: "" },
  series_id: { constant: "" },
  unit: { constant: "" },
  frequency: { constant: "" },
  timezone: { constant: "" },
  calendar: { constant: "gregorian" },
  missing_values: { constant: [""] },
};

function errorCode(error: unknown): string {
  if (error instanceof ApiError) return error.code;
  if (error instanceof Error) return error.message;
  return "request_failed";
}

function sheetList(error: unknown): string {
  const details = error instanceof ApiError ? error.details : undefined;
  const sheets = details && typeof details === "object" && "sheets" in details ? details.sheets : undefined;
  return Array.isArray(sheets) && sheets.length > 0 ? `: ${sheets.join(", ")}` : "";
}

const locationHelp: Record<SourceSpec["kind"], string> = {
  csv: "CSV path visible to the server, for example /data/sales.csv. Uploading from the browser is not available yet.",
  excel: "Excel path visible to the server, for example /data/sales.xlsx. Old .xls and password-protected files are not supported.",
  parquet: "Parquet path visible to the server, for example /data/sales.parquet. The server and worker need the parquet extra.",
  http_json: "HTTP JSON URL reachable from the service.",
  public: "Named public series configured through the API.",
  google_sheets: "Enter the spreadsheet ID and tab ID as spreadsheet_id/gid, for example fictional_order_sheet/0. The sheet must be readable without signing in.",
};

const sourceErrorHelp: Record<string, string> = {
  invalid_sheets_location: "Enter the spreadsheet ID and its numeric tab ID as spreadsheet_id/gid.",
  sheets_invalid_export_or_tab: "Google Sheets refused the export. Check that the numeric tab ID exists.",
  sheets_access_denied_or_missing: "The spreadsheet is unavailable. Check its ID and make sure it can be opened without signing in.",
  unexpected_sheets_response: "Google Sheets did not return an Excel file. Check that the spreadsheet can be opened without signing in.",
  sheets_export_has_several_tabs: "The export contains data from several tabs. Check that the spreadsheet ID and tab ID export a single tab.",
  invalid_excel_header: "Use a single table with unique, nonempty column names. Set Header row if a title precedes the table.",
};

function errorMessage(error: unknown): string {
  const code = errorCode(error);
  const details = error instanceof ApiError ? error.details : undefined;
  if (details && typeof details === "object" && "reason" in details && typeof details.reason === "string" && Object.hasOwn(sourceErrorHelp, details.reason)) return sourceErrorHelp[details.reason];
  if (code === "unauthorized") return "Session is not valid: check the workspace token.";
  if (code === "source_not_found" || code === "not_found") return "Source is not registered yet.";
  if (error instanceof ApiError && error.details && typeof error.details === "object" && "reason" in error.details && error.details.reason === "parquet_extra_required") {
    return "Install forecast-anything[parquet] on the server and worker to read Parquet files.";
  }
  if (code === "unresolved_source_mapping") return "Resolve the fields listed before activating the source.";
  if (code === "source_sheet_required") return `The workbook has several sheets. Write the one to read in the Sheet field${sheetList(error)}.`;
  if (code === "source_sheet_not_found") return `The workbook has no sheet with that name${sheetList(error)}.`;
  return "The request could not be completed. The entered data is still available.";
}

const unauthorizedMessage = errorMessage(new Error("unauthorized"));

export function ConnectSource({ client, sourceId, onActivated, onDraftChange }: Props) {
  const [kind, setKind] = useState<SourceSpec["kind"]>("csv");
  const [location, setLocation] = useState("");
  const [refreshSeconds, setRefreshSeconds] = useState("3600");
  const [mappingText, setMappingText] = useState(JSON.stringify(initialMapping, null, 2));
  const [profile, setProfile] = useState<SourceProfile>();
  const [error, setError] = useState<string>();
  const [message, setMessage] = useState<string>();
  const [busy, setBusy] = useState(false);
  const [hasSecret, setHasSecret] = useState(false);
  const draftVersion = useRef(0);
  const workspaceVersion = useRef(0);
  const requestVersion = useRef(0);

  useEffect(() => {
    let active = true;
    workspaceVersion.current += 1;
    requestVersion.current += 1;
    const version = ++draftVersion.current;
    setProfile(undefined);
    setMessage(undefined);
    setError(undefined);
    setBusy(false);
    setLocation(""); setKind("csv"); setRefreshSeconds("3600"); setMappingText(JSON.stringify(initialMapping, null, 2)); setHasSecret(false);
    if (client.getSourceConfiguration) void client.getSourceConfiguration(sourceId).then(config => {
      if (!active || version !== draftVersion.current) return;
      setKind(config.kind); setLocation(config.location); setRefreshSeconds(String(config.refresh_seconds));
      setMappingText(JSON.stringify(config.mapping, null, 2)); setHasSecret(config.has_secret_ref);
    }).catch(() => undefined);
    client.inspectSource(sourceId).then((loaded) => {
      if (!active || version !== draftVersion.current) return;
      setProfile(loaded);
      if (!client.getSourceConfiguration) setMappingText(JSON.stringify(loaded.proposed_mapping, null, 2));
    }).catch((reason: unknown) => {
      const code = errorCode(reason);
      if (!active || (version !== draftVersion.current && code !== "unauthorized") || ["source_not_found", "not_found"].includes(code)) return;
      setError(errorMessage(reason));
    });
    return () => { active = false; workspaceVersion.current += 1; };
  }, [client, sourceId]);

  const unresolved = profile?.unresolved ?? [];
  const parsedMapping = useMemo(() => {
    try {
      const value: unknown = JSON.parse(mappingText);
      if (!value || Array.isArray(value) || typeof value !== "object") throw new Error();
      return value as SourceSpec["mapping"];
    } catch {
      return undefined;
    }
  }, [mappingText]);
  const mappingError = parsedMapping ? undefined : "Enter a valid JSON mapping.";

  function changedDraft() {
    draftVersion.current += 1;
    setProfile(undefined);
    setMessage(undefined);
    setError((current) => current === unauthorizedMessage ? current : undefined);
    onDraftChange?.();
  }

  function changeMapping(value: string) {
    setMappingText(value);
    changedDraft();
  }

  function sourceSpec(): SourceSpec | undefined {
    const refresh = Number(refreshSeconds);
    if (hasSecret || !location.trim() || !Number.isInteger(refresh) || refresh <= 0 || !parsedMapping) return undefined;
    return {
      source_id: sourceId,
      kind,
      location: location.trim(),
      refresh_seconds: refresh,
      mapping: parsedMapping,
    };
  }

  async function preview() {
    const spec = sourceSpec();
    if (!spec) return;
    const version = draftVersion.current;
    const workspace = workspaceVersion.current;
    const request = ++requestVersion.current;
    const isCurrentRequest = () => workspace === workspaceVersion.current && request === requestVersion.current;
    setBusy(true);
    setError(undefined);
    setMessage(undefined);
    try {
      const result = await client.previewSource(spec);
      if (!isCurrentRequest() || version !== draftVersion.current) return;
      setProfile(result);
      setMessage("Profile ready for review.");
    } catch (reason) {
      if (isCurrentRequest() && (version === draftVersion.current || errorCode(reason) === "unauthorized")) setError(errorMessage(reason));
    } finally {
      if (isCurrentRequest()) setBusy(false);
    }
  }

  async function activate() {
    const spec = sourceSpec();
    if (!spec || !profile || profile.unresolved.length > 0) return;
    const version = draftVersion.current;
    const workspace = workspaceVersion.current;
    const request = ++requestVersion.current;
    const isCurrentRequest = () => workspace === workspaceVersion.current && request === requestVersion.current;
    setBusy(true);
    setError(undefined);
    setMessage(undefined);
    try {
      const registration = await client.saveSource(spec);
      if (!isCurrentRequest() || version !== draftVersion.current) return;
      const persisted = await client.inspectSource(sourceId);
      if (!isCurrentRequest() || version !== draftVersion.current) return;
      setProfile(persisted);
      if (persisted.unresolved.length > 0) {
        setError("The saved profile still needs clarification. The source is not ready to use.");
      } else {
        setMessage("Source active. Profile re-read from the service.");
        onActivated?.(registration);
      }
    } catch (reason) {
      if (isCurrentRequest() && (version === draftVersion.current || errorCode(reason) === "unauthorized")) setError(errorMessage(reason));
    } finally {
      if (isCurrentRequest()) setBusy(false);
    }
  }

  return (
    <section aria-labelledby="connect-source-title">
      <h2 id="connect-source-title">Connect a source</h2>
      <p>Check how the data is interpreted before activating updates.</p>
      {hasSecret && <p>This source uses a credential configured by the operator. Editing from this view is disabled to preserve it.</p>}
      <form onSubmit={(event) => { event.preventDefault(); void preview(); }}>
        <label>
          Source type
          <select value={kind} onChange={(event) => { setKind(event.target.value as SourceSpec["kind"]); changedDraft(); }}>
            <option value="csv">CSV</option>
            <option value="excel">Excel</option>
            <option value="parquet">Parquet</option>
            <option value="http_json">HTTP JSON</option>
            <option value="google_sheets">Google Sheets</option>
          </select>
        </label>
        <label>
          Path or URL
          <input aria-describedby="source-location-help" autoComplete="off" value={location} onChange={(event) => { setLocation(event.target.value); changedDraft(); }} />
        </label>
        <p id="source-location-help">{locationHelp[kind]}</p>
        <label>
          Refresh every (seconds)
          <input inputMode="numeric" type="number" min="1" value={refreshSeconds} onChange={(event) => { setRefreshSeconds(event.target.value); changedDraft(); }} />
        </label>
        {parsedMapping && <SourceMappingForm mapping={parsedMapping} kind={kind} columns={Object.keys(profile?.fields ?? {})} onChange={(mapping) => changeMapping(JSON.stringify(mapping, null, 2))} />}
        <details className="advanced-mapping">
          <summary>Advanced mapping</summary>
          <p>Edit the full JSON for numeric constants, typed markers and extensions.</p>
          <label>
            JSON mapping
            <textarea rows={12} spellCheck={false} value={mappingText} onChange={(event) => changeMapping(event.target.value)} />
          </label>
        </details>
        {mappingError && <p role="alert">{mappingError}</p>}
        <button type="submit" disabled={busy || !sourceSpec()}>{busy ? "Working…" : "Analyze source"}</button>
      </form>

      {error && <p role="alert">{error}</p>}
      {message && <p role="status">{message}</p>}
      {profile && (
        <div aria-live="polite">
          <h3>Preview: {profile.source_id}</h3>
          {unresolved.length > 0 ? (
            <div>
              <h4>Clarification needed</h4>
              <ul>{unresolved.map((field) => {
                const suggestion = profile.proposed_mapping[field];
                return <li key={field}>
                  {clarificationLabels[field] ?? `${field} needs clarification`}
                  {typeof suggestion === "string" && <span> Possible column: <code>{suggestion}</code>. Check it in the mapping, then analyze again.</span>}
                </li>;
              })}</ul>
            </div>
          ) : <p>Profile ready.</p>}
          <h4>Fields found</h4>
          {Object.keys(profile.fields).length === 0 ? <p>No fields detected in the sample.</p> : (
            <ul>{Object.entries(profile.fields).map(([name, field]) => <li key={name}>{name} — {field.data_type}{field.nullable ? ", may be missing" : ""}</li>)}</ul>
          )}
          {profile.assumptions.length > 0 && <><h4>Assumptions and limits</h4><ul>{profile.assumptions.map((assumption) => <li key={assumption}>{assumption}</li>)}</ul></>}
          {(profile.sample_rows?.length ?? 0) > 0 && <details><summary>Sample rows</summary><pre>{JSON.stringify(profile.sample_rows ?? [], null, 2)}</pre></details>}
        </div>
      )}
      <button type="button" onClick={() => void activate()} disabled={busy || !profile || unresolved.length > 0 || !sourceSpec()}>
        {busy ? "Working…" : "Activate source"}
      </button>
    </section>
  );
}
