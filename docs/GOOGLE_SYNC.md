# Optional Google imports for a local inbox

This command makes one read-only HTTPS request for one chosen Google Drive file or one tab of a native Google Sheet. It checks the table against the schedule's original input and atomically replaces its local export only when the contents change. It does not list files, modify Google data, or require new packages.

## Prerequisites

- Use a local macOS or Linux [inbox schedule](INBOX.md). The schedule ID is the last folder name in its inbox path. Dedicate a separate schedule to each Google source so the newest-file rule cannot select an unrelated export.
- Use a project with the relevant API already enabled. Supply an existing authorized OAuth access token through the process environment variable `UNSHEET_GOOGLE_ACCESS_TOKEN`, ideally through a process-scoped secret manager. Never paste tokens into commands, source files, logs or chat. The connector cannot sign in or refresh credentials.
- Prefer the narrowest existing access. Google's [Drive scope guidance](https://developers.google.com/workspace/drive/api/guides/api-specific-auth) describes per-file access with `drive.file` and read-only access with `drive.readonly`. For Sheets, `spreadsheets.readonly` permits reading spreadsheets. [Sheets permissions](https://developers.google.com/workspace/sheets/api/scopes) apply at file level, even when a request reads only a tab. Check that the existing token already covers the intended file.

From the checkout, replace the example IDs with the selected schedule ID and Google file ID. Use an ID alone, without the URL. Pass `--data-dir` if the workspace uses a different data directory.

```sh
python3 -m unsheet.google_sync --schedule SCHEDULE_ID --file-id DRIVE_FILE_ID --format csv
python3 -m unsheet.google_sync --schedule SCHEDULE_ID --file-id DRIVE_FILE_ID --format xlsx
python3 -m unsheet.google_sync --schedule SCHEDULE_ID --file-id SPREADSHEET_ID --format sheets --sheet 'Weekly sales'
```

Choose the single command appropriate to the source. For recurring imports, invoke that command from a trusted local scheduler with a current token before each check. Avoid overlapping imports. The Unsheet scheduler monitors the local inbox independently. A paused schedule can receive a file but does not run it automatically. Click **Run now** after a successful import to test immediately.

## Data handling and limits

- For stored CSV or XLSX files the connector reads [Drive files.get](https://developers.google.com/workspace/drive/api/reference/rest/v3/files/get) with `alt=media`. Workbooks use the original selected worksheet or the first worksheet if none was pinned.
- Native Sheets use [spreadsheets.values.get](https://developers.google.com/workspace/sheets/api/reference/rest/v4/spreadsheets.values/get) with a quoted [tab name](https://developers.google.com/workspace/sheets/api/guides/concepts). The export contains calculated values in UTF-8 CSV. Display formats such as currency and zero padding can be lost. Dates use sheet-formatted strings. The first row must contain headers. Blank trailing cells are padded.
- The existing 20 MB intake limit also applies to the raw Google response, including JSON. Download failures, redirects, invalid sheets, incompatible columns and rejected data leave the previous export in place. Watch the command exit code and stderr. Import errors do not create an Unsheet run or pause the local schedule.
- The command writes `google-<source identifier>.csv` or `.xlsx` inside the selected inbox. Files persist until removed. Keep raw files private and treat them as untrusted data when opening them in other spreadsheet tools.

## Verification

```sh
python3 -m unittest discover -s tests -p test_google_sync.py -v
```

The tests mock Google HTTP responses and exercise real local files, schema checks, a schedule run and interrupted writes. Live Google authorization, shared drive restrictions and real quota behavior remain unverified.
