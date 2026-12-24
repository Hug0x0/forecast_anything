# Data recipe: daily CO2 at Mauna Loa

This recipe turns NOAA's daily CO2 file into point-in-time snapshots and scores two seasonal-naive baselines on origins fixed in advance. All the dataset code is in this directory; the runtime has no branch for it.

**No NOAA data is included.** NOAA makes the data freely available but names no licence and does not mention redistribution, so the recipe ships a made-up file, `synthetic_raw.csv`, instead of a sample. Its scores say nothing about CO2.

## Run it on the synthetic file

From the repository root:

```sh
mkdir -p .local
uv run --locked --extra dev python examples/mauna-loa-co2/recipe.py --db .local/co2.db
```

The command prints the mean absolute error in ppm of `last_value` (period 1) and `weekly` (period 7), the scored and excluded origins, and the SHA-256 of the file it read. It writes the normalized observations next to the database.

## Run it on the NOAA file

1. Read [NOAA's terms](https://gml.noaa.gov/about/disclaimer.html).
2. Download [the daily CSV file](https://gml.noaa.gov/webdata/ccgg/trends/co2/co2_daily_mlo.csv) once and save it as `.local/co2_daily_mlo.csv`, which Git ignores.
3. Run the recipe on it:

```sh
uv run --locked --extra dev python examples/mauna-loa-co2/recipe.py --raw .local/co2_daily_mlo.csv --db .local/co2-noaa.db
```

NOAA updates the file, so keep the printed SHA-256 with any result. The parser expects comment lines that start with `#`, then five columns: year, month, day, decimal date and ppm. Any other row stops the read.

## Source

| | |
| --- | --- |
| Publisher | [NOAA Global Monitoring Laboratory](https://gml.noaa.gov/ccgg/trends/data.html) |
| Credit | Dr. Xin Lan, NOAA/GML, and Dr. Ralph Keeling, Scripps Institution of Oceanography |
| Terms | Free public use. Do not claim the data as your own, and cite the providers in publications. Checked on 2026-12-24, on the terms page and in the file's header |

[`manifest.json`](manifest.json) records the source, terms, fixture checksum, mapping, assumptions and origins.

## What the snapshots assume

- **Unit and cadence.** Daily mean mole fraction in dry air, in parts per million (ppm).
- **Day boundary.** NOAA's pages do not state it. Dates are read as UTC days.
- **Publication time.** NOAA's pages do not state it. Each day counts as usable two days after its date. One file, created on 23 December 2026, ended with 22 December, which fits this assumption but does not prove it for past days.
- **Revisions.** The file holds current values only, and NOAA treats the most recent months as preliminary. A score on past origins can therefore use values corrected later. Only dated copies of the file, saved from now on, avoid this.
- **Missing days.** A day without a row stays missing and is never filled. The baseline can look back to an earlier period, and says so in the forecast's assumptions. If the same position is missing four periods in a row, the forecast fails and the origin is excluded for both baselines. On the NOAA file this excludes 2024-05-01, because four Tuesdays in a row have no value.
- **Site.** Values from December 2022 to 4 July 2023 come from Maunakea, because measurements at Mauna Loa were suspended.

## Frozen origins

| Partition | Origins |
| --- | --- |
| `exploration` | First day of each month of 2024 |
| `selection` | First day of each month, January to June 2025 |
| `verification` | First day of each month, July to December 2025 |

Each forecast covers the 14 days after the last usable value. Only days that start at or after the origin are scored. Choose with `exploration` and `selection`, then open `--partition verification` once, at the end.

These 24 origins are a small sample. They check the recipe and support no general claim about accuracy.
