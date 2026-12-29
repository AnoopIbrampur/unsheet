# How reliably does Unsheet read Excel recordings?

The benchmark used 100 scripted recordings of Microsoft Excel on one Mac. Each task had a unique starting CSV and video. The browser received only those two files. The scorer compared the entire result with the visible Excel table, including headers, row order, blank cells and values. It scored normalized workflow steps separately.

| Browser reader | Exact table | Exact steps | No automatic result | Wrong tables |
| --- | ---: | ---: | ---: | ---: |
| [Frozen before capture](https://github.com/AnoopIbrampur/unsheet-demo/commit/29b4286) | 49/100 | 49/100 | 51 | 0 |
| [Revised using those recordings](https://github.com/AnoopIbrampur/unsheet-demo/commit/4dcf3b1) | 96/100 | 96/100 | 4 | 0 |

Only the first run used unfamiliar recordings. The revised reader recovered 47 cases and retained all 49 previous successes. Four later studies on unseen recordings are reported below. Zero wrong tables on these runs gives no guarantee about future files.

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

Of the 17 declines on short sheets, 8 had a misread title or ID in the first or last frame. The cause of the other 9 was not established when this was first published. Tracing all 17 later found that 10 had two titles read as one and 7 had one misread character.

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

## Second unseen study, 29 December 2026

The declines above led to changes in how the reader handles titles that run together and single misread characters. Those changes were checked on older recordings, then sealed with 138 new cases, their answers and the scoring rules. The design stayed the same. The natural and long cases used ten subjects the reader had never been shown. The public reader has the same code as 839cab1 above.

| Recordings | Public reader 839cab1 | New reader 8f6878c |
| --- | ---: | ---: |
| Same kinds of task and tables as the 96/100 benchmark | 45/50 (90%, 95% CI 79-96%) | 46/50 (92%, 95% CI 81-97%) |
| More natural tasks and new subjects | 38/60 (63%, 95% CI 51-74%) | 49/60 (82%, 95% CI 70-89%) |
| Worksheets of 60 to 800 rows | 14/24 (58%, 95% CI 39-76%) | 16/24 (67%, 95% CI 47-82%) |
| Rules the reader does not support | 3/4 declined | 3/4 declined |

On the natural tasks the new reader gained 11 recordings and lost none (exact paired test, p = 0.001). The differences on the other two groups, one and two recordings, are too small to read anything into. The public reader scored lower here than in the first study on every group, most of all on long worksheets, where it fell from 20/24 to 14/24. That drop could be chance or the new subjects. The study cannot separate them.

### A wrong rule

Case 079 filtered a sheet to two departments, which the reader does not support. Every row it kept also had a visit fee of 667 or less, so both readers proposed a fee filter as the only rule. It gave the right table for the recording and wrong tables on two of three replacement sheets. On the third it asked for a fee cutoff that had nothing to do with the task. Excel's filter icon was visible on the Department column and the reader did not use it to reject the fee rule. A person can catch this by reading the proposed step. The first study missed it because all four of its unsupported cases were declined.

### Replacement spreadsheets, supported rules

| Sheets | Recordings | Reader | Correct alone | Correct after a cutoff answer | Any wrong table |
| --- | --- | --- | ---: | ---: | ---: |
| Ordinary | Benchmark-style | Public | 40/50 | 45/50 | 0/50 |
| Ordinary | Benchmark-style | New | 41/50 | 46/50 | 0/50 |
| Ordinary | Natural tasks | Public | 32/60 | 38/60 | 0/60 |
| Ordinary | Natural tasks | New | 40/60 | 49/60 | 0/60 |
| Stress | Benchmark-style | Public | 38/50 | 45/50 | 0/50 |
| Stress | Benchmark-style | New | 39/50 | 46/50 | 0/50 |
| Stress | Natural tasks | Public | 31/60 | 38/60 | 0/60 |
| Stress | Natural tasks | New | 39/60 | 49/60 | 0/60 |

The unsupported cases are left out of this table. Counting them, each reader returned 2 wrong replacement tables, both from case 079.

### What still fails

The new reader declined 13 supported recordings and asked for a choice between rules on 10. The planned rule was among the choices all 10 times. Of the 7 short declines, 5 had one misread letter in a category, such as Low read as LoW. Correcting only that letter in a copy produced a verified rule for all 5, one of them after a choice. The other 2 appear to have a small number missing from the frames that had to match, although other frames showed it. That comes from tracing the readings and was not tested the same way. The 6 long-sheet declines were traced afterwards, as described below.

### Fixes made after this study

These results come from recordings used to make the fixes, so they are not unseen scores.

- The reader now finds Excel's filter buttons by shape and rejects a rule that filters a different column. In new readings of both studies it identified the filtered column in 88 of 94 recordings with a filter. It named no wrong column and raised no false alarm on the other 182. When it cannot see one button per column it makes no claim, and the coincidence in case 079 remains possible.
- All 6 long-sheet declines were traced. In 5 the arrow that expands the formula bar was read as part of the formula. In 1 the filter was only visible before the window scrolled.
- The search for the row of column letters now requires them in order from left to right. Toolbar buttons had been taken for that row in some recordings.

Read again with the fixes, this study's recordings gave 48/50, 51/60 and 22/24 correct tables. All four unsupported cases were declined. Across 426 earlier recordings no result got worse and no table was wrong. In one recording another page element covered the Run button during the test. The cause is not established, and a second run gave the same table as before. The third study below measured them on new recordings.

### Conduct of the study

The limits of the first study apply here too. Two captures did not start and were recorded again before any reading. The disk filled during the public reader's run and stopped it. Four of its readings were saved with a disk error, so they were set aside and read again before anything was graded. All four matched the originals exactly. The run then waited overnight and resumed. Four reads needed a second start. Each reader was graded once, and these recordings are now development data. [Download the per-case results](unseen-results-2.csv)

## Third unseen study, 29 December 2026

This study measured the fixes above on 154 new cases with ten new subjects. The repair of a misread letter in a short category was also included. The cases, answers, both readers and the scoring rules were fixed before recording. The previous reader is 8f6878c, the one measured in the second study. The new reader is a11349b.

| Recordings | Previous reader 8f6878c | New reader a11349b |
| --- | ---: | ---: |
| Same kinds of task and tables as the 96/100 benchmark | 48/50 (96%, 95% CI 87-99%) | 48/50 (96%, 95% CI 87-99%) |
| More natural tasks and new subjects | 47/60 (78%, 95% CI 66-87%) | 48/60 (80%, 95% CI 68-88%) |
| Worksheets of 60 to 800 rows | 14/24 (58%, 95% CI 39-76%) | 14/24 (58%, 95% CI 39-76%) |
| Rules the reader does not support, random data | 10/10 declined | 10/10 declined |
| Rules the reader does not support, look-alike data | 1/10 declined | 10/10 declined |

The filter button check worked on new recordings. The other fixes did not show a gain. They had raised the second study's long worksheets from 16 to 22 of 24 when those recordings were read again, but here both readers got 14. Scores on recordings used to make a fix overstated its effect.

### Look-alike cases

A random sheet rarely has the coincidence behind case 079. Ten unsupported cases were therefore built so that the kept rows also fit a cutoff in another column. They are a stress test and say nothing about how often this happens. The previous reader proposed a wrong rule in 9 of the 10 and returned 8 wrong tables on 30 replacement sheets. The new reader declined all 10.

### Replacement spreadsheets, supported rules

The new reader got 286 of 330 sheets right, 51 of them after a cutoff answer. Another 42 gave no result because the recording was declined or needed a choice. Two were wrong, both from case 077, and the previous reader made the same mistake. That recording removed duplicates and then sorted. The rows left after removing duplicates were already in order, so the sort changed nothing that could be seen, and the reader proposed only the first step.

### What still fails

The new reader declined 19 supported recordings and asked for a choice between rules on 5. The planned rule was among the choices all 5 times. Two subjects account for 14 of the 19. All 7 work order recordings and 7 of 10 menu item recordings were declined. The reader took the letter O in IDs such as WO123 for a zero or a lowercase letter, and the letter I in MI123 for a one. Correcting only the IDs in copies of the readings gave the right table for 9 of the 19, 8 of them from these two subjects. The other 10 have a different or additional cause that has not been traced.

### Conduct of the study

The limits of the first study apply here too. All 154 recordings were captured in one session. Two reads needed a second start. Each reader was graded once, and these recordings are now development data. [Download the per-case results](unseen-results-3.csv)

## Fourth unseen study, 29 December 2026

This study used another 154 new cases and ten new subjects. Each recording in the natural and long groups had two random letters in its IDs. The live reader is a11349b, the new reader of the third study. The new reader here is a578095. It adds a repair for the letters O and I read as digits in an ID, for a stroke read twice in a word and for a filter icon read as part of a heading. Everything was fixed before recording.

| Recordings | Live reader a11349b | New reader a578095 |
| --- | ---: | ---: |
| Same kinds of task and tables as the 96/100 benchmark | 46/50 (92%, 95% CI 81-97%) | 47/50 (94%, 95% CI 84-98%) |
| More natural tasks and new subjects | 47/60 (78%, 95% CI 66-87%) | 47/60 (78%, 95% CI 66-87%) |
| Worksheets of 60 to 800 rows | 17/24 (71%, 95% CI 51-85%) | 17/24 (71%, 95% CI 51-85%) |
| Rules the reader does not support, random data | 10/10 declined | 10/10 declined |
| Rules the reader does not support, look-alike data | 10/10 declined | 10/10 declined |

The repairs showed no gain, although they had raised the third study's natural tasks from 48 to 54 of 60 when those recordings were read again. In the 9 recordings with an O or I in the ID, a split planned in advance, both readers got 5. This time the letter J was often read as a 1 or an I, which the repair did not cover. These scores cannot be compared with the third study, because the ID letters were chosen differently.

The live reader has now been measured on two unseen sets. The filter button check declined all 40 unsupported filters in them.

### Wrong tables

One recording gave a wrong table with both readers, the first in the four studies. The title of a new column, Initial, was read as Initiat. The values were right. Its three replacement sheets carried the same wrong title.

Five other replacement sheets were wrong, from cases 008 and 055. As in case 077 of the third study, a sort after removing duplicates had no visible effect and was left out of the rule. The reader showed a general warning about this during review and none when the rule ran on a new file.

### Replacement spreadsheets, supported rules

The new reader got 277 of 330 sheets right, 41 of them after a cutoff answer. Another 45 gave no result and 8 were wrong.

### Fixes made after this study

These have not been measured on unseen recordings.

- An ID is now matched by its digits when they were read in full, whichever letters were misread. Every other cell of the row has to agree and only one ID may fit.
- The warning about a sort that could not be seen now names the columns that were already in order. It is repeated each time the rule runs on a new file.
- The review now warns when the title of a new column was read differently between frames. This happened in 2 of the 232 saved recordings with a new column, including case 029.
- An extra filter button that belongs to no column is ignored. A long worksheet can also be read when its title row was unreadable at first, or when the filter button was read as part of a new title. Read again, four recordings of the third and fourth studies that were declined now give the right table.
- When a filter hid only rows that were never on screen, the rule is still declined, and the page asks for a recording that scrolls to them. This applies to 3 saved recordings.

### Conduct of the study

The limits of the first study apply here too. All 154 recordings were captured in one session. One read needed a second start. Each reader was graded once, and these recordings are now development data. [Download the per-case results](unseen-results-4.csv)

## What changed

Excel selection borders sometimes looked like trailing digits. The revised reader rereads affected crops at higher resolution and checks uncertain text against other cells in the same row. It also handles filter icons next to calculated headings. A workflow must still match corroborated final frames before it can run.

The four remaining cases required confirmation. Three involved sorting after deduplication and one involved filtering a calculated column. Several rules produced identical rows. The planned rule appeared among the choices in all four cases.

## Scope

The inputs were fictional, fully visible tables with 7–13 data rows at 95–130% zoom. Tasks included filters, sorting, duplicate removal, filling blanks, calculations, lookups and combinations. Two interrupted captures were discarded and recorded again before scoring. No manual corrections or retries were allowed during scoring. The runs used different levels of concurrency, so their timings are not directly comparable.

These examples do not measure independent human usage, arbitrary workbooks, hidden operations, PivotTables or VBA. See the [human recording protocol](https://github.com/AnoopIbrampur/unsheet-demo/blob/main/REAL_RECORDINGS.md) for the separate study.

[Download the per-case comparison](recording-results.csv)
