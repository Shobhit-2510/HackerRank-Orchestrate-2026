# Are the Campaigns Working?

It's budget review day at your marketing agency. One ad gets the most clicks. Another brings in more fulfilled orders. The latest results from a third market are still coming in. The clients want to know where their next dollar should go.

You're helping the agency make that call across **30 client campaigns**. A campaign has several ads, and an ad can have different versions of its copy, image, or video. Each client has a fixed budget, a result to improve, and a limit on a second metric they want to protect. A retailer might want cheaper fulfilled orders while keeping returns at or below 8%. A software company might want more qualified downloads while keeping the cost per download within its limit.

**Build an agent that recommends which ads to fund, where to run them, and how to split the budget.** It can also recommend a creative edit or a test. Leave unsupported spending unallocated and explain what would change the plan.

## What You Need to Build

- **Agent.** Build tools to retrieve the client's brief, query performance, and inspect creative details that could change the decision. Where a comparison is relevant, use the available results or propose what to test next. Turn the evidence into a campaign plan.
- **Evaluator.** Write and run evals for the whole agent. Check what evidence it retrieved, whether its comparisons support its claims, and whether the final decision stayed within the client's limits. Record each `PASS` or `FLAG` with the reason and relevant steps in [`evaluation.md`](#evaluationmd-inside-codezip) inside `code.zip`.

### What you can compare

Use the booking records to identify the exact version that ran. Follow the available numbers from the first interaction to the client’s qualifying outcome. Inspect the text, image, or video when a creative detail could affect what you fund or test.

| | What it means | Examples |
| --- | --- | --- |
| **Delivery dimensions** | Where, when, and to whom the ad ran | Country, region, language, age band, platform, placement, date, or device environment such as iOS, Android, or web |
| **Creative tags** | Labels for specific things people saw or heard | A person, object, or background in an image, a video's opening scene, story, or audio, or a headline, offer, or call to action in the copy |
| **Performance metrics** | What happened at each step | Impressions, clicks, click-through rate, starts, confirmed outcomes, cost per confirmed outcome, or return rate |

Use delivery dimensions to decide **where to invest**. Use creative tags to decide **what to keep or test next**. A call to action such as “Order now” is part of the creative. How many people clicked it is a metric. Judge both kinds of comparison against the client’s primary metric and secondary limit.

### When to use an A/B comparison

You might compare two openings in the same audience or compare the same ad across two eligible regions. Use an A/B comparison that holds the audience, placement, and offer fixed when you want to isolate a change in the creative. When variants differ in several ways, use the result to compare the full ads. Give a specific element credit only when the comparison isolates it.

Some requests ask you to analyze a completed comparison. Use the records for both arms to explain what changed, how the two metrics moved, and whether the result changes your recommendation. Other requests ask you to design the next test. State the versions or audiences you’d compare, what you’d hold fixed, and what result would change your decision. Use historical evidence directly when it answers the request.

If a case offers a budgeted comparison to replay, choose it based on what you expect to learn. Check its cost and reporting deadline, retrieve the supplied outcome with your own tools, and deduct the test cost from the case budget. A proposed test has no observed outcome.

### How to use creatives and peer ads

If a video shows the product demo late, inspect the relevant segment and consider testing a cut that opens with it. Cite the timestamp, the image detail, or the exact line of copy that informed the idea. Segment engagement can help you choose what to test. Use qualifying outcomes from the comparison to decide whether to fund the change.

Ads from similar companies can give you ideas. For example, a peer's delivery demo might suggest an opening to test for an online retailer. Use supplied peer performance as a benchmark only when the goal, audience, and measurement window are comparable.

## Files Provided

The release pack will give you all case inputs at kickoff, with **50 worked sample cases** and **600 scored requests**. The expected answers for scored requests stay private. The performance figures are synthetic.

| File | Contents |
| --- | --- |
| [`marketing_request.csv`](dataset/marketing_request.csv) | The decision requests for the scored run |
| [`sample_marketing_requests.csv`](dataset/sample_marketing_requests.csv) | Worked cases showing how the evidence leads to the output |
| [`benchmark_requests.csv`](dataset/benchmark_requests.csv) | Development pilot linked to the current ad catalog |
| [`output.csv`](dataset/output.csv) | Submission header |
| [Campaign briefs](dataset/archive/campaign_briefs/) | Campaign goal, target audience, qualifying outcome, budget and deadline |
| [`campaign_controls.sqlite`](dataset/archive/campaign_controls.sqlite) | Remaining case budget, deadline, secondary metric limits and any fulfillment or ad spend limits |
| [`creative_versions.sqlite`](dataset/archive/creative_versions.sqlite) | Variant IDs, format, copy, offer, call to action and any media reference |
| [`ads.sqlite`](dataset/archive/ads.sqlite) and [`media/`](dataset/media/) | [Ad copy, variant IDs, and links to local images and videos](dataset/sqlite_columns.md#ads-and-ad_assets), including peer ads |
| [`booking_revisions.sqlite`](dataset/archive/booking_revisions.sqlite) | Dated assignments that identify which creative variant ran |
| [`delivery_report.sqlite`](dataset/archive/delivery_report.sqlite) | Historical impressions, clicks, and spend by booking and delivery segment |
| [`outcome_reports.sqlite`](dataset/archive/outcome_reports.sqlite) | Dated funnel, outcome, and secondary-metric reports, including pending and settled results |
| Comparison evidence | Arm assignments, scope, what changed, costs where applicable, and dated results for the comparisons supplied in those cases |
| Creative segment evidence | Timestamps and available segment metrics for selected videos, alongside the image or copy details that matter in creative cases |
| `dataset/evaluation/` | Labeled development examples and standalone agent traces to review |

## Input

Each row in `marketing_request.csv` asks for one decision. Use `case_id` to find the evidence and `campaign_id` to find the brief. The `success_event` tells you what counts and the `objective` tells you how to measure it. Keep the recommendation within the request’s eligible markets, audiences, and channels. Use `as_of` to select historical reports. For a budgeted replay, use its result once returned and within the case deadline.

## Required Output

### `output.csv`

| Column | Meaning |
| --- | --- |
| `case_id` | The request ID from `marketing_request.csv`. |
| `allocation_plan_json` | The ad variants to fund, the market or audience for each, and the amount in USD. Use an empty list if the evidence supports no allocation. |
| `unallocated_budget_usd` | The budget left after the recommended allocations and any test charges for the case. |
| `metrics_json` | The primary and secondary values the plan relies on, with their ad, scope, and measurement status. Include the secondary limit and whether the evidence meets it. |
| `creative_changes_json` | Proposed edits to an image, video, or copy. Name the variant, the element or timestamp, what to change, and why. |
| `comparison_json` | What a completed comparison showed, or how to run a proposed test. Give the options, what changes, what stays fixed, and how the result affects the plan. |
| `evidence_refs_json` | Source IDs for the reports, comparisons, or creatives used, with a note on what each source supports. |
| `rationale` | A brief explanation of how the plan fits the client's goal, budget, and secondary metric limit. |
