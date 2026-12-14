---
title: Forecast Anything
emoji: 🧾
colorFrom: yellow
colorTo: red
sdk: static
app_file: index.html
pinned: false
license: apache-2.0
short_description: Real Timestral forecasts next to their track record
models:
  - mistralai/Timestral-28M
tags:
  - time-series-forecasting
  - timestral
  - backtesting
---

This Space runs Timestral 28M only. Forecast Anything itself also runs Chronos-3, TimesFM and other Timestral sizes locally; see its models page.


# Forecast Anything

Real receipts from `forecast-anything demo`: public npm, PyPI and Wikipedia
series forecast by Mistral's Timestral 28M on CPU, each next to a backtest of
the same model against a weekly seasonal baseline. The list is fixed, and the
series where the model loses stay in.

Run it on your own package. You need git and [uv](https://docs.astral.sh/uv/getting-started/installation/) first; the second line downloads the model once:

```sh
uv tool install --python 3.12 "forecast-anything[mcp]"
forecast-anything model prepare
forecast-anything demo npm <your-package>
```

Source and documentation: [github.com/francescogabrieli/forecast_anything](https://github.com/francescogabrieli/forecast_anything).
Timestral's weights are under Mistral's Modified MIT license.
