# Security and privacy

Unsheet is a single-user application that binds to loopback. Run it on a trusted machine. It has no authentication or project-level access control. Avoid routing it through public tunnels or reverse proxies.

Uploaded spreadsheets and recordings stay in the local SQLite database unless the configured recording adapter is explicitly asked to send the recording to OpenAI. The optional text adapter sends instructions and column names and types. Recording analysis can also use the written instructions and input column names. Keep sensitive values out of instructions. The local provider makes no outbound requests.

An XLSM upload is read as worksheet XML. The original workbook, including any embedded project, is stored locally for sheet selection. The reader does not open Excel, invoke VBA, resolve external references or load a macro project. Visible VBA in a recording is untrusted text. The parser accepts a restricted set of table operations and validates the whole procedure before proposing those steps. Review the result against the original procedure and an independent reference file.

The intake pipeline bounds upload and table size, rejects unsupported formats, and reads cached Excel formula results without evaluating workbook code. The workflow engine validates operation parameters and evaluates only allowed arithmetic. CSV export prefixes formula-like text with an apostrophe. Run artifacts can retain data derived from a deleted source. Deletion through the app does not guarantee physical erasure from database pages or backups.

Report suspected vulnerabilities privately through the repository owner's contact channel. Include affected version and observable impact using synthetic data. Keep credentials and customer files out of reports.

Choosing **Read frames locally** processes sampled stills on the local server using Apple Vision in memory or Ollama on loopback. The Mac helper compiles from bundled Swift source in a private temporary directory. These images can include any visible information in the uploaded video.

## Optional services

The separate [pilot entry point](docs/PRIVATE_BETA.md) requires client certificates and isolates workspace files. Its retention worker is opt-in and covers runs and recordings only. Protect the host disk and backups separately. A local [inbox](docs/INBOX.md) is a separate directory on disk. Removing a schedule does not remove its exports. Only write approved data there.

The optional [Google import](docs/GOOGLE_SYNC.md) and [sandbox billing](docs/PILOT.md) commands use dedicated environment variables and fixed HTTPS destinations. Run them separately from the app and keep secrets out of browser storage, screenshots and command history. No billing or Google credentials are required for local analysis.

## Optional browser correction memory

Saving a correction stores the original and edited reading, including visible values or VBA, input roles and column names and types in local storage for this origin. Anyone with access to the same browser profile may read it. Avoid saving sensitive text on a shared device. Clearing a recording or the server database leaves these pairs intact. Use **Clear saved corrections** in the recording panel or clear site data. No video frames or table rows are stored by this feature. Acceptance sends the revised reading to the local proposal endpoint for validation.
