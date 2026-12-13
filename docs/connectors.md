# Source connectors and extension guide

The runtime reads local CSV and Parquet files, bounded HTTP JSON responses and named public series. All produce the same `Observation`/`Snapshot` contracts through explicit mapping and availability-aware freezing. The minimal CLI's normalized CSV loader is a separate convenience path; it requires exactly the six observation columns.

## Register an explicitly mapped source

The API's `POST /v1/sources` accepts `SourceSpec`; the library exposes `inspect_source` and `ingest_source` from `forecast_anything.sources.catalog`. A CSV example for a file visible to the core process:

```json
{
  "source_id": "sales",
  "kind": "csv",
  "location": "/absolute/path/observations.csv",
  "refresh_seconds": 3600,
  "mapping": {
    "event_time": "date",
    "available_at": "published",
    "revision": "edition",
    "value": "amount",
    "series_id": {"constant": "sales"},
    "unit": {"constant": "items"},
    "frequency": {"constant": "1d"},
    "timezone": {"constant": "UTC"},
    "calendar": {"constant": "gregorian"},
    "missing_values": {"constant": [""]}
  }
}
```

```csv
date,published,edition,amount
2026-10-21,2026-10-22,1,12
2026-10-22,2026-10-23,1,15
```

Observation roles map to a column name or a `{"constant": value}` object. Frequency, timezone, calendar and missing-value sentinels use explicit constants. The frequency mapping accepts `D`, `H` or a positive integer followed by `d`/`h`; provider requests use fixed UTC hourly/daily steps. Ingestion does not resample data. Use an IANA timezone and `gregorian` calendar; ambiguous/nonexistent local timestamps fail. Missing sentinels apply only to values. JSON `null` is missing only when explicitly listed.

`event_time` is when the observation applies; `available_at` is when it could first be used. Do not substitute the event timestamp for an unknown publication time without recording that assumption. Revisions distinguish corrections. Freezing excludes unavailable records and preserves the issued snapshot. A mapping with unresolved roles cannot ingest; inspection proposals never authorize execution.

In the library:

```python
from datetime import datetime, timezone
from forecast_anything.contracts import SourceSpec
from forecast_anything.sources.catalog import inspect_source, ingest_source

spec = SourceSpec.model_validate(source_configuration)
profile = inspect_source(spec)
if profile.unresolved:
    raise ValueError(f"Resolve source semantics: {profile.unresolved}")
snapshot = ingest_source(spec, datetime(2026, 10, 24, tzinfo=timezone.utc))
```

Here `source_configuration` is the decoded JSON object above, with a real local path. Registration persists configuration before inspection; an inspection error can leave the registration present. Re-registering changed configuration appends a catalog revision. API responses expose sanitized profiles and IDs, omitting locations and secret references.

## Local Parquet

Install `forecast-anything[parquet]` wherever the API or worker reads the file. In a checkout, include `--extra parquet` in your `uv` command. With only the core dependencies, a Parquet read returns `source_unavailable` with reason `parquet_extra_required`.

To reuse the example above, set `"kind": "parquet"`, point `location` to a single local file such as `/data/observations.parquet` and keep the same mapping. In the console, select **Parquet** under **Source type**. For a nullable amount column, explicitly include `null` in `missing_values.constant` to treat nulls as missing. Integer identifiers such as edition numbers become strings.

Timestamps with a timezone keep their instant. Timestamps without one use the mapped IANA timezone, including when the local time falls in a daylight-saving transition. Ambiguous and nonexistent times fail. Timestamp precision must fit Python microseconds. Date columns on a daily grid keep their calendar date at 00:00 UTC.

Files are limited to 100,000 rows and 64 MiB each for file size, uncompressed row groups combined and decoded Arrow data. Inspection scans within these limits for sensitive fields and returns at most 100 sanitized rows. Nested or binary columns, duplicate or empty column names, nonfinite numbers and `secret_ref` are rejected.

Parquet supports registered source inspection, ingestion, refresh and forecasts from frozen snapshots. Guided MCP file registration and the minimal CLI loader remain CSV-only. Backtest capture supports CSV and public series.

## HTTP JSON

Use `kind: "http_json"` and a configured URL. The response must be a top-level array of scalar-valued objects, or configure `mapping.records_path` as a dotted object path to that array. For example, `"records_path": "data.rows"` selects `{"data": {"rows": [...]}}`. Nested record values, nonfinite numbers and absent paths fail.

The adapter performs GET requests with a 10-second timeout and a 5 MiB response bound. Redirects must preserve origin. HTTPS is required except for unauthenticated loopback HTTP sources. URLs cannot contain credentials; authenticated reads use `Authorization: Bearer` through an injected `secret_resolver(source_id, secret_ref) -> str`. The resolver must scope credentials to the requested source. The stock CLI does not provide arbitrary environment-secret lookup. CSV credentials are unsupported.

Sensitive fields and credential-shaped strings are filtered/redacted before profiling; this is not a guarantee that arbitrary source text contains no private information. Treat source data as untrusted and review exposed samples. There is no general source destination allowlist: restrict network/filesystem access at deployment boundaries. See [SECURITY](../SECURITY.md).

## Public series

Use `POST /v1/sources/public` (MCP: `preview_public_source`, then `register_public_source`) with a `provider` and a `target`. There is no file or URL to prepare, and no mapping to confirm: the core builds the only spec it accepts for that series, with `kind: "public"`. To add a provider, see [adding a public source](adding-a-public-source.md).

| Provider | Target | History |
| --- | --- | --- |
| `npm_downloads` | npm package, such as `react` or `@scope/name` | From `start`, default two years; npm data begins on 2015-01-10 |
| `pypi_downloads` | PyPI project, normalized as in PEP 503 | The last ~180 days that pypistats.org keeps |
| `wikipedia_pageviews` | `<language>:<title>`, such as `en:Christmas` | From `start`, default two years; data begins on 2015-07-01 |

Each value is a UTC calendar-day total labelled with its date. Its `available_at` is two days after that date, one full day after the day closes: a conservative bound on how late the providers publish. A forecast issued today therefore sees values up to the day before yesterday. History is the provider's current data, so earlier vintages are unavailable, and the snapshot assumptions say so.

The connector reaches only `api.npmjs.org`, `pypistats.org` and `wikimedia.org`, over HTTPS, with no credentials. It sends the package or article name and a `User-Agent` naming the project. Changing the stored location or mapping of a public source is refused. PyPI's rolling window drops its oldest day at each refresh, which a watch reports as a historical deletion. Wikipedia days the provider omits stay missing. npm reports zero downloads for every package on days its counter was down, so the connector also reads the registry-wide total for the same range. A package's zero on a day when that total is also zero is kept as a missing value, not a measured zero. Either zero alone is kept as it is: a package's own zero on a day the registry counted stays a zero, and npm sometimes reports a zero registry total on days when packages have real counts.

Backtests work on public series, with one difference from CSV sources. A forecast is issued when its origin's value is published, and with the current two-day `available_at` that is two days after the origin's date. Any period that had already started by then is forecast but not scored, so with that delay the first scored target lies three days after the origin, and the scored window spans the selection's horizon. The report's assumptions state this lead, the backtest summary reports it as `scored_lead_steps`, and each origin records its `issuance_time`, `target_start` and `target_end`. Live forecasts follow the same idea. A forecast starts the day after the last published value, so its first periods may already have begun when it is issued. The presentation flags those points with `started_before_issue`, and a later evaluation scores only the periods that start after the forecast's `as_of`. CSV backtests keep their rule: an origin whose value is published once its target has started is excluded with `history_published_after_target_start`. GitHub star history is not offered, because GitHub's stargazer listing requires authentication.

## Add a connector without changing the numerical runtime

Start with a synthetic local fixture and the existing `SourceSpec`, `Observation` and `Snapshot` contracts. Transport code belongs under `src/forecast_anything/connectors`; source interpretation/ingestion belongs under `src/forecast_anything/sources`. Dispatch occurs in `sources/reading.py`. A new `kind` requires updating the literal contract and regenerating JSON Schema/OpenAPI and the console types.

Document how the source identifies series, event/availability times, revisions, units, cadence, timezone, missing data and provenance. Keep credentials out of locations, profiles, errors and logs. Preserve caller-injected credential resolution and explicit source scope. Do not execute source contents or let an agent fetch a raw location.

Acceptance should cover successful inspection and ingestion, unresolved mapping, late revisions, missing/irregular data, timezone ambiguity, source unavailability, bounded reads, unsafe redirects and credential redaction where applicable. Assert immutable point-in-time snapshots and reuse the existing runtime for the fixture's forecast. Run the source tests and relevant API/worker integration checks, then regenerate contracts if the public schema changed. Follow [CONTRIBUTING](../CONTRIBUTING.md) for verification commands.

An additional forecasting model is a `ForecastProvider`, not a connector; numerical composition is an `Operator`. Their signatures and representation limits are in the [capability matrix](capabilities.md). Keep example-specific recipes outside the generic runtime and retain external dataset attribution in the recipe manifest.
