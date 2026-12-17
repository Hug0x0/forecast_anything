# Models

Forecast Anything runs the forecasting models on your machine. Each model is pinned to one checkpoint revision and one code version. Nothing is downloaded until you run `model prepare` or `setup --prepare-model`.

| ID | Model | Vendor | Weights licence | Commercial use | Default for new workspaces | In automatic comparison |
|---|---|---|---|---|---|---|
| `chronos_3_small` | Chronos-3 Small | Amazon | Apache-2.0 | Allowed | Yes | Yes |
| `chronos_3_mini` | Chronos-3 Mini | Amazon | Apache-2.0 | Allowed | No (for low-memory computers) | Yes |
| `timesfm_2_5` | TimesFM 2.5 | Google | Apache-2.0 | Allowed | No | Yes |
| `timesfm_3` | TimesFM 3 | Google | TimesFM Non-Commercial License v1.0 | **Not allowed** | Never | Only when named and accepted |
| `timestral` | Timestral 28M (or 123M, see below) | Mistral AI | Modified MIT, restricted above USD 20 million monthly revenue | Restricted | Legacy default | Yes |
| `timestral_123m` | Timestral 123M | Mistral AI | Modified MIT, restricted above USD 20 million monthly revenue | Restricted | Yes | Yes |

## Commands

```bash
forecast-anything model list
forecast-anything model status chronos_3_small
forecast-anything model prepare chronos_3_small
forecast-anything model use timesfm_2_5 --config /absolute/path/to/config.json
```

- `model list` shows every model, its status, licence and whether it is the workspace default.
- `model status` and `model prepare` without an ID use the workspace default. With no workspace, they use Timestral, as in 0.6.
- `model use` makes a prepared model the default. It refuses a model that is not ready. Restart the service afterwards. It does not change existing forecasts or watches.
- `setup` and `init` take `--model`. An existing workspace is never switched silently: `setup` names the `model use` command instead.

## Memory and speed

Memory use and speed depend on your machine and series. Chronos-3 Mini and Timestral 28M need the least memory; TimesFM 3 needs the most. Models load on first use and are released after an automatic comparison, except the workspace default.

A model choice does not make forecasts more precise by itself. Judge a model on your own series: `submit_model_comparison` followed by `get_model_comparison` shows which model had the lowest error on held-out history, and the verdict says so only when a model was best in both held-out periods.

## Licences

- Chronos-3 and TimesFM 2.5 weights are Apache-2.0. Their code is installed from PyPI at a fixed version.
- TimesFM 3 weights are under the TimesFM Non-Commercial License v1.0. Use its forecasts for non-commercial purposes only. Each user accepts Google's licence for themselves: the command `model prepare timesfm_3 --accept-license timesfm-non-commercial-license-v1.0` records that acceptance on your machine, per model revision. The product never accepts it for you, and no tool or API can accept it.
- Timestral weights are under a Modified MIT licence, restricted for companies above USD 20 million of monthly consolidated revenue. Check whether that restriction applies to you.

The notices are in [NOTICE](../NOTICE) and the pins are in [integrations/models.lock.json](../integrations/models.lock.json).

## Limits

- Each series is forecast on its own. Covariates that describe the future are supported by Timestral only.
- TimesFM fills gaps by interpolation and floors forecasts at zero when the history has no negative values. Chronos-3 keeps gaps as missing values.
- TimesFM handles horizons up to 1024 steps; the product contract allows 366.
- A model that is not ready stops the job with a clear error. The product never replaces it with another model silently.
