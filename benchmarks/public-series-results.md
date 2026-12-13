# Timestral on 25 public series, every result included

We chose 25 public series that people know, such as the npm downloads of vite and React, fixed a strict pass mark, and ran Timestral 28M once on all of them.

- **It beat the baseline in 62 of 75 comparisons**, and on all 25 series in the two most recent periods.
- **Its 80% intervals held 78.5% of the time**, over 13,069 scored days.
- **12 of the 25 series met the full pass mark**, which asks for a win in every period, the oldest included.

This page has the rules and all 25 results, so you can judge for yourself.

## The question

Could a forecasting model have anticipated the daily numbers of a series people know, such as the npm downloads of vite, better than a simple rule? The simple rule, called the baseline, repeats the value of the same weekday one week earlier.

## The pass mark

A series passes only if all three conditions hold:

1. The model's error is lower than the baseline's in **each** of three backtest periods: exploration (the oldest), selection and final (the most recent).
2. Each period has at least 6 scored forecasts.
3. The model's 80% interval contains the real value on 70% to 90% of the scored days.

Each forecast covers a week: days 3 to 9 after the last known value, because the data is assumed to arrive two days late. The [full protocol](public-series-protocol.md) gives the reason for each choice.

## Every result

Relative error is the model's mean absolute error divided by the baseline's. Below 1, the model did better. **Bold** marks a value that breaks a condition.

| Series | Result | Exploration | Selection | Final | 80% interval held |
| --- | --- | ---: | ---: | ---: | ---: |
| npm `react` | failed | **1.036** | 0.953 | 0.741 | 75.9% |
| npm `typescript` | failed | **1.007** | 0.950 | 0.720 | 75.8% |
| npm `vite` | passed | 0.849 | 0.935 | 0.706 | 78.1% |
| npm `express` | failed | **1.052** | 0.972 | 0.735 | 77.2% |
| npm `next` | passed | 0.921 | 0.917 | 0.829 | 78.5% |
| npm `vue` | failed | **1.040** | 0.986 | 0.816 | 76.0% |
| npm `axios` | failed | **1.080** | 0.895 | 0.689 | 75.8% |
| npm `jest` | passed | 0.966 | 0.859 | 0.786 | 81.7% |
| npm `eslint` | passed | 0.973 | 0.926 | 0.731 | 78.9% |
| PyPI `requests` | failed | **1.138** | 0.871 | 0.939 | 77.0% |
| PyPI `numpy` | failed | **1.065** | 0.697 | 0.862 | 83.2% |
| PyPI `pandas` | failed | **1.187** | 0.656 | 0.921 | 73.3% |
| PyPI `boto3` | passed | 0.898 | 0.972 | 0.883 | 82.0% |
| PyPI `pytest` | failed | **1.075** | 0.935 | 0.862 | 82.6% |
| PyPI `django` | failed | **1.086** | 0.708 | 0.815 | **90.1%** |
| PyPI `flask` | failed | **1.135** | 0.911 | 0.860 | 71.4% |
| PyPI `scipy` | failed | **1.087** | 0.840 | 0.754 | 83.9% |
| Wikipedia Christmas | passed | 0.704 | 0.571 | 0.527 | 80.8% |
| Wikipedia Halloween | passed | 0.605 | 0.739 | 0.404 | 80.8% |
| Wikipedia Super Bowl | passed | 0.805 | 0.537 | 0.827 | 77.5% |
| Wikipedia Black Friday | passed | 0.738 | 0.587 | 0.628 | 81.1% |
| Wikipedia Thanksgiving | passed | 0.838 | 0.167 | 0.564 | 77.5% |
| Wikipedia Easter | failed | **1.237** | 0.641 | 0.828 | 77.8% |
| Wikipedia Fourth of July | passed | 0.703 | 0.775 | 0.949 | 77.9% |
| Wikipedia Income tax in the United States | passed | 0.817 | 0.743 | 0.796 | 79.5% |

By source: npm 4 of 9, PyPI 1 of 8, Wikipedia 7 of 8. The same numbers, with the errors behind them, are in [`results.json`](public-series/results.json).

## How to read it

- **The oldest period decides the outcome.** Every series that missed the pass mark lost there, by margins from 0.7% for TypeScript to 23.7% for Easter. React missed by 3.6%. Django also missed on its interval, with 90.1%. In the selection and final periods the model had the lower error on all 25 series. We saw this pattern after the run, so take it as an observation. The result under our own rules stays 12 of 25.
- **Read the npm final period in the corrected table.** An outage in npm's counter makes those figures look better than they should. Corrected, the model's error is still 5% to 19% lower than the baseline's on all nine packages.
- **Wikipedia has the largest gains and the easiest baseline.** These articles peak once a year, which a weekly rule cannot see coming. The result is a win over a weekly baseline, not over a yearly one.
- **PyPI has the shortest history.** pypistats.org keeps about 180 days, so each PyPI series has 23 scored forecasts, against 99 for npm and Wikipedia.

## The npm outage, corrected

npm reported zero downloads for every package on 14, 19 and 20 October 2026. The run of 1 December took those zeros as real, which hurt the baseline more than the model: one week later, the baseline repeats the zero.

On 13 December we ran the nine npm series again with the same settings and the three days treated as missing, as the program now does. This second run was not in the protocol, so it does not count towards the result, but it agrees with it. The same npm series pass, and in the final period the model still has the lower error on all nine, by a smaller margin. The two older periods do not change.

| Package | Final, as first run | Final, outage days missing |
| --- | ---: | ---: |
| `react` | 0.741 | 0.904 |
| `typescript` | 0.720 | 0.878 |
| `vite` | 0.706 | 0.821 |
| `express` | 0.735 | 0.866 |
| `next` | 0.829 | 0.953 |
| `vue` | 0.816 | 0.914 |
| `axios` | 0.689 | 0.813 |
| `jest` | 0.786 | 0.914 |
| `eslint` | 0.731 | 0.928 |

The corrected final period has 19 scored forecasts instead of 25, because the program skips those that would touch a missing day.

## Scope and limits

- **Scope.** One model, Timestral 28M, on data up to 29 November 2026 as the sources serve it today. The ratios have no confidence intervals and no correction for testing 25 series at once.
- **Timing.** The protocol was saved and its SHA-256 recorded before the run, on our machine. It was published afterwards, so the hash proves that the file has not changed since, not when it was written.
- **Series seen before.** An earlier trial with other settings had shown us React, requests and Christmas. They count like the others.

## Check it yourself

- The original protocol, in Italian, is [`preregistration.it.md`](public-series/preregistration.it.md). Its SHA-256 is `ede49a500d78c0966f7ede7ae30e5b2e47e3bd19a6bb338450fe4220fd39ef1c`:

  ```sh
  shasum -a 256 benchmarks/public-series/preregistration.it.md
  ```

- The settings are constants in [`scripts/public_demo_series.py`](../scripts/public_demo_series.py), which ran the test.
- To run the same kind of backtest on current data, use `forecast-anything demo npm vite`, or any other npm, PyPI or Wikipedia target. It uses the same model, baseline, horizon and number of forecasts. Your numbers will differ from this table, because the two-year window has moved.
- We do not redistribute the downloaded series. npm and Wikipedia still serve that period. PyPI's oldest days drop out of its public API as time passes.
