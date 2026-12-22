# Local recording benchmark

These 150 six-second videos are **generated simulations**. Each uses a different three-step sequence across accounting, inventory, sales, payroll, operations and finance. The tasks combine filtering, sorting, deduplication, calculation, column renaming, filling blanks and grouping. A separate Python implementation computes ordered answers from 24 input rows per task. The browser receives only the screen text, domain and case number. The reader receives the input table and sampled frames. The evaluator compares the result after execution.

## Measured on this Mac

| Apple Vision run | Exact screen text | Correct output | Incorrect draft | No draft | Median / p95 |
|---|---:|---:|---:|---:|---:|
| Light panels, initial | 271/324 | 62/108 | 46 | 0 | 300 / 372 ms |
| Light panels, after heading fix | 324/324 | 108/108 | 0 | 0 | 297 / 370 ms |
| Dark side panels, first exposure | 0/126 | 0/42 | 0 | 42 | 655 / 959 ms |
| Dark side panels, after layout fix | 126/126 | 42/42 | 0 | 0 | 582 / 771 ms |

The initial reader skipped the Fill missing heading in 53 cases. Seven outputs still matched because other steps masked the omission. On dark panels a grid row next to the title caused the caption detector to ignore the whole panel. The revised reader checks for a gutter and aligned field labels. The 42 additional sequences were unseen at first exposure and are now regression cases. Both reruns used zero manual edits. Incorrect drafts and missing drafts are reported separately. No human editing time was measured.

An exact screen requires an exact match of the heading, subtitle and controls within its two-second interval. A correct output requires identical column names, row order and cell values. Elapsed time adds Chrome sampling and local OCR, proposal and execution, with a warm Swift helper. It excludes video generation, setup, HTTP, rendering and user review. The sampler uses three resolutions per layout. Scores describe only these controlled tasks. They do not measure accuracy on third-party Excel recordings, unseen interfaces, real VBA projects, audio or hidden actions.

## Reproduce

From the repository root, run the transcription-only checks on any supported Python installation.

```sh
python3 -m unittest discover -s tests -p test_recording_benchmark.py
```

For the video path use macOS with Apple Vision and Swift, FFmpeg with libx264, Node, Playwright from tests/browser and a Chromium browser. Set FFMPEG or UNSHEET_CHROME_PATH to the executable path if needed. The generator cleans up its own temporary media directory. The JSON lines contain only synthetic measurements and any mismatched readings.

```sh
npm ci --prefix tests/browser
npx --prefix tests/browser playwright install chromium
set -o pipefail
node tests/browser/benchmark.cjs | python3 -m benchmarks.evaluate --video > /tmp/unsheet-light.jsonl
node tests/browser/benchmark.cjs --holdout | python3 -m benchmarks.evaluate --video --holdout > /tmp/unsheet-dark.jsonl
python3 -m benchmarks.report /tmp/unsheet-light.jsonl /tmp/unsheet-dark.jsonl
```

The [run summaries](results.json) retain failed case IDs as well as totals. On a separate local Qwen 3.5 9B check of case 108, the model placed the workbook title above the action names. The initial parser missed the sort and duplicate removal. Reading the action above labeled controls recovered the correct output on rerun in 28.3 seconds of local review time. This is a single example, separate from the Apple Vision timings.
