# Local HTTP API

Base URL is `http://127.0.0.1:8765`. JSON requests use `Content-Type: application/json`. Upload endpoints accept the raw file body and a percent-encoded `name` query parameter. Failure responses use `{"error":"message"}` with an appropriate HTTP status.

| Method and path | Request and result |
| --- | --- |
| GET /health | Returns local server state and active provider. |
| GET /api/dashboard | Returns persisted run data, counts, and recent workflows. |
| GET /api/templates | Lists the synthetic demos. |
| POST /api/demos/{id} | Creates or reuses the example inputs and expected output. Returns descriptors, prompt, and definition. |
| GET /api/operations | Lists the supported registry operations and field requirements. |
| POST /api/files?name=`FILE` | Upload a CSV, XLSX or XLSM. Optional `sheet` selects an Excel worksheet. Embedded VBA is inactive. |
| GET /api/files, GET /api/files/{id} | Read descriptor fields including schema, sheets, and a preview. |
| POST /api/files/{id}/sheet | Send `{"sheet":"Report"}` to load another worksheet as a separate file. |
| DELETE /api/files/{id} | Remove a source file. |
| POST /api/workflows/generate | Send `{"instruction":"Trim region","inputs":{"input":"FILE_ID"}}`; returns a validated proposal. |
| POST /api/workflows/infer | Send one role binding and `expected_id` to compare source and expected files. |
| GET /api/workflows, GET /api/workflows/{id} | List workflows or retrieve the latest definition. |
| POST /api/workflows, PATCH /api/workflows/{id} | Send `{"workflow":{...}}` to save a definition. |
| GET /api/workflows/{id}/versions | Retrieve immutable prior and current definition snapshots. |
| GET /api/workflows/{id}/python or /json | Download the standalone script or definition. |
| POST /api/runs | Send a workflow and file bindings to execute. |
| POST /api/workflows/{id}/execute | Run the saved workflow with the requested file bindings. |
| GET /api/runs, GET /api/runs/{id} | Retrieve execution history or a run report and preview. |
| GET /api/runs/{id}/sql | Download DuckDB SQL. An unsupported step returns 422 with a reason. |
| GET /api/runs/{id}/bundle | Download a portable ZIP for a successful run. |
| GET /api/schedules | List recurring runs, pinned versions, file bindings, and status. |
| POST /api/schedules | Supply a saved workflow ID, version, input bindings and interval in whole minutes. |
| PATCH /api/schedules/{id} | Pause or resume using the boolean field `enabled`. |
| POST /api/schedules/{id}/run | Run now, retaining the existing deadline and pause state. |
| DELETE /api/schedules/{id} | Remove the schedule and keep previous run reports. |
| GET /api/runs/{id}/download | Download the complete CSV output. |
| GET /api/runs/{id}/python or /json | Download the standalone script or definition captured for the run. |
| GET /api/runs/{id}/validation | Download a JSON report with step and dataset summaries. |
| POST /api/recordings?name=`FILE` | Upload an MP4, MOV, or WebM. An optional `duration` in seconds supplies browser metadata. |
| GET /api/recordings/{id}/media | Stream a locally stored recording with byte range support. |
| POST /api/recordings/{id}/analyze | Send `inputs`, optional `instruction`, and explicit `send_to_openai` consent if applicable. Returns observations, ambiguities, and an optional proposal. |
| DELETE /api/recordings/{id} | Remove an uploaded recording. |

The machine-readable OpenAPI description is available at `GET /openapi.json`.

## Run request

```json
{
  "workflow": {
    "name": "Tidy sales",
    "inputs": [{"id":"input","required_columns":["region"]}],
    "steps": [{"operation":"trim","columns":["region"]}]
  },
  "inputs": {"input":"FILE_ID"},
  "expected_id": "OPTIONAL_EXPECTED_FILE_ID",
  "tolerance": 0.000001,
  "ordered": false,
  "keys": ["region"]
}
```

Omit `expected_id` to run without a reference file. `tolerance` is an absolute numeric tolerance. Omit `keys` to compare rows in order or by multiset. Key comparison aligns named columns and requires unique, non-null keys on both sides.

`completed` indicates execution succeeded. `warnings` indicates execution succeeded with warnings. `verified` indicates the result matched the supplied reference. `review` indicates a comparison mismatch or an invalid comparison configuration. `failed` indicates the workflow did not produce output.

## Column mappings

An input may contain `"column_mapping": {"transaction_id": "Transaction ID"}`. Keys are required workflow columns and values are actual source headers. Sources must be distinct. A file containing both the original and replacement header requires review. Execution applies the mapping before the first step for each input. The original sheet stays intact and the standalone script carries the same mapping.

Local recording analysis uses `GET /api/recordings/local` for availability, `POST /api/recordings/example` for the synthetic data and video (append `?example=formula` for the arithmetic clip or `?example=excel` for Mac Excel captures or `?example=complex` for the mixed sort example or `?example=advanced` for lookup, macro and pivot inputs), and `POST /api/recordings/{id}/local` with 1–12 input bindings and an ordered `frames` array containing `time` in seconds and `image` as base64 JPEG data. Pass `model` explicitly for `apple-vision` (24 frames). Qwen accepts eight frames. Each encoded image is limited to 800,000 characters and the JSON body to 12,500,000 bytes.

Use `?example=stock` for the single-input scrolling macro. Local analysis can return `gap_times` for a bounded second pass on unresolved macro fragments. Preserve the original readings and combine them in time order before calling `/propose`.

For the advanced example or `?example=tiers` pricing demo, use the returned `inputs` descriptors to bind both `input` and `Rates`. Send their file IDs by role. On both local endpoints set `primary` to the main input role. This defaults to `input` if present or the first supplied role. Match other role names to the sheet or table used in the formula, replacing spaces with underscores. The worksheet selection endpoint creates a separate descriptor for each selected sheet.

For a rescan, optional `prior` readings must precede the first new frame. They establish column order. A result using earlier context has a null workflow. Merge the returned readings into the timeline and call the proposal endpoint with at most 32 readings. The server returns `analysis_seconds` excluding browser sampling.

Both local analysis and proposal endpoints accept optional `expected_id`, `ordered`, `tolerance` and `keys` using run comparison semantics. Completed drafts with a reference include `reference_check` with a summary message and `matched` (true, false or null if comparison failed). This check creates no saved run. The preview reports row counts for applied actions and marks duplicate formulas with `repeated_formula`. Resolve conflicting readings before expecting an executable draft.

The availability response lists installed supported models. Optionally send `model` with a local scan. GET `/api/recordings/{id}/progress` shows the completed frame count. POST there to stop after the current frame. POST `inputs` and a time-ordered `readings` array to `/api/recordings/{id}/propose` to rebuild a draft offline. Each reading includes numeric `time` in seconds and strings `heading`, `subtitle` and `controls` of up to 500 characters each. A `Macro` or `Macro fragment` reading permits 3,000 characters in `controls` with a limit of 500 per line.

On local systems supporting inboxes, set `watch_role` to an input role on schedule creation. See [inbox behavior](INBOX.md). The [private pilot](PRIVATE_BETA.md) uses a separate authenticated origin and disables local inboxes and Ollama.
