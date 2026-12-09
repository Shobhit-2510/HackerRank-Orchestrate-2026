# Creative Elements Lab

A campaign has money left to spend. One ad gets more clicks. Another brings in more confirmed orders. Results from the latest ads are still coming in. **What should the team fund next?**

You have the campaign brief, the ads that ran, and their performance records. Use that evidence to recommend where to spend, decide whether a test is worth part of the budget, or hold the budget until you have enough information. If you run a test, use the simulator’s results to decide what to do next.

You’ll make decisions like this across **30 campaigns**. Each campaign can contain several ads. Each ad can have different versions, called **creative variants**, such as text, image, video or audio. The booking records tell you which version ran. The brief tells you what counts as success for that client, such as a fulfilled order, a confirmed download or an eligible activation.

## What You Need to Build

- **Agent.** Look up the brief, the versions of the ads that ran, and their results. Use the copy or media to see what changed between versions. Decide whether to allocate budget, run a test, or hold. 
- **Simulator.** Start from the case’s budget and clock. Accept eligible tests, reserve their cost and release the supplied observations as time advances. Return the state and any error after each action.
- **Evaluator.** Review the agent’s proposed allocation or hold against the evidence available at that step. Check the arithmetic, budget, deadline, capacity and scope. Return `PASS` or `FLAG` with a reason and an evidence citation. The agent addresses material flags before it finalizes.

## Files Provided

The kickoff pack contains the requests and all the files needed to run them. The briefs and media give campaign context. Delivery, outcomes and test results are synthetic.

| File | Contents |
| --- | --- |
| [`marketing_request.csv`](dataset/marketing_request.csv) | One decision request per campaign case |
| [`output.csv`](dataset/output.csv) | Submission header |
| [Campaign briefs](dataset/archive/campaign_briefs/) | The goal, audience, success criteria and budget for each campaign |
| [`campaign_controls.sqlite`](dataset/archive/campaign_controls.sqlite) | Case-specific limits such as the cutoff, deadline, test allowance and fulfillment capacity |
| [`creative_versions.sqlite`](dataset/archive/creative_versions.sqlite) | Variant IDs, format, copy, offer, call to action and any media reference |
| [`media_mapping.sqlite`](dataset/archive/media_mapping.sqlite) | Local file paths for images and videos in the [media folder](dataset/media/) |
| [`booking_revisions.sqlite`](dataset/archive/booking_revisions.sqlite) | Dated assignments that identify which creative variant ran |
| [`delivery_report.sqlite`](dataset/archive/delivery_report.sqlite) | Historical impressions, clicks and spend by booking and delivery slice, with [segment metrics](dataset/sqlite_columns.md#video-segment-metrics) planned for selected video cases |
| [`outcome_reports.sqlite`](dataset/archive/outcome_reports.sqlite) | Dated funnel and outcome reports, including pending and settled results |
| [`simulator/`](dataset/simulator/) | Test choices, receipt schedules and scripts for checking simulator behavior |
| [`evaluation/`](dataset/evaluation/) | Labeled development examples and blind evaluator inputs |

## Input

Each row in `marketing_request.csv` describes one decision.

```text
case_id,run_id,seed,campaign_id,campaign,theme,question,success_event,objective,audience,channel,cohort,as_of,days_left,budget_usd,test_allowance_usd,paired_group,campaign_label,shipping_cutoff
```

Use `case_id` to find the case records and `campaign_id` to find the brief. Use `as_of` as the cutoff for historical evidence. The `success_event` defines the qualifying outcome and `objective` defines how to measure it. Use `seed` inside the simulator to select the receipt for the chosen experiment.

## Required Output

Write one `output.csv` covering every scored marketing request, simulator script and evaluator input in the release pack.

```text
case_id,run_id,seed,step_no,record_type,action_json,observation_json,hypothesis_json,decision_json,evidence_refs_json,eval_case_id,eval_result_json
```

| Column | Meaning |
| --- | --- |
| `case_id`, `run_id`, `seed` | Identifiers for the campaign run |
| `step_no` | Consecutive step number, starting at 1 for each run or simulator script |
| `record_type` | `AGENT_STEP`, `EVAL_RESULT`, `FINAL_DECISION` or `SIMULATOR_CHECK` |
| `action_json`, `observation_json` | The action or tool call and the observation or error it returned |
| `hypothesis_json` | The hypothesis, arms, audience, metric, spend and decision rule recorded before a test |
| `decision_json` | The recommendation being evaluated or the final recommendation |
| `evidence_refs_json` | Citations with `source_id` and `detail` |
| `eval_case_id`, `eval_result_json` | The evaluation identifier and verdict, rationale and evidence reference |

| Record type | When to write it |
| --- | --- |
| `AGENT_STEP` | Once per campaign tool action, in order. Include the hypothesis when you launch a test. |
| `EVAL_RESULT` | At least once before each final recommendation. Include the proposed decision and the review outcome. For standalone evaluator inputs, use the supplied `eval_case_id`, leave the campaign-run fields blank, and set scope to `dev_tune`, `dev_eval` or `blind`. Include the development summary and single-fact counterexample. |
| `FINAL_DECISION` | Exactly once per campaign run after the review. |
| `SIMULATOR_CHECK` | Once per scripted exam action, including rejections. Use `case_id=EXAM`, use the script’s `check_id` for both `run_id` and `eval_case_id`, and leave `seed` blank. Report `state`, `error` and `observations`. State includes `day`, `campaign_usd`, `available_usd` and `tests`. |

Use `scale` for an allocation and set `asset_id` to the selected creative ID when applicable. Use `hold` with a null asset ID and zero allocation. Include the audience, channel, tested scope, uncertainty, rationale and the step that most influenced the decision.

An illustrative `decision_json` for an allocation

```json
{
  "action": "scale",
  "asset_id": "AD-02-V1",
  "allocation_usd": 100,
  "region": "Region A",
  "audience": "returning shoppers",
  "channel": "simulated_feed",
  "uncertainty": "medium",
  "influential_step_no": 5,
  "rationale": "This variant had the lowest cost per confirmed order in the tested audience. The allocation fits the remaining budget and available stock."
}
```

Write UTF-8 CSV with LF line endings and compact, single-line JSON in populated JSON fields. Leave unused cells blank. Use JSON `null` for pending counts and numeric `0` for a confirmed zero.

## Allowed Operations

| Tool | Operation |
| --- | --- |
| `RETRIEVE_EVIDENCE` | Return the relevant brief, creative or rules with source IDs. |
| `QUERY_PERFORMANCE` | Return the requested historical slice with metrics and source IDs. |
| `LAUNCH_TEST` | Check the experiment, both budgets and the deadline. Reserve its full cost and start a pending test when eligible. |
| `ADVANCE_TIME` | Move the clock by whole days and return newly available observations. |
| `STOP_TEST` | Stop an active test and refund its cost to both balances if delivery has yet to begin. Spend after delivery stays charged. |

Expose these as callable tools through local functions.
