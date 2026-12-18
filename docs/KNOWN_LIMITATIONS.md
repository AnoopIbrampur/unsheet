# Known limitations

- The default generator recognizes explicit column-level instructions and the four demo prompts. Free-form interpretation requires the opted-in OpenAI provider. Confirm proposal assumptions and step order.
- XLSX handling covers conventional worksheets, shared and inline text, numeric and date values, and cached formula results. Formula recalculation, macros, encrypted workbooks, legacy XLS, chart data, and multiple header rows are outside the intake contract. CSV must be UTF-8 and rectangular.
- Spreadsheet uploads are capped at 20 MB, 100,000 rows, 250 columns, and one million cells. Full runs process up to 250,000 rows and two million cells across inputs. The API and browser show bounded previews.
- Large unordered tolerance comparisons may need a key. Numeric parsing preserves leading-zero identifiers as strings.
- File deletion removes the current source entry. Past run snapshots and SQLite backups may still include derived data. There is no retention scheduler, encryption configuration, or audit trail.
- Recordings are capped at 60 MB and 10 minutes. MP4/MOV duration can be read from movie metadata. For WebM, duration comes from browser metadata. The local provider offers playback and manual review. The optional OpenAI path requires consent for MP4 upload. Local Qwen samples up to eight frames and can miss short actions.
- Real OpenAI billing, latency, quotas, and extraction quality have not been measured. SDK request and response contracts were exercised with mocked responses.
- Schedules repeat existing uploads while the server runs. No desktop folder monitoring or remote data refresh is available. DuckDB export covers a [subset of workflows](SQL.md). Authentication and hosted deployment remain future work. Docker Desktop's daemon was stopped in the development environment. The default setup uses Python directly.
- CI covers supported Python versions and the browser acceptance journey. A passing local run does not establish a passing hosted CI run.
