# How reliably does Unsheet read Excel recordings?

The benchmark used 100 scripted recordings of Microsoft Excel on one Mac. Each task had a unique starting CSV and video. The browser received only those two files. The scorer compared the entire result with the visible Excel table, including headers, row order, blank cells and values. It scored normalized workflow steps separately.

| Browser reader | Exact table | Exact steps | No automatic result | Wrong tables |
| --- | ---: | ---: | ---: | ---: |
| [Frozen before capture](https://github.com/AnoopIbrampur/unsheet-demo/commit/29b4286) | 49/100 | 49/100 | 51 | 0 |
| [Revised using those recordings](https://github.com/AnoopIbrampur/unsheet-demo/commit/4dcf3b1) | 96/100 | 96/100 | 4 | 0 |

Only the first run used unfamiliar recordings. The revised reader recovered 47 cases and retained all 49 previous successes. A later study on unseen recordings is reported below. Zero wrong tables on these runs gives no guarantee about future files.

## Unseen recordings, 28 December 2026

The cases, expected answers, scoring rules and both reader versions were fixed and hashed before any recording. Excel then ran 138 new scripted tasks on the same Mac. Each reader produced one result per recording. A second count of the recording tables, made without the scoring script, gave the same totals.

| Recordings | Public reader 1dca057 | Updated reader 839cab1 |
| --- | ---: | ---: |
| Same kinds of task and tables as the 96/100 benchmark, new data | 46/50 (92%, 95% CI 81-97%) | 46/50 (92%, 95% CI 81-97%) |
| More natural tasks and new subjects | 42/60 (70%, 95% CI 57-80%) | 42/60 (70%, 95% CI 57-80%) |
| Worksheets of 60 to 800 rows | 0/24 | 20/24 (83%, 95% CI 64-93%) |
| Rules the reader does not support | 4/4 declined | 4/4 declined |

No reader returned a wrong table for a recording. Every miss was a decline or a request to choose between rules. On the first group every correct table also had the exact steps.

The 96/100 result roughly holds on similar recordings. It does not carry over to more natural tasks with new subjects, where both readers returned 42 of 60. The second group changed the subjects, the task mix and the cutoffs together, so the study cannot say which of them caused the drop. The update did not improve accuracy on short recordings.

Of the 17 declines on short sheets, 8 had a misread title or ID in the first or last frame. The cause of the other 9 is not established.

### Replacement spreadsheets

Every supported short recording was followed by two ordinary replacement sheets and one stress sheet built to expose a wrong rule. Correct answers came from a separate implementation of the rules that had agreed with Excel on 168 of 168 earlier sheets. The table counts recordings, because the sheets of one recording share one rule. "Correct" means every sheet of that kind was correct.

| Sheets | Recordings | Reader | Correct alone | Correct after a cutoff answer | Any wrong table |
| --- | --- | --- | ---: | ---: | ---: |
| Ordinary | Benchmark-style | Public | 42/50 (71-92%) | 42/50 (71-92%) | 0/50 (0-7%) |
| Ordinary | Benchmark-style | Updated | 40/50 (67-89%) | 46/50 (81-97%) | 0/50 (0-7%) |
| Ordinary | Natural tasks | Public | 31/60 (39-64%) | 31/60 (39-64%) | 6/60 (5-20%) |
| Ordinary | Natural tasks | Updated | 35/60 (46-70%) | 42/60 (57-80%) | 0/60 (0-6%) |
| Stress | Benchmark-style | Public | 25/50 (37-63%) | 25/50 (37-63%) | 17/50 (22-48%) |
| Stress | Benchmark-style | Updated | 38/50 (63-86%) | 46/50 (81-97%) | 0/50 (0-7%) |
| Stress | Natural tasks | Public | 11/60 (11-30%) | 11/60 (11-30%) | 27/60 (33-58%) |
| Stress | Natural tasks | Updated | 35/60 (46-70%) | 42/60 (57-80%) | 0/60 (0-6%) |

Ranges are 95% Wilson intervals. By sheet, the public reader returned 8 wrong tables on 220 ordinary sheets and 44 on 110 stress sheets. The updated reader returned none on either. It asks for a cutoff when a new row falls in the range the recording could not settle, and the "after a cutoff answer" column assumes the person gives the right one.

None wrong here does not mean none ever. In a separate simulation with perfect readings, the updated reader returned 17 wrong tables on 1,440 replacement sheets. All 17 came from removing duplicates and then sorting when the sort changed nothing on screen.

### Limits of this study

One Mac, one Excel version, one window size, fictional data and scripted actions. The study says nothing about recordings made by people. Both readers and the tasks were built by the same project. Worksheets of 60 to 800 rows had no replacement sheet test.

Two captures were interrupted by someone using the Mac and recorded again before any reading. Four reads needed a second start because the page had not begun reading. The public reader's run was stopped once and resumed when the charger changed, and any read in progress was restarted with no saved result. Excel's "Open recovered workbooks?" banner was visible in at least 94 of the 138 recordings. This set is development data from now on, so later scores on it will not show unseen accuracy. [Download the per-case results](unseen-results.csv)

## What changed

Excel selection borders sometimes looked like trailing digits. The revised reader rereads affected crops at higher resolution and checks uncertain text against other cells in the same row. It also handles filter icons next to calculated headings. A workflow must still match corroborated final frames before it can run.

The four remaining cases required confirmation. Three involved sorting after deduplication and one involved filtering a calculated column. Several rules produced identical rows. The planned rule appeared among the choices in all four cases.

## Scope

The inputs were fictional, fully visible tables with 7–13 data rows at 95–130% zoom. Tasks included filters, sorting, duplicate removal, filling blanks, calculations, lookups and combinations. Two interrupted captures were discarded and recorded again before scoring. No manual corrections or retries were allowed during scoring. The runs used different levels of concurrency, so their timings are not directly comparable.

These examples do not measure independent human usage, arbitrary workbooks, hidden operations, PivotTables or VBA. See the [human recording protocol](https://github.com/AnoopIbrampur/unsheet-demo/blob/main/REAL_RECORDINGS.md) for the separate study.

[Download the per-case comparison](recording-results.csv)
