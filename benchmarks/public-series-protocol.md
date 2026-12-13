# Protocol for the 25 public series

This is an English translation. The original is in Italian, unchanged since it was recorded: [`preregistration.it.md`](public-series/preregistration.it.md), SHA-256 `ede49a500d78c0966f7ede7ae30e5b2e47e3bd19a6bb338450fe4220fd39ef1c`. If the two differ, the original counts. The [results page](public-series-results.md) has the outcome and the limits, including what this hash does not prove.

Written on 1 December 2026, before any backtest run with this protocol. The file was not changed afterwards.

## 0. What we had already seen

Before this protocol, an exploratory demo ran on 1 December 2026 at about 16:15 UTC, with different settings: 10 origins per partition and, for Christmas, a yearly comparator of 365 days. It showed the results of three series: npm `react`, Wikipedia `en:Christmas` and PyPI `requests`. They stay in the list and in the count. Their outcome under this protocol counts like every other. No backtest result had been seen for the other series.

## 1. The 25 series

Chosen because people recognise them and because a seasonal pattern is plausible: weekly for developer tools, yearly for recurring events. There are no prices, cryptocurrencies or shares. None was chosen for an expected result.

| Source | Series |
| --- | --- |
| npm (9) | `react`, `typescript`, `vite`, `express`, `next`, `vue`, `axios`, `jest`, `eslint` |
| PyPI (8) | `requests`, `numpy`, `pandas`, `boto3`, `pytest`, `django`, `flask`, `scipy` |
| English Wikipedia (8) | `Christmas`, `Halloween`, `Super_Bowl`, `Black_Friday`, `Thanksgiving`, `Easter`, `Fourth_of_July`, `Income_tax_in_the_United_States` |

The original gives a reason for each one.

## 2. Model and comparator

- **Model:** Timestral 28M, the product's default. Checkpoint `mistralai/Timestral-28M`, revision `49b26409ac87b5935539a5d8ffe7f397b720db47`, code `a534bdbd244d64f3d9d743f46c7bf6fc330ed4ff`, loaded only from the local cache. If it does not load, the protocol stops. No other model replaces it.
- **Comparator:** seasonal naive with period 7 for every series, which the product recommends for downloads and pageviews.
- **Why Wikipedia has no yearly comparator.** The product takes the oldest origins of each partition. The 50 oldest origins of the exploration partition span about 350 days, so they have less than 365 days of history and would be excluded.
- **Stated limit.** On yearly events a weekly comparator is weak. A pass means "beats the weekly seasonal naive", not "predicts the yearly event better".

## 3. Backtest settings

- **Horizon:** 7 scored days. With the product's two-day publication delay, the scored days are 3 to 9 days after the origin. Days already under way when the forecast is issued are forecast but not scored.
- **Origins:** up to 50 per partition. The partitions are 50/25/25 of the series calendar. The oldest origins of each partition are taken, 7 days apart.
- **History:** npm and Wikipedia from 1 December 2024 (730 days, the connector's default). PyPI: the API's window, about 180 days.
- **Capture date, fixed:** 1 December 2026, 23:00 UTC. Values up to 29 November enter. The value of 30 November, published on 2 December, enters neither the history nor the scoring.
- **Issuance offset:** 0.

## 4. Pass mark, the same for every series

A series **passes** if and only if all three conditions hold:

1. `relative_mae < 1` in each of the three partitions (exploration, selection, final). It is the model's MAE divided by the comparator's MAE.
2. At least **6** evaluated origins in each partition.
3. **Coverage of the 80% interval between 70% and 90%.** This is the share of scored days, over the three partitions together, whose real value falls between the model's 0.1 and 0.9 quantiles. Without those exact quantiles, the series does not pass.

Any condition not met, too little data, or an error of the source or the model means **not passed**, and the reason is recorded.

Six origins is low, but it is the most that PyPI's 180-day window allows, so a higher number would exclude PyPI by construction. The 70% to 90% range is the nominal 80% plus or minus 10 points.

## 5. What is reported

- All 25 series, including those that did not pass, with relative MAE, evaluated origins and coverage.
- Always the overall count: "the criterion holds on X of 25 series tried".
- No subset, and no series excluded after the first result.

## 6. Execution

- One run. A second one would be declared exploratory and would not count.
- Each series is downloaded once and saved. The backtest reads only the local copy. The three series already seen use the copy from the exploratory demo, captured the same day.
- The benchmark holdout is not used.
- The settings are fixed in `scripts/public_demo_series.py`. A later change to that file must be declared.

## 7. Feasibility, not a result

Timestral 28M was timed on synthetic noise before the run, without real data: about 0.5 s to load and 0.01 to 0.02 s per forecast. This sets no limit on the number of origins.

## Changes since

`scripts/public_demo_series.py` still has the same settings. After the run, its description line was changed to point to this page.

On 13 December 2026 the nine npm series were run a second time with three outage days treated as missing. As section 6 requires, that run is declared and does not count. See the [results page](public-series-results.md#the-npm-outage-corrected).
