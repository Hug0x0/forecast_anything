---
title: Forecast Anything
emoji: 🧾
colorFrom: yellow
colorTo: red
sdk: gradio
sdk_version: 6.33.0
python_version: "3.12"
app_file: app.py
pinned: false
license: apache-2.0
short_description: Forecast a public series and check the model's track record
models:
  - mistralai/Timestral-28M
preload_from_hub:
  - mistralai/Timestral-28M config.json,model.safetensors 49b26409ac87b5935539a5d8ffe7f397b720db47
tags:
  - time-series-forecasting
  - timestral
  - backtesting
---

This Space runs Timestral 28M only. Forecast Anything itself also runs Chronos-3, TimesFM and other Timestral sizes locally; see its models page.


# Forecast Anything (interactive)

This is the interactive version of the Space: the visitor names any series and
the Space runs the demo live. Hugging Face hosts Gradio Spaces only on a paid
plan, so the published Space is the static gallery in `../huggingface-space/`.
Publish this folder instead to run it live, with the site's fonts beside it:
`cp -R site/src/fonts packaging/huggingface-space-gradio/fonts`.

Pick an npm package, a PyPI project or a Wikipedia article. The Space runs
`forecast-anything demo` on it: it downloads two years of daily numbers,
forecasts the next days with Mistral's Timestral 28M on CPU, and backtests the
same model against a weekly seasonal baseline, so you see how often its 10–90%
band held before you trust it.

The full tool runs on your machine and connects the model to Claude, Codex or
any MCP client: [github.com/francescogabrieli/forecast_anything](https://github.com/francescogabrieli/forecast_anything).

```sh
uv tool install --python 3.12 "forecast-anything[mcp]"
forecast-anything model prepare
forecast-anything demo npm <your-package>
```

Timestral's weights are under Mistral's Modified MIT license.
