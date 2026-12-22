# Local recording review

## Review a likely misread column

A misspelled field selector can trigger a suggestion when exactly one input column is one character away, including a transposition. Unsheet tests the candidate by rebuilding the steps on the current tables. A conflicting reference suppresses the suggestion. **Apply and rebuild** accepts the visible change. This rule leaves formulas, values, code and output names alone.

## Remember a correction

1. Open **Correct frame readings**, edit a transcription and choose **Rebuild suggestion**. Check the operations and compare against an independent reference.
2. Expand **Remember these corrections** to inspect the changes. Choose **Save corrections on this browser** only if the text is appropriate to keep. A failed reference check or an incomplete scan prevents saving.
3. On a later scan, the same frame text, input roles, primary input and ordered column names and types can trigger a saved suggestion. Preview the difference and choose **Apply and rebuild** if it still applies. Each reuse needs confirmation.
4. **Clear saved corrections** removes the browser's saved pairs. They persist across reloads and video deletion. Up to 50 pairs are kept for this browser profile and origin. The model weights are unchanged.

See the [recording benchmark](../benchmarks/README.md) for measured results and limitations.

## Recover a scrolling macro

Choose **[New workflow](http://127.0.0.1:8765/app#new) → Try a scrolling macro → Read frames locally**. The [simulated editor](media/stock-recording.mp4) shows an inventory procedure across three overlapping views. Apple Vision reads the code on the Mac. Unsheet translates supported statements into ordinary workflow steps without running VBA.

1. Compare the combined procedure with each image using **Correct frame readings → View this part of the macro**. Check the row numbers, arithmetic signs, filter operator and column positions.
2. Review the calculation of Shortage as Target minus OnHand for all six [inventory rows](../examples/datasets/stock.csv). Keep positive shortages. The [expected output](../examples/expected_outputs/stock.csv) contains A, D and F with shortages of 7, 2 and 3.
3. Choose **Review suggested workflow → Run workflow**. Confirm the results before reusing the rule on another file.

### What the reader can recover

- Keep the editor title visible. Scroll forward between adjacent views no more than ten seconds apart. Leave at least two distinct matching lines visible, including one assignment or comparison containing an equals sign. The overlap must be unique. The combined procedure must include Sub and End Sub and fit within 3,000 characters. Original readings remain editable.
- When a full Apple Vision scan leaves adjacent fragments unresolved, the browser may sample up to three intermediate positions within the 24-frame budget. It keeps the original readings. If gaps remain, pause at an intermediate position and choose **Read current frame**.
- A cropped formula needs the same address and expression in a complete neighboring view. A missing filter title needs the same complete settings on both sides. Supporting frames must be within six seconds. Conflicting readings still need review.
- A supported For loop uses a declared Long counter from row 2 through the final row and a matching Next counter. It can append one arithmetic result per row or use a numeric If/Else comparison with two literal outputs to the same new column. A declared last-row variable can use Cells(Rows.Count, "A").End(xlUp).Row or a numeric column index. Check that the final source row has a populated anchor. Headers can use Cells or Range. Dynamic fills such as `Range("D2:D" & lastRow).Formula` require a recognized bound.
- Fixed bounds must match the sample. Reusing the workflow applies the rule to all input rows. Check numeric types and blank cells. Nested loops, cross-row updates, early exits, arbitrary calls, and unobserved code are unsupported. OCR can still miss an entire line or misread a valid operator.

## Check a threshold workflow

Choose **Try pricing tiers → Read frames locally**. The [recording](media/tiers-recording.mp4) starts with an Excel formula bar captured from a synthetic workbook. The editor and pivot screens are simulated. Apple Vision reads the frames locally. The [invoices](../examples/datasets/tiers.csv) and [thresholds](../examples/datasets/thresholds.csv) are the inputs.

1. Check that the approximate VLOOKUP chooses the largest minimum at or below Spend. A value of 99 is Low, 100 is Mid and 250 is High. For a first-frame lookup with an appended column, the reader can cross-check two or more legible text labels against the lookup table when row numbers and leading IDs agree. Conflicts require review. A result label never selects the formula.
2. Check the visible procedure adds Adjusted as Spend multiplied by two and keeps Open invoices. The recorded fill must span the input rows. On rerun the rule applies to every new row.
3. Verify the monthly shares of each band against the [reference](../examples/expected_outputs/tiers.csv). January contributes 198 of the Low total of 264. The two other bands split evenly. Review intermediate steps too, since doubling every amount leaves the shares unchanged.

### Supported extensions

- Numeric thresholds support VLOOKUP with TRUE, 1 or omitted mode and INDEX/MATCH with 1 or omitted mode in ascending order. MATCH with -1 expects descending order and takes the next larger threshold. Legacy approximate lookups use the last duplicate. XLOOKUP accepts -1 for next smaller and 1 for next larger, with optional reverse search. Check blanks, text keys and sorting before reuse.
- Show Values As supports shares of row, column or grand total, running totals, percentage running totals, differences and percentage differences from the previous item. Use a single measure and a column field. Ordered calculations require a visible base field and complete cells in first-seen order. Running totals require Sum or Count. Percentages are fractions. Zero denominators leave blanks with a warning. An adjacent Value Field Settings dialog must match the measure.
- A complete visible Sub can use local range aliases, one level of With, line continuations and appended A1 or R1C1 formula columns, including a seed with FillDown. Unsupported statements, nested loops, calls and partial ranges block translation. A visible procedure does not prove it ran. Check for missed lines and verify each proposed action.

## Try a lookup, recorded macro and pivot

In [New workflow](http://127.0.0.1:8765/app#new), choose **Try lookup and pivot → Read frames locally**. The [15-second simulated clip](media/advanced-recording.mp4) shows an XLOOKUP, a short procedure in the VBA editor and a PivotTable pane changing over three frames. Apple Vision reads the images locally. The expected spreadsheet is only used after the proposed steps have been evaluated.

1. Compare [orders](../examples/datasets/advanced.csv) with the [Rates input](../examples/datasets/territories.csv). Each SKU should return one region.
2. Check that the two translated actions remove the repeated order 702 and exclude the closed order 704. Confirm this is what the author intended. Showing code does not establish that it ran.
3. Confirm one pivot groups the five remaining records by region and quarter. The [reference](../examples/expected_outputs/advanced.csv) should show East with 160 and 55, and West with 90 and 85.
4. Choose **Review suggested workflow → Run workflow**. The exported Python script uses the same registered operations. Use Python for lookups because the SQL exporter does not implement them.

### Using your own inputs

Choose the main worksheet first. For a second sheet from that workbook, use **Add a lookup worksheet**. For separate files use **Add input** and give the role the name in the formula, such as `Rates` or `Price_List` for a sheet named Price List. Select **Main input** when more than one source is attached. After adding a missing sheet or correcting a misread field, choose **Correct frame readings → Rebuild suggestion**. Rebuilding checks the pivot against the updated columns without another model call.

- **Lookups** support exact XLOOKUP, VLOOKUP with FALSE or 0, and INDEX with MATCH using 0. Examples include `=IFNA(VLOOKUP(B2,Rates!$A$2:$C$50,3,FALSE),0)` and `=XLOOKUP(1,(Fees!A:A=A2)*(Fees!B:B=B2),Fees!C:C)`. Two to six paired equality conditions can share a row and lookup range. Literal fallbacks cover missing keys. Duplicate keys use the first match unless reverse XLOOKUP requests the last. Check the warning before rerunning on another file.
- **PivotTables** need visible field assignments and an explicit aggregation. The reader combines adjacent setup frames when the later layout preserves prior fields. A pivot supports one column dimension and one measure, or multiple measures without a column dimension. It produces a flat table in first-seen order. Report filters need separate review.
- **Macros** require the complete procedure across one or more overlapping views with the Visual Basic editor title. The reader accepts a restricted subset of full-table RemoveDuplicates, AutoFilter and Sort statements on an A1 region. Only proposed spreadsheet transformations can run. Unsupported statements, partial procedures or a Run Macro dialog require review. Check corrections to quotation marks. Never enable macros for Unsheet.
- **Limits** include 500 characters per field, with up to 3,000 for Macro controls and 500 per VBA line and 256 characters per formula. Capture headers and the cell address. Keep rows contiguous and use fixed ranges or structured references. Filtered rows, case-sensitive comparisons and ranges that move with each row may differ from Excel. XLSM is read as saved worksheet data. Embedded projects are never executed.

## Check a multi-step workflow

In a [new workflow](http://127.0.0.1:8765/app#new) on macOS with Xcode Command Line Tools, choose **Try multi-step Excel → Read frames locally**. This [14.7-second clip](media/complex-recording.mp4) combines Excel window captures using synthetic data and a simulated two-level sort dialog. It shows a calculation, a filter, an overview with no action, a repeated calculation, three more formulas and a sort. Review the observations and check the [expected output](../examples/expected_outputs/complex.csv).

- Total should appear once. The filter keeps three Open orders. Net, Large and Margin use the surviving rows.
- Region is the primary sort key. Within each region, Total goes from largest to smallest. The engine sorts on Total first, then uses a stable sort on Region to preserve that order within ties.
- The overview stays flagged. A match on the example confirms the result on these orders only. Verify that the operations apply to the entire worksheet before reuse.

The reader checks each accepted action on the current table in memory. If you upload an expected file, the local review compares the draft with that file using the selected row order, keys and tolerance. Editing readings or comparison options clears the result. Select **Rebuild suggestion** to check again. The comparison does not save a run or supply hints to the vision model. A disagreement can indicate a skipped operation, a misread value or an incorrect reference.

If two formulas disagree on the same output or two different filters appear on the same column, the reader asks for a correction. Pause at the flagged times and skip obsolete readings before rebuilding. Check any missing rows, zero divisors or blank cells. Short or unrecognized actions can still be absent from a draft.

## Capture and rescan

On macOS with Xcode Command Line Tools, choose **Try Excel formulas → Read frames locally**. The [Excel clip](media/excel-recording.mp4) uses real window captures with synthetic orders. Check Total, Net, Large and Margin, then confirm that sorting by Total descending is intended. The dialog shows a selection and cannot prove the user applied it. The opening overview has no action. Select **Review suggested workflow → Run workflow** and compare against the [reference](../examples/expected_outputs/excel.csv).

For your own video, add a main spreadsheet and any lookup inputs and upload a browser-decodable recording. Keep the cell address, formula bar, column letters and headers visible. Under **Focus on part of the recording**, choose a screen area or rescan a time interval. Earlier readings provide the column order, and readings outside the interval are preserved. Rebuild any manual edits before rescanning.

Apple Vision uses up to 192 thumbnail probes and 24 selected JPEGs per scan. The sampler checks small areas around the formula bar and right-hand field pane for subtle changes. Wide frames with no recognized text get another pass over the top half. A missing dropdown title or unclear formula destination can trigger one enlarged read. The retry must agree with the earlier condition or formula. The local server compiles the bundled Swift helper on first use in each process. Qwen via local Ollama uses up to 48 probes and eight frames. Neither path makes an OpenAI request or sends spreadsheet rows to a model separately. Any data visible in a frame is part of the image.

On the development Mac, first-time setup and analysis took about 31 seconds. Warm Chrome scans of the 11.5-second Excel clip took 1.6–2.2 seconds including sampling. Five proposed steps produced matching results after a partial rescan. A second widescreen formula and filter test retained all three expected orders. These timings exclude execution. A two-minute synthetic sampling test captured all 24 five-second formula changes in 6.5 seconds before OCR. These are controlled examples.

Run the following with Chrome and the browser test dependencies installed on a supported Mac. The commands with FFMPEG also require FFmpeg. The original multi-step example and both re-encodes produced the seven expected steps and matched the reference in Chrome on the development Mac. These variants test compression and resolution on the same content.

```sh
node tests/browser/smoke.cjs --advanced
node tests/browser/smoke.cjs --advanced --workbook
node tests/browser/smoke.cjs --freight
node tests/browser/smoke.cjs --complex
FFMPEG=ffmpeg node tests/browser/smoke.cjs --complex --compressed
FFMPEG=ffmpeg node tests/browser/smoke.cjs --complex --reduced
node tests/browser/smoke.cjs --excel
node tests/browser/smoke.cjs --wide
FFMPEG=ffmpeg node tests/browser/sampling.cjs
```

Ollama transcribes visible action captions and active controls. Recognized filter, sort, and deduplication controls can supply fields such as column, comparison and direction. Explicit captions can describe other supported operations. Unsheet checks proposals against the source headers and transformation registry, and shows readings that are unclear or conflict. Review the evidence and draft before running it. A proposal and a successful run have separate statuses, and an expected-output file can independently verify the result.

Small or short-lived changes can fall between probes, especially in long recordings. Resampling, zooming in before capture, and leaving a settings dialog visible can help. OCR may misread screen text or miss controls. A change in displayed table rows alone does not establish a business rule. Local recognition uses image evidence and the selected inputs. Audio and written instructions are outside this path.

## Verification

The advanced fixture is generated by `tests/browser/advanced-fixture.cjs` from synthetic data using Chrome and FFmpeg. The workbook check intentionally binds the second worksheet under a different name, corrects the recorded formula and verifies the rebuilt result. The separate simulated freight clip uses a two-field rate lookup, ROUND, a numeric macro filter and a labeled pivot. Its reference contains 64 for Ground and 84 for Rush. These clips exercise parser and OCR behavior under controlled conditions. They do not establish an accuracy rate for unfamiliar user recordings.

- With the bundled nine-second synthetic sales MP4, real Chrome and the installed Qwen model proposed three ordered operations. The browser smoke ran the draft and verified its output against the included expected CSV.
- A separate synthetic 5.2-second MP4 showed an accounts sheet, a filter dialog with `Column: Status`, `Operator: equals`, and `Value: Open`, and a sort dialog with `Column: Revenue` and `Order: Descending`. The sampler retained three frames at roughly 0.87, 2.25, and 3.98 seconds. The model read both dialogs, proposed filter and sort, and left the introductory heading unmatched. Execution kept the two open rows and ordered revenue as 20, then 10. This clip was regenerated in a scratch workspace for the check.
- Unit tests exercise conflicting captions and controls, sparse or malformed evidence, invalid timestamps and frame encodings, and intervals of identical visible evidence.

From the repository root with the browser test dependencies installed and Ollama running:

```sh
python3 -m unittest discover -s tests -p 'test_local_vision.py' -v
node tests/browser/smoke.cjs --vision
```

## Review a formula and correct a missed action

Choose **Try a formula recording** under **Describe the workflow** in a new local workspace. Unsheet loads a [short clip](media/formula-recording.mp4), [four source orders](../examples/datasets/formula.csv) and a [reference](../examples/expected_outputs/formula.csv). The expected actions keep Open orders, multiply Units by Price, sum Total by Region and sort descending. Watch for an incomplete reading before accepting the draft.

The model selector also offers installed local Qwen 3.5 2B and 9B vision models. For Qwen, try 2B first. A full Qwen scan retries an empty dialog once. **Stop after frame** keeps completed readings. **Read current frame** samples the paused video and inserts the new evidence in time order, replacing a reading within 0.05 seconds. A full scan replaces the previous readings. Keep up to 32 readings by skipping irrelevant frames and rebuilding.

Under **Correct frame readings**, fix any misread labels, values or formulas. For example, use the heading `Calculated column` with these controls on separate lines.

```text
New column: Total
Formula: =B2*C2
```

**Rebuild suggestion** reparses those texts locally without another model call. Select **Review suggested workflow** to copy the new suggestion into the editor. An existing editor draft is separate until this action. The parser resolves cell letters against the current column order and treats row 1 as the header. Check for hidden or shifted columns, incomplete steps and a missing fill-down action. A formula becomes a rule for every row. Relative references must share one data row. Structured references such as `[@Units]*[@[Unit Price]]` also work. Supported formulas include percentages, same-row SUM, AVERAGE, MIN and MAX ranges, ABS, ROUND with -12 to 12 decimal places and simple IF comparisons. Use Python export for MIN, MAX, ABS and ROUND. SQL export declines these expressions to avoid differences in rounding or blank handling. Fixed rows, cross-sheet references and unsupported functions require manual review.

The browser evaluation creates an original four-dialog clip in memory, reads it through the production sampler and model, checks the operation order and compares every output cell. Run from the checkout with Chrome and the browser test dependencies available.

```sh
node tests/browser/formulas.cjs
npm test --prefix tests/browser -- --formula
npm test --prefix tests/browser -- --corrections
```

On the development Mac, 2B recovered the filter on retry, calculated Total, grouped by Region and sorted by sum_Total. West 40 and North 30 matched the independent reference. One duplicate filter frame was still flagged as incomplete. 9B transcribed the four actions on the same synthetic scenario. The correction test simulates a bad model reading and uses the real rebuild endpoint. These examples do not measure accuracy on arbitrary recordings.
