# How reliably does Unsheet read Excel recordings?

The benchmark used 100 scripted recordings of Microsoft Excel on one Mac. Each task had a unique starting CSV and video. The browser received only those two files. The scorer compared the entire result with the visible Excel table, including headers, row order, blank cells and values. It scored normalized workflow steps separately.

| Browser reader | Exact table | Exact steps | No automatic result | Wrong tables |
| --- | ---: | ---: | ---: | ---: |
| [Frozen before capture](https://github.com/AnoopIbrampur/unsheet-demo/commit/29b4286) | 49/100 | 49/100 | 51 | 0 |
| [Revised using those recordings](https://github.com/AnoopIbrampur/unsheet-demo/commit/4dcf3b1) | 96/100 | 96/100 | 4 | 0 |

Only the first run used unfamiliar recordings. The revised reader recovered 47 cases and retained all 49 previous successes. A later study on unseen recordings is reported below. Zero wrong tables on these runs gives no guarantee about future files.

## Unseen recordings, 28 December 2026

The cases, expected answers, scoring rules and both reader versions were fixed and hashed before any recording. Excel then ran 138 new scripted tasks on the same Mac. Each reader read each recording once. A second count, made without the scoring script, gave the same totals.

| Recordings | Public reader 1dca057 | Updated reader 839cab1 |
| --- | ---: | ---: |
| Same kinds of task and tables as the 96/100 benchmark, new data | 46/50 (92%, 95% CI 81-97%) | 46/50 (92%, 95% CI 81-97%) |
| More natural tasks and new subjects | 42/60 (70%, 95% CI 57-80%) | 42/60 (70%, 95% CI 57-80%) |
| Worksheets of 60 to 800 rows | 0/24 | 20/24 (83%, 95% CI 64-93%) |
| Rules the reader does not support | 4/4 declined | 4/4 declined |

No reader returned a wrong table for a recording. Every miss was a decline or a request to choose between rules. On the first group every correct table also had the exact steps.

The first row says the 96/100 result mostly holds for similar recordings. The second says it does not carry over to new subjects. Of the 17 declines on short sheets, 8 had a title or ID misread in the first or last frame. In the other 9 every value was readable, often joined to the neighboring cell.

### Replacement spreadsheets

Each supported short recording was followed by two ordinary replacement sheets and one built to expose a wrong rule, 330 in all. Correct answers came from a separate implementation of the rules that had agreed with Excel on 168 of 168 earlier sheets.

| Replacement sheets | Public reader | Updated reader |
| --- | ---: | ---: |
| Correct without help | 186 | 228 |
| Correct after the reader asked for the filter cutoff | 0 | 36 |
| Wrong table | 52 | 0 |
| No table (recording declined, rule not chosen or sheet refused) | 92 | 66 |

The updated reader asks for a cutoff when a new row falls in the range the recording could not settle. The count of 36 assumes the person gives the right cutoff.

### Limits of this study

One Mac, one Excel version, fictional data and scripted actions. Both readers and the tasks were built by the same project. This set is development data from now on, so later scores on it will not show unseen accuracy. [Download the per-case results](unseen-results.csv)

## What changed

Excel selection borders sometimes looked like trailing digits. The revised reader rereads affected crops at higher resolution and checks uncertain text against other cells in the same row. It also handles filter icons next to calculated headings. A workflow must still match corroborated final frames before it can run.

The four remaining cases required confirmation. Three involved sorting after deduplication and one involved filtering a calculated column. Several rules produced identical rows. The planned rule appeared among the choices in all four cases.

## Scope

The inputs were fictional, fully visible tables with 7–13 data rows at 95–130% zoom. Tasks included filters, sorting, duplicate removal, filling blanks, calculations, lookups and combinations. Two interrupted captures were discarded and recorded again before scoring. No manual corrections or retries were allowed during scoring. The runs used different levels of concurrency, so their timings are not directly comparable.

These examples do not measure independent human usage, arbitrary workbooks, hidden operations, PivotTables or VBA. See the [human recording protocol](https://github.com/AnoopIbrampur/unsheet-demo/blob/main/REAL_RECORDINGS.md) for the separate study.

[Download the per-case comparison](recording-results.csv)
