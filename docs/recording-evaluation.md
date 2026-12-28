# How reliably does Unsheet read Excel recordings?

The benchmark used 100 scripted recordings of Microsoft Excel on one Mac. Each task had a unique starting CSV and video. The browser received only those two files. The scorer compared the entire result with the visible Excel table, including headers, row order, blank cells and values. It scored normalized workflow steps separately.

| Browser reader | Exact table | Exact steps | No automatic result | Wrong tables |
| --- | ---: | ---: | ---: | ---: |
| [Frozen before capture](https://github.com/AnoopIbrampur/unsheet-demo/commit/29b4286) | 49/100 | 49/100 | 51 | 0 |
| [Revised using those recordings](https://github.com/AnoopIbrampur/unsheet-demo/commit/4dcf3b1) | 96/100 | 96/100 | 4 | 0 |

Only the first run used unfamiliar recordings. The revised reader recovered 47 cases and retained all 49 previous successes. Its accuracy on another unseen set remains unmeasured. Zero wrong tables on these runs gives no guarantee about future files.

## What changed

Excel selection borders sometimes looked like trailing digits. The revised reader rereads affected crops at higher resolution and checks uncertain text against other cells in the same row. It also handles filter icons next to calculated headings. A workflow must still match corroborated final frames before it can run.

The four remaining cases required confirmation. Three involved sorting after deduplication and one involved filtering a calculated column. Several rules produced identical rows. The planned rule appeared among the choices in all four cases.

## Scope

The inputs were fictional, fully visible tables with 7–13 data rows at 95–130% zoom. Tasks included filters, sorting, duplicate removal, filling blanks, calculations, lookups and combinations. Two interrupted captures were discarded and recorded again before scoring. No manual corrections or retries were allowed during scoring. The runs used different levels of concurrency, so their timings are not directly comparable.

These examples do not measure independent human usage, arbitrary workbooks, hidden operations, PivotTables or VBA. See the [human recording protocol](https://github.com/AnoopIbrampur/unsheet-demo/blob/main/REAL_RECORDINGS.md) for the separate study.

[Download the per-case comparison](recording-results.csv)
