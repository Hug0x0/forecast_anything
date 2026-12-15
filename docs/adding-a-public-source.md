# Adding a public source provider

A public source is a named daily series that the core fetches from a provider without a file or credentials, such as the npm downloads of `react`. See the [provider table](connectors.md#public-series) for the current list and example targets. The connector is [`src/forecast_anything/connectors/public.py`](../src/forecast_anything/connectors/public.py).

Adding a provider changes what the core is willing to fetch, so open an issue that names the provider and its terms before you write code. Only public, credential-free, daily count APIs over HTTPS are in scope.

## What the connector guarantees

The core, not the caller, fixes each provider's URL, mapping and availability. Keep these properties:

- Only hosts in `_HOSTS` are fetched, over HTTPS, and redirects must keep the origin. The test `test_fetch_only_reaches_allowlisted_https_hosts` checks this.
- Each value is a UTC calendar-day total labelled with its date. Only complete days up to yesterday are read.
- A value is usable at its date plus `_DELAY` (two days). That constant is shared by every provider. A provider that publishes later needs a per-provider delay, which changes `_Provider` and `_mapping`. Discuss that in the issue first.
- A day the provider did not publish, or published as an outage, is a missing value (`None`, written as the empty string), never a zero. A zero that the provider really reports stays a zero.
- Two rows for one day with different values raise `invalid_source_data`. Payloads of the wrong shape fail the whole read, with no partial rows.
- A request carries no credentials. The target can be a package name, an article or a language code.

## Steps

1. **Add the host, if it is new.** Add it to `_HOSTS` in `connectors/public.py`. Every host is part of the fetch surface, so name it in the pull request.

2. **Write the target grammar.** Add a `_<name>_target(target)` function. It returns the canonical form and raises `DomainError("invalid_public_target", ...)` for anything outside the grammar, as `_npm_target` and `_pypi_target` do. The canonical form is what the spec stores, so `_parse` refuses any target that is not already canonical.

3. **Write the fetcher.** Add a `_<name>_rows(target, start, end)` function. Read the provider with `fetch_json`, check every field's type with the existing `_count`, `_day` and `_invalid_data` helpers, and return `(date, value)` pairs in the requested range. Return `None` for a day the provider marks as missing or as an outage. Keep each request bounded: npm, for example, splits long ranges into chunks.

4. **Register it.** Add a `_Provider(...)` entry to `_PROVIDERS` with:
   - `unit`, such as `downloads` or `pageviews`;
   - `earliest`, the first date with data;
   - `normalize`, the target function from step 2;
   - `rows`, the fetcher from step 3;
   - `notes`, the provider-specific assumptions that a snapshot reports. Say what the counts include and how outages appear.
   - `default_start`, which is `False` when the provider keeps a short rolling window.

5. **Add it to the contract.** Add the name to the `PublicSourceProvider` literal in `src/forecast_anything/_contracts/sources.py` and to the docstring of `PublicSourceRequest`. This changes the generated contracts.

6. **Update the MCP descriptions.** The provider list in `src/forecast_anything/mcp_adapter/agent_descriptions.py` tells the assistant which providers exist. Keep it in step with the literal.

7. **Document it.** Add a row to the provider table in [connectors](connectors.md#public-series), and update the sentence that lists the hosts the connector reaches.

8. **Test it.** Copy the `network` fixture pattern from `tests/unit/test_public_sources.py`, which replaces `public.fetch_json` and `public._today` with fake responses. Cover at least:
   - the canonical target and refused targets;
   - a missing day and a zero day, which must differ;
   - the requested date range and the `earliest` clamp;
   - a wrong-shape payload and a conflicting duplicate day;
   - a host outside `_HOSTS`, if you added one.
   
   Add an API or MCP test when the change affects those routes, such as `tests/unit/test_mcp_public_sources.py` or `tests/integration/test_public_sources_api.py`.

9. **Regenerate and check.** Regenerate the contracts and the reference, then run the console type check, as [CONTRIBUTING](../CONTRIBUTING.md#generated-files) describes. Finish with `scripts/check.sh`.

10. **Describe the provider in the pull request.** Give its terms of use, how and when it publishes, how it reports outages and revisions, and the synthetic fixture you tested with. Do not include live data you fetched, credentials or private package lists.

## What to leave out

- No provider that needs an API key, an account or a scraper.
- No time series that a provider only reports at a coarser grain than a day, unless you add a documented grain to the contract first.
- No second fetch path. All public reads go through `fetch_json`, which is where the host and size limits apply.
