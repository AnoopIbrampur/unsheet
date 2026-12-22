# Unsheet handoff

## WHAT TO TRY FIRST

1. Open [the sales demo](http://127.0.0.1:8765/app?demo=sales) on the Mac. If a server is unavailable, run `make dev` from this checkout.
2. Select **Generate workflow**. The eight proposed steps remove duplicate transactions, normalize regions, exclude cancelled orders, calculate net revenue, and group and sort the result.
3. Select **Run workflow**. Expect 5,945 input rows and five output regions. Open **Validation** and look for **Matches the expected output**.
4. Download the CSV or the Python script, then save the workflow. Open **Workflows** and bind a different compatible spreadsheet to try a rerun.

To try the recording path, upload [the synthetic MP4](media/sales-recording.mp4) under **Reference screen recording**. It shows a short, original spreadsheet walkthrough. The local provider offers playback and manual review. For local timestamped proposals, follow the Apple Vision or Qwen examples in the README.

See the [captioned walkthrough](media/unsheet-tour.mp4), [local video correction guide](LOCAL_VISION.md) and [pilot plan](PILOT.md). No API key is needed to run the installed local vision models.

## What shipped

- A landing page with a computed interactive pipeline preview and a local dashboard backed by persisted workflow and run counts.
- CSV, XLSX and data-only XLSM intake, alternate worksheet selection, schema, row previews, and file removal.
- Explainable proposal review, editable steps, 25 registered operations, multi-input reconciliation, before/after and expected-output validation.
- Workflow and version storage, version drafts, execution history, downloadable CSV, JSON definition, validation JSON, and standalone Python.
- Four repeatable synthetic demos with independent reference results.
- A local source-to-expected comparison that can propose projection, renames, and exact deduplication when the candidate reproduces the reference.
- Local recording intake and playback, an opt-in OpenAI text provider, and a consent-driven video adapter with timestamps and uncertainty.
- Desktop and mobile screenshots, an original short recording, CI configuration, and API documentation including `/openapi.json`.

## Reuse and inspection

On rerun, match changed source headers to required columns in the draft. Save the mapping as a new version or use **Templates** to create a separate copy. **Version history** compares each stored definition with the latest one. **Step results** traces the main input and secondary join inputs, with before and after counts. Timings measure the operation calls and exclude intake, profiling, persistence and network overhead.

## Automation tools

**Schedules** repeats a saved version with fixed files or a [watched inbox](INBOX.md) while the server runs. [Google imports](GOOGLE_SYNC.md) are optional. Use **Run now** to test a schedule immediately. Opening a successful run exposes the standalone Python script, a DuckDB query where supported, and a portable ZIP. The ZIP includes validation details and excludes the original spreadsheets. The CLI accepts the same JSON workflow with `python3 -m unsheet run`.

## Verification

Use `make setup`, `make lint`, and `make test`. See [the browser runner](../tests/browser/) and [contributing](../CONTRIBUTING.md) for Chrome verification. With the OpenAI dependencies installed, the unit suite includes SDK contract tests that use in-memory responses.

The acceptance suite exercised the sales demo end to end, extracted the exported script into a separate directory, matched its CSV byte for byte, restarted the service, accessed the saved workflow, reran against a different compatible file, and checked the error for a missing schema. Browser verification covered the landing preview, builder, file upload and inspection, proposal editing, downloads, saved workflow reruns, input errors, run history, local recording preparation, and mobile layout. The [screenshots](screenshots/) show the tested user journeys.

## Repository and setup

The local checkout uses Python 3.11+, SQLite, and native browser modules. Python 3.13.7 and installed Chrome were used for local verification. Node.js runs syntax and browser test tooling. The default path has zero external runtime dependencies.

The repository is private under the authenticated GitHub account. Main is the working branch. See the repository's commit history and Actions for the pushed revision and hosted test state. [GitHub repository](https://github.com/AnoopIbrampur/unsheet) · [GitHub Actions](https://github.com/AnoopIbrampur/unsheet/actions)

A private, single-user browser preview runs only on the Mac's loopback address. Use ChatGPT Remote to check the Codex conversation from a paired phone. Pairing and verification require the physical phone. [OpenAI Remote setup](https://learn.chatgpt.com/docs/remote-connections#setup-mobile-access)

## Credentials and boundaries

- The local demo and validation require no credentials.
- Live OpenAI text and recording analysis require `OPENAI_API_KEY`, an authorized budget, and access to the configured model. No live OpenAI requests were used during development.
- Live extraction accuracy and failure modes remain unverified. MOV and WebM can be reviewed locally. The optional video adapter currently expects MP4.
- The app supports local recurring runs and compatible DuckDB SQL exports. The separate [pilot](PRIVATE_BETA.md) uses operator-issued client certificates and isolated databases. No public service has been deployed. Keep it on the local machine. See [security](../SECURITY.md) and [known limitations](KNOWN_LIMITATIONS.md).
- No license has been selected. Choose a license before any planned open-source release. The local default requires no other founder action.

## WHAT I WOULD BUILD NEXT

1. Collect a small evaluation corpus of synthetic and consented screen recordings with known workflows, then score operation accuracy and timestamp evidence.
2. Benchmark the live video adapter on those recordings and measure whether users can fix the uncertain steps without replaying the whole recording.
3. Extend the reviewed column mapping flow with type-change detection and a preview of changed values.
4. Compare outputs across two runs in addition to comparing their definitions.
5. Add Google sign-in and token refresh, source history and retry controls.

For the first customer validation, recruit three operations analysts who manually reconcile exports or produce weekly reports. Ask each to provide two consecutive runs using synthetic or approved, redacted data. Watch them create the first workflow and rerun it on the second file. Track time to approved output, corrections required, discrepancies against their existing process, and whether they choose to reuse it the following week.

A second autonomous sprint should first harden recording evaluation and schema repair, then ship one validated workflow from a real pilot end to end. Use exact-output parity on the second spreadsheet as the release criterion.
