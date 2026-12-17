import { useId } from "react";
import type { SourceSpec } from "../../api/schema.generated";

type Mapping = NonNullable<SourceSpec["mapping"]>;
type Props = { mapping: Mapping; kind: SourceSpec["kind"]; columns?: string[]; onChange: (mapping: Mapping) => void };
const roles = [
  ["event_time", "Observation date"], ["value", "Value"], ["available_at", "Available from"],
  ["series_id", "Series"], ["unit", "Unit"], ["revision", "Revision"],
] as const;
function constant(value: unknown): unknown {
  return value && typeof value === "object" && "constant" in value ? value.constant : undefined;
}
function text(value: unknown): string {
  return value === undefined || value === null ? "" : String(value);
}

export function SourceMappingForm({ mapping, kind, columns = [], onChange }: Props) {
  const id = useId();
  function update(key: string, value: unknown) { onChange({ ...mapping, [key]: value }); }
  function updateOption(key: string, value: string | number | undefined) {
    const { [key]: _previous, ...rest } = mapping;
    onChange(value === undefined ? rest : { ...rest, [key]: { constant: value } });
  }
  const missing = constant(mapping.missing_values);
  const markers = Array.isArray(missing) ? missing : [];
  return <div className="source-mapping">
    <fieldset>
      <legend>Interpret the columns</legend>
      <p>Set a column or a constant value for each role. Availability is the moment the data was knowable: choose the column explicitly, even when it matches the observation date.</p>
      <datalist id={`${id}-columns`}>{columns.map((column) => <option key={column} value={column} />)}</datalist>
      <div className="mapping-grid">
        {roles.map(([key, label]) => {
          const mode = typeof mapping[key] === "string" || mapping[key] === undefined ? "column" : "constant";
          const value = mode === "column" ? mapping[key] : constant(mapping[key]);
          return <fieldset className="mapping-role" key={key}>
            <legend>{label}</legend>
            <label>{label} — type
              <select value={mode} onChange={(event) => update(key, event.target.value === "column" ? "" : { constant: "" })}>
                <option value="column">Column</option><option value="constant">Constant</option>
              </select>
            </label>
            <label>{label} — field
              <input autoComplete="off" list={mode === "column" ? `${id}-columns` : undefined} value={text(value)} placeholder={mode === "column" ? "Column name" : "Constant value"} onChange={(event) => update(key, mode === "column" ? event.target.value : { constant: event.target.value })} />
            </label>
          </fieldset>;
        })}
      </div>
    </fieldset>
    <fieldset>
      <legend>Frequency and meaning of the data</legend>
      <p>Frequency describes the step between observations; the time zone interprets dates and times without an offset. Choose the source's actual values: they are not inferred from the sample. Ambiguous or nonexistent local times are flagged.</p>
      <div className="mapping-grid">
        {([["frequency", "Frequency", "1d"], ["timezone", "Time zone", "Europe/Rome"], ["calendar", "Calendar", "gregorian"]] as const).map(([key, label, placeholder]) => <label key={key}>{label}
          <input value={text(constant(mapping[key]))} placeholder={placeholder} onChange={(event) => update(key, { constant: event.target.value })} />
        </label>)}
      </div>
      <p>Supported frequencies: D, H or intervals such as 1d or 2h. Use an IANA time zone and the gregorian calendar.</p>
      <label className="mapping-checkbox"><input type="checkbox" checked={markers.includes("")} onChange={(event) => update("missing_values", { constant: event.target.checked ? [...markers.filter((marker) => marker !== ""), ""] : markers.filter((marker) => marker !== "") })} />Empty cell as a missing value</label>
      <label className="mapping-checkbox"><input type="checkbox" checked={markers.includes(null)} onChange={(event) => update("missing_values", { constant: event.target.checked ? [...markers.filter((marker) => marker !== null), null] : markers.filter((marker) => marker !== null) })} />{kind === "parquet" ? "Parquet" : "JSON"} null as a missing value</label>
      <label>Other text markers for missing values (one per line)
        <textarea rows={2} value={markers.filter((marker) => typeof marker === "string" && marker !== "").join("\n")} onChange={(event) => update("missing_values", { constant: [...markers.filter((marker) => typeof marker !== "string" || marker === ""), ...event.target.value.split("\n").filter((marker) => marker !== "")] })} />
      </label>
      <p>Markers apply only to the value. Numeric or boolean markers remain available in the advanced mapping.</p>
    </fieldset>
    {(kind === "excel" || kind === "google_sheets") && <div className="mapping-grid">
      {kind === "excel" && <label>Sheet
        <input autoComplete="off" value={text(constant(mapping.sheet))} placeholder="Needed when there are several" onChange={(event) => updateOption("sheet", event.target.value || undefined)} />
      </label>}
      <label>Header row
        <input type="number" min="1" value={text(constant(mapping.header_row))} placeholder="First filled row" onChange={(event) => updateOption("header_row", Number(event.target.value) || undefined)} />
      </label>
    </div>}
    {kind === "http_json" && <label>JSON records path
      <input autoComplete="off" value={text(mapping.records_path)} placeholder="data.records (empty for an array at the root)" onChange={(event) => update("records_path", event.target.value)} />
    </label>}
  </div>;
}
