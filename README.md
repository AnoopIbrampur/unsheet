# Unsheet

**Turn spreadsheet recordings into workflows you can inspect and reuse.**

[Try the browser reader](https://anoopibrampur.github.io/unsheet-demo/) · [Explore preset workflows](https://anoopibrampur.github.io/unsheet-demo/presets.html) · [Browser source](https://github.com/AnoopIbrampur/unsheet-demo) · [Evaluation](docs/recording-evaluation.md)

Unsheet helps you repeat a spreadsheet task when next week's export arrives. Start with a recording and its original spreadsheet, or describe the changes in plain language. Review the steps, compare the output with a reference file and export a CSV or reusable Python script.

**Try it in desktop Chrome.** Open the [live reader](https://anoopibrampur.github.io/unsheet-demo/), choose **Outstanding balances**, then click **Read recording**. Check the calculation and filter before selecting **Run workflow**. The example starts with eight clients and returns the four who still owe money.

The browser demo runs PaddleOCR and Python locally in web workers. This repository contains the full local application, including saved workflows, validation and exports. The browser demo uses a pinned subset of this code.

[![CI](https://github.com/AnoopIbrampur/unsheet/actions/workflows/ci.yml/badge.svg)](https://github.com/AnoopIbrampur/unsheet/actions/workflows/ci.yml)

![Unsheet dashboard with a blank local workspace and four synthetic templates](docs/screenshots/dashboard.png)

## Quick start

Requires Python 3.11 or newer and a browser. The local experience uses Python's standard library and SQLite.

```sh
python3 -m unsheet.server
```

Open [http://127.0.0.1:8765](http://127.0.0.1:8765). Select **Try the interactive demo** and open **Weekly sales reporting**. Generate the workflow, review the eight steps, then run it. The five output rows are checked against an independently calculated reference. Open **Validation** or **Python** to inspect the report and reusable script.

Try a custom CSV using instructions like:

> Remove duplicates by order_id, trim region, fill missing region with Unknown, and sum amount by region.

The local generator supports named-column instructions with explicit operations. It returns actionable errors for instructions it cannot interpret. Use a template to see a multi-input workflow or edit a step before running.

## Core capabilities

- **Data intake.** CSV, XLSX and XLSM worksheet data, worksheet selection, inferred schema, nulls, duplicates, and a bounded preview.
- **Workflow review.** Exact source-to-result comparison can propose column selection, renaming, and deduplication. Editable ordered steps, 25 deterministic operations, explicit assumptions, and saved definition versions.
- **Execution.** Multi-input joins and reconciliation, step-level row and null counts, CSV output, persisted runs, and reruns with new inputs.
- **Validation.** Expected-output comparison supports numeric tolerance, ordered or unordered rows, and optional key matching.
- **Python export.** Standalone standard-library scripts for single-input and multi-input workflows.
- **Recordings.** Local upload, playback, and manual review. A configured OpenAI adapter can propose timestamped observations and an editable workflow from an MP4 after explicit consent.

The [synthetic walkthrough](docs/media/sales-recording.mp4) can be uploaded as a reference recording.

The four [synthetic examples](examples/) cover sales reporting, customer reconciliation, outstanding invoices, and basketball scouting. Source files, stored definitions, and independently calculated expected outputs are included.

[Landing](docs/screenshots/landing.png) · [Workflow review](docs/screenshots/workflow-editor.png) · [Validation](docs/screenshots/validation.png) · [Mobile](docs/screenshots/mobile-builder.png)

## Explore the pilot

Watch the [44-second captioned walkthrough](docs/media/unsheet-tour.mp4) or open [the local tour](http://127.0.0.1:8765/#tour). For a supervised evaluation, see the [customer pilot and subscription rehearsal](docs/PILOT.md) and [isolated HTTPS setup](docs/PRIVATE_BETA.md).

## Try local video analysis without an API key

Unsheet can suggest a misread column after checking the proposed change on your inputs. Save reviewed corrections in this browser to get suggestions on later recordings. See [correction memory](docs/LOCAL_VISION.md) and [results from 150 simulated workflows](benchmarks/README.md).

Try **[New workflow](http://127.0.0.1:8765/app#new) → Try a scrolling macro → Read frames locally** on a Mac with developer tools. The [eight-second simulation](docs/media/stock-recording.mp4) shows a VBA procedure across three views. Check that the draft calculates inventory shortages and keeps the three positive results. See the [recording guide](docs/LOCAL_VISION.md) for supported loops and recovery limits.

On a Mac with developer tools, choose **[New workflow](http://127.0.0.1:8765/app#new) → Try pricing tiers → Read frames locally**. The [11-second recording](docs/media/tiers-recording.mp4) combines a Microsoft Excel capture of synthetic invoices with simulated VBA and pivot screens. Verify the four suggested steps. The Low tier should show 75% for January and 25% for February, stored as 0.75 and 0.25.

For an exact lookup, open [New workflow](http://127.0.0.1:8765/app#new) and choose **Try lookup and pivot → Read frames locally**. The simulated recording maps seven orders to regions, removes a duplicate, keeps Open orders and summarizes sales by quarter. Review the translated steps and reference check before running. The recording shows a short VBA procedure. Unsheet never runs it.

Choose **Try multi-step Excel → Read frames locally** on a Mac with Xcode Command Line Tools. Check the seven-step draft against the included reference before running. The [local recording guide](docs/LOCAL_VISION.md) explains repeated formulas, filter changes and the two sort levels.

For a shorter example, open [New workflow](http://127.0.0.1:8765/app#new) and choose **Try Excel formulas → Read frames locally**. Apple Vision reads four formula bars and a sort dialog from Excel window captures with synthetic orders. Check the proposed sort and fill-down assumptions, then review and run the workflow. The helper compiles on first use.

With Apple Vision or a supported local Qwen model in Ollama on 127.0.0.1:11434, open **New workflow → Try a local video example → Read frames locally**. Review the timestamp evidence, select **Review suggested workflow**, then **Run workflow**. The six-row sample should produce West 220, Northeast 220 and Midwest 114. The example uses the same recording path as a user upload.

For a formula example, open [New workflow](http://127.0.0.1:8765/app#new), choose **Try a formula recording**, then **Read frames locally**. The clip shows four operations. Check that `=B2*C2` uses Units and Price. Review and run the draft. The expected regional totals are West 40 and North 30. All five examples include synthetic inputs and independent reference files.

Apple Vision reads up to 24 frames per scan. Selecting Qwen sends up to eight frames to local Ollama. Use **Focus on part of the recording** to rescan a time range or choose one display. It reads visible English operation titles, dialogs and same-row arithmetic. You can select 9B if installed, resample a paused frame or [correct the readings](docs/LOCAL_VISION.md) without a second model call. The local parser checks actions against one main input and up to eleven lookup inputs. Review every proposal. Short actions, speech, and uncaptioned gestures can be missed. Written instructions are handled separately through **Generate workflow**. Run `npm test --prefix tests/browser -- --vision` with a supported Chrome installation for a live local check.

## Reusing a report when the export changes

Open **Workflows** and select a saved workflow. If a fresh file has renamed columns, the editor suggests unambiguous matches based on spelling, spacing and capitalization. Choose the correct sources and select **Apply mapping to draft**. Run and check the result before saving a new version. **Version history** shows the differences from the latest saved definition and can reopen an earlier draft.

Open **Templates** to create a separate workflow from any saved definition. The copy starts with empty file bindings. **Step results** traces the output through each transformation, including secondary inputs, counts and measured operation time.

[Column repair](docs/screenshots/repair.png) · [Data lineage](docs/screenshots/lineage.png)

## Schedule a recurring run

Save a workflow and bind its inputs. Open **Schedule this workflow**, choose an interval and select **Create schedule**. The workspace pins the saved version and defaults to fixed file IDs. Use [Watch a folder](docs/INBOX.md) for new exports or feed a folder with the optional [Google import command](docs/GOOGLE_SYNC.md). Replacing a file on your desktop does not update the uploaded copy. In **Schedules**, inspect the last result, run immediately, pause, resume or delete. Keep the local server running for automatic execution.

## Export and run outside the workspace

**Automation bundle** downloads a ZIP with a Python script, JSON definition, validation report, requirements, instructions and a DuckDB query for supported workflows. Source spreadsheets are excluded. Review the validation report before sharing because mismatch examples can contain cell values. See [SQL export](docs/SQL.md) for supported operations and input types.

Run a downloaded JSON definition directly from this checkout with:

```sh
python3 -m unsheet run examples/workflows/sales.json --input examples/datasets/sales-sales.csv --output sales-summary.csv
```

### Standalone execution

Download the script from the **Python** tab. With the sales example:

```sh
python3 unsheet-workflow.py --input examples/datasets/sales-sales.csv --output sales-summary.csv
```

For reconciliation, pass `--input transactions=path/to/orders.csv --input customers=path/to/customers.csv`. Use `--sheet INPUT_ID=SHEET_NAME` to select a worksheet in a multi-input workflow.

## Configuration

By default, Unsheet listens on loopback and creates `.unsheet/unsheet.sqlite3`. Use `--port 8766` or `--data-dir /path/to/private/workspace` for a separate workspace. SQLite stores uploaded data, workbook sources when needed for sheet selection, version snapshots, recordings, and run artifacts.

The optional OpenAI mode sends instructions and column metadata for workflow generation. With recording consent, it sends the selected MP4, instructions, and column names to OpenAI for review. Use an API project with suitable access and budget.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-openai.txt
export UNSHEET_PROVIDER=openai
export UNSHEET_OPENAI_MODEL=gpt-6.3-astra
# Set OPENAI_API_KEY securely in the shell before starting.
python -m unsheet.server
```

See [Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs) and [Video understanding](https://developers.openai.com/api/docs/guides/tools-video-understanding). The adapters have been tested with a mock transport. Live model access and quality require verification with your API project.

## Architecture

```mermaid
flowchart LR
  Browser[Browser] --> API[Loopback HTTP API]
  API --> Intake[Spreadsheet intake]
  API --> Provider[Workflow proposal provider]
  API --> Engine[Validated workflow engine]
  API --> Store[(SQLite)]
  Engine --> Export[CSV and standalone Python]
  Engine --> Checks[Expected output comparison]
```

The workflow definition is JSON. The server interprets it through a fixed transformation registry. Calculated columns use a restricted arithmetic language. See the [architecture](docs/ARCHITECTURE.md) and [registry](unsheet/engine.py).

## HTTP API

```sh
curl http://127.0.0.1:8765/health
curl http://127.0.0.1:8765/api/templates
curl -X POST -H 'Content-Type: application/octet-stream' \
  --data-binary @examples/datasets/sales-sales.csv \
  'http://127.0.0.1:8765/api/files?name=sales.csv'
```

See the [API reference](docs/API.md) for request bodies, workbook selection, validation, and exports.

## Verify locally

```sh
make lint
make test
```

The optional SDK contract tests run when `requirements-openai.txt` is installed and use an in-memory transport. See [contributing](CONTRIBUTING.md) for browser tests and reproducing screenshots.

## Privacy and roadmap

The default server is a single-user local MVP. Keep the server on your machine. See [security](SECURITY.md) for limits, data handling, and reporting, and [known limitations](docs/KNOWN_LIMITATIONS.md) for feature boundaries.

The next product milestone is repeatable recording-to-workflow evaluation across spreadsheet tools and real-world task variations, followed by a supervised two-export customer pilot. See [handoff](docs/HANDOFF.md) for the demo and recommended sprint.

## License

[MIT](LICENSE) © 2026 Anoop Ibrampur
