# Privacy

This page describes the data that Forecast Anything, its Claude Code plugins and its website handle. Forecast Anything is an open-source program that runs on your own machine. Its maintainer runs no server for it and receives none of your data.

## What the plugins do

The plugin in Anthropic's directory contains instructions for Claude and no code. It collects, stores and sends nothing by itself. The plugin in this repository's marketplace adds a script that starts the program already installed on your machine.

## What the program stores, and where

The program keeps its data in one workspace folder: `~/Library/Application Support/Forecast Anything` on macOS, or `~/.local/share/forecast-anything` on Linux, unless you choose another. The folder holds:

- the dates, values, units and series names that it reads from the sources you approve;
- the forecasts, backtests and accuracy results that it computes;
- its settings, a local access token, and log files.

Some files are outside that folder: the model weights in the Hugging Face cache, the definition of the background service, the server entry that setup adds to your assistant's configuration, and the receipts that `forecast-anything demo` writes.

It is made for numeric series over time, not for personal data. From a CSV or Excel file it keeps the columns that you map to the series. Before you approve a file, the preview reads up to 100 rows to propose that mapping. Leave out files with personal data that the forecast does not need.

## What leaves your machine

Nothing is sent to the maintainer. The program connects to other services in these cases:

- **Installation.** uv downloads the package and its dependencies from PyPI. Setup downloads the model weights from Hugging Face and Mistral's inference code from GitHub. Those services see an ordinary download request.
- **Public series.** When you ask for one, the program requests it by name from npm (`api.npmjs.org`), PyPI Stats (`pypistats.org`), Packagist (`packagist.org`) or Wikimedia (`wikimedia.org`). It sends the series name, the dates and a user agent that names this project.
- **Google Sheets.** If you register a public Google Sheets tab, the program downloads it from Google (`docs.google.com`, which can redirect once to a `googleusercontent.com` address), and again at each refresh. The request contains the spreadsheet ID and the tab ID. It sends no account, key or cookie.
- **Your own web sources.** If you configure a JSON web address as a source, the program contacts that address, with the credentials you set for it.
- **Webhooks, off by default.** If you add a webhook, the program sends the address you chose a notice for each event: identifiers, the kind of event and its time. It sends no series values or forecasts.
- **The discovery agent, off by default.** This is a separate service that setup does not install. If you run one and give the program its address, the program sends it the identifiers of the sources to inspect. The agent can then read details of those sources and pass them to the model provider that you configure for it.
- **Your assistant.** The results that the tools return, previews included, become part of your conversation with Claude or another assistant. That provider's terms and privacy policy apply to them.

The forecasting model runs locally, and your files are not uploaded. The program has no analytics, advertising or account.

## Keeping and deleting data

Data stays in the workspace folder until you delete it. Removing a plugin or uninstalling the program does not delete that folder. To delete everything, remove the program as described in the [installation guide](installation.md), then delete the folder.

## The website

[forecast-anything.vercel.app](https://forecast-anything.vercel.app) sets no cookies, stores nothing in your browser and has no analytics. Its fonts and scripts come from the site itself, not from Google or another third party. Vercel hosts it and, like any web host, receives your IP address and browser details with each request, under [its own privacy policy](https://vercel.com/legal/privacy-policy).

The [example gallery](https://huggingface.co/spaces/francescogab/forecast-anything) is a static page that also serves its own fonts. Hugging Face hosts it, and [its privacy policy](https://huggingface.co/privacy) applies there.

## Questions and changes

Ask in the [issue tracker](https://github.com/francescogabrieli/forecast_anything/issues), which is public, so leave private data out. Changes to this page are in the repository's history.
