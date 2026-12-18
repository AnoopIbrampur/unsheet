# Local recording review

Open a new workflow, choose **Try a local video example**, then select **Read frames locally**. For your own recording, add the source spreadsheet and upload a browser-decodable video. The local option checks for the installed Ollama Qwen3.5 2B vision model on loopback. Start Ollama before opening the workflow.

Unsheet probes up to 48 small images within the selected clip. It groups nearby images with similar pixels, then selects up to eight representative timestamps. When visual changes exceed the frame budget, Unsheet keeps the first and last segments and prioritizes the largest, longer-lived changes between them. The browser decodes the video and the local model receives only the selected JPEGs. This path makes no OpenAI request and does not pass the spreadsheet rows or source file to Ollama.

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
