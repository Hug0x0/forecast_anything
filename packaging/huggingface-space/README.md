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

# Forecast Anything

Real receipts from `forecast-anything demo`: public npm, PyPI and Wikipedia
series forecast by Mistral's Timestral 28M on CPU, each next to a backtest of
the same model against a weekly seasonal baseline. The list is fixed, and the
series where the model loses stay in.

Run it on your own package:

```sh
uv tool install "forecast-anything[mcp]"
forecast-anything demo npm <your-package>
```

Source and documentation: [github.com/francescogabrieli/forecast_anything](https://github.com/francescogabrieli/forecast_anything).
Timestral's weights are under Mistral's Modified MIT license.
