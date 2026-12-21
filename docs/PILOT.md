# Unsheet pilot guide

**Decision to test** — Can an analyst take a recurring sales export, verify one report independently and reuse the same workflow on a second file without engineering help?

## Walkthrough

Open [the product tour](http://127.0.0.1:8765/#tour) or play [the 44-second video](media/unsheet-tour.mp4). The video uses real browser captures of the local product with synthetic sales data. Its captions explain each action. The homepage includes a text walkthrough.

In a fresh workspace choose **Start walkthrough**. Returning users can open [Weekly sales reporting](http://127.0.0.1:8765/app?demo=sales). Inspect both files, read the supplied instructions, generate the draft and review the filter and revenue calculation. Run the eight steps. Look for 5,800 unique transactions after deduplication and five regional totals after grouping. Compare them under **Validation**. Check the unused-column warning and decide whether those columns belong in this report.

The tour demonstrates the supplied text workflow. For a separate local video exercise use [recording review](LOCAL_VISION.md) and score the draft independently before editing.

## First interviews

Recruit three people who currently own a weekly sales report or reconciliation. Prefer an analyst who produces it, a reviewer who verifies it and another analyst with a different source format. Ask each producer to bring two consecutive exports with independently prepared results. Start with synthetic files. Accept only approved, redacted examples. Agree on a deletion date, identify who controls the workspace and check the retention settings before any upload. Never request credentials or an entire desktop recording.

1. Have the participant demonstrate last week's task. Record time spent preparing the report, checking it and correcting errors. Ask what happens when a column changes.
2. Have them use Unsheet unassisted. Ask them to explain each suggested rule, fix mistakes, compare the first output and save the workflow. Log where assistance was needed.
3. Reopen the saved workflow and select the second export. Compare against the **second** reference. Have the reviewer inspect the actual mismatches and any warnings. Reject silent differences.
4. Remove a required column from a synthetic copy. Observe whether the participant recognizes and corrects the issue without losing the workflow.
5. Follow up after one reporting cycle. Ask whether they independently repeated the task, what they still checked manually and which consequence of an error worries them most.

Collect only measurements, issue categories and consented notes. Keep filenames, cell values, screen contents and names out of the shared scorecard.

| Participant code | Manual minutes | First run minutes | Repeat minutes | Draft edits | Help needed | Reference differences | Reused next cycle |
|---|---:|---:|---:|---:|---|---|---|
| | | | | | | | |

**Suggested pilot gates** — Every accepted output matches its independently prepared reference, all missing required fields are caught, and at least two participants can repeat the task unaided. Compare repeat time with the manual baseline including verification. Investigate any discrepancy before expanding access. These are proposed criteria, with no customer results yet.

## Pricing research

No subscription offer or price is implied. Ask about the last comparable tool the team bought, who owned the budget, what internal review was required and what existing expense the tool replaced. Ask which unit they budget for, such as a team, a workflow or usage. Record willingness to commit to another supervised trial separately from hypothetical purchase intent.

Estimate monthly labor value using the buyer's own numbers. Multiply verified minutes saved per run by runs per month and fully loaded hourly cost, then divide by 60. Deduct any extra review, setup and support time. Compare that estimate with the buyer's current spend and procurement threshold. Avoid promising the same savings for other reports. Before any paid launch, confirm a real buyer, pricing unit, cancellation and refund policies, retention commitments and support ownership.

## Rebuild the walkthrough

Use an isolated local instance with the browser test dependencies installed. Run `node tests/browser/tour.cjs` from the repository root to exercise and capture the tour in temporary storage. Add `--encode` to replace the MP4. Encoding needs an FFmpeg binary with libx264 on PATH or supplied through `FFMPEG`. Set `UNSHEET_CHROME_PATH` to an installed Chrome executable if Playwright Chromium is unavailable. No live AI provider, payment service or customer data is required.

## Optional subscription rehearsal

An operator can exercise monthly pricing and subscription checks in a Stripe sandbox. This is independent of workspace access. It never grants access or accepts live keys. The local tests use synthetic responses. No Stripe account is required for the product tour.

Use a separately configured sandbox with a fixed monthly recurring price. Provide its test secret using a process-scoped secret manager as `UNSHEET_STRIPE_TEST_KEY`. Keep the returned temporary checkout URL private. Supply a fresh random hex ID per attempt and reuse it on retry. Use only fictitious identities and Stripe test payment data.

```sh
python3 -m unsheet.billing_demo --price price_EXAMPLE --attempt 0123456789abcdef0123456789abcdef
python3 -m unsheet.billing_demo --price price_EXAMPLE --session cs_test_EXAMPLE
```

The first command looks up the configured monthly amount and creates a [sandbox checkout](https://docs.stripe.com/api/checkout/sessions/create). The second looks up the completed session and [subscription](https://docs.stripe.com/api/subscriptions/retrieve), checking the payment, price, quantity and current state. A redirect to Settings does not activate a plan. A production release still needs account binding, verified lifecycle events, a customer portal, approved pricing, tax and refund handling. No test subscription is required to participate in the unpaid pilot.
