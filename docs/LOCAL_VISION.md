# Local recording review

On macOS with Xcode Command Line Tools, choose **Try Excel formulas → Read frames locally**. The [Excel clip](media/excel-recording.mp4) uses real window captures with synthetic orders. Check Total, Net, Large and Margin, then confirm that sorting by Total descending is intended. The dialog shows a selection and cannot prove the user applied it. The opening overview has no action. Select **Review suggested workflow → Run workflow** and compare against the [reference](../examples/expected_outputs/excel.csv).

For your own video, add one source spreadsheet and upload a browser-decodable recording. Keep the cell address, formula bar, column letters and headers visible. Under **Focus on part of the recording**, choose a screen area or rescan a time interval. Earlier readings provide the column order, and readings outside the interval are preserved. Rebuild any manual edits before rescanning.

Apple Vision uses up to 192 thumbnail probes and 24 selected JPEGs per scan. The sampler checks small areas around the formula bar for subtle changes. Wide frames with no recognized text get another pass over the top half. The local server compiles the bundled Swift helper on first use in each process. Qwen via local Ollama uses up to 48 probes and eight frames. Neither path makes an OpenAI request or sends spreadsheet rows to a model separately. Any data visible in a frame is part of the image.

On the development Mac, first-time setup and analysis took about 31 seconds. Warm Chrome scans of the 11.5-second Excel clip took 1.6–2.2 seconds including sampling. Five proposed steps produced matching results after a partial rescan. A second widescreen formula and filter test retained all three expected orders. These timings exclude execution. A two-minute synthetic sampling test captured all 24 five-second formula changes in 6.5 seconds before OCR. These are controlled examples.

Run the following with Chrome and the browser test dependencies installed on a supported Mac. The last command also requires FFmpeg.

```sh
node tests/browser/smoke.cjs --excel
node tests/browser/smoke.cjs --wide
FFMPEG=ffmpeg node tests/browser/sampling.cjs
```

Ollama transcribes visible action captions and active controls. Recognized filter, sort, and deduplication controls can supply fields such as column, comparison and direction. Explicit captions can describe other supported operations. Unsheet checks proposals against the source headers and transformation registry, and shows readings that are unclear or conflict. Review the evidence and draft before running it. A proposal and a successful run have separate statuses, and an expected-output file can independently verify the result.

Small or short-lived changes can fall between probes, especially in long recordings. Resampling, zooming in before capture, and leaving a settings dialog visible can help. OCR may misread screen text or miss controls. A change in displayed table rows alone does not establish a business rule. The local path currently uses one source spreadsheet and reads image evidence only. Audio and written instructions are outside this path.

## Verification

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

**Rebuild suggestion** reparses those texts locally without another model call. Select **Review suggested workflow** to copy the new suggestion into the editor. An existing editor draft is separate until this action. The parser resolves cell letters against the current column order and treats row 1 as the header. Check for hidden or shifted columns, incomplete steps and a missing fill-down action. A formula becomes a rule for every row. Relative references must share one data row. Structured references such as `[@Units]*[@[Unit Price]]` also work. Supported formulas include percentages, same-row SUM and AVERAGE ranges, and simple IF comparisons. Fixed rows, cross-sheet references and unsupported functions require manual review.

The browser evaluation creates an original four-dialog clip in memory, reads it through the production sampler and model, checks the operation order and compares every output cell. Run from the checkout with Chrome and the browser test dependencies available.

```sh
node tests/browser/formulas.cjs
npm test --prefix tests/browser -- --formula
npm test --prefix tests/browser -- --corrections
```

On the development Mac, 2B recovered the filter on retry, calculated Total, grouped by Region and sorted by sum_Total. West 40 and North 30 matched the independent reference. One duplicate filter frame was still flagged as incomplete. 9B transcribed the four actions on the same synthetic scenario. The correction test simulates a bad model reading and uses the real rebuild endpoint. These examples do not measure accuracy on arbitrary recordings.
