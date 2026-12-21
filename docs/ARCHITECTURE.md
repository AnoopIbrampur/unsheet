# Architecture

## Request and data flow

The browser loads static native modules from the same loopback origin as the API. `unsheet.server` bounds request reads and delegates to the intake, engine, provider, and SQLite store. The server accepts loopback hostnames and same-origin requests. Application persistence is confined to the configured data directory. The default uses a single SQLite database in WAL mode.

An uploaded spreadsheet is normalized to a table of named columns and scalar values. Intake stores the full table and a bounded profile. XLSX sources are retained to support choosing another worksheet. File IDs and workflow IDs are server-assigned. The execution API resolves input bindings in a SQLite snapshot so a concurrent file change cannot mix different reads.

A proposal is a JSON definition with declared inputs and an ordered list of operations. The generation endpoint creates a proposal without running it. The deterministic registry validates parameters, compiles restricted arithmetic, validates declared columns at run time, and produces output and reports. Joins and reshaping enforce output limits. Transport reports keep previews bounded. The full CSV is exported from the stored output.

SQLite creates each workflow version and updates the current snapshot in one transaction. Re-saving an identical definition keeps its current version. Runs store a definition snapshot plus the output and validation report, so changing a workflow does not alter past results. Successful execution and matching an expected output are distinct run states. An expected-output mismatch yields a review state and preserves the output for inspection.

## Providers and recordings

The local provider handles explicit column operations and example instructions. The optional OpenAI text adapter uses a structured envelope, validates transformed parameters with the same registry, and passes schema metadata without rows. The video adapter adds validated timestamp ranges and observed evidence. It uploads an MP4 after consent, passes the written description and column names to the documented Responses video tool, and attempts provider file deletion in a cleanup block. Manual review uses playback. On macOS the browser selects up to 24 changed frames, and a Swift helper returns text boxes via pipes. Python matches controls and same-row formulas to the evolving schema. Local Qwen can also transcribe sampled headings and propose steps for confirmation.

## Export

The generated Python script includes the vetted parser and engine source alongside the selected workflow definition. It reads local inputs and atomically replaces the selected output path only after a successful run. The application does not execute its generated scripts.

## Scaling boundary

SQLite and in-process tables fit a loopback portfolio MVP. Production would need authenticated ownership, durable job queues, isolated resource budgets and retention, structured logs, migrations, and a separate blob store. Those changes should preserve the definition format and deterministic execution semantics.

## Local recurring execution

A single worker per server polls SQLite every five seconds. Each schedule references one immutable workflow version and initial uploaded file IDs. A watched schedule substitutes a validated fresh table for one input role in memory. The schedule stores a content digest and the latest accepted modification time. Missed intervals produce one run on restart. The next interval starts at completion. A manually requested run leaves the regular deadline in place.

A worker obtains an exclusive claim inside a short SQLite write transaction. Execution runs outside the transaction. A second transaction checks claim ownership, stores the report, and advances the deadline together. A stale claim expires after 15 minutes. Pausing a running automatic schedule invalidates its claim, discarding pending results. A failed evaluation pauses the schedule and retains an error report. Deleting a saved workflow cascades to its schedules. Historical run snapshots remain accessible.

## Private pilot

The optional HTTPS service authenticates a client certificate before selecting a workspace. Each participant has a separate SQLite store and scheduler. Resource limits and maintenance are described in [the pilot guide](PRIVATE_BETA.md). The default local server remains separate. External Google and sandbox checkout commands run independently and receive no access through the web UI.

## Portability

The JSON CLI and generated script share the same input and output handling. A successful run can be packaged locally as a ZIP. DuckDB SQL generation uses the stored input column names and emits a query for supported transformations. SQL is only downloaded, with parity checks performed in isolated test databases.
