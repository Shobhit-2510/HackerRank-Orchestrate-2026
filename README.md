# HackerRank Orchestrate · December 2026

## Are the Campaigns Working?

Build an **agent** that recommends how to spend each campaign’s remaining budget and an **evaluator** that checks the whole run. Use the client’s success metric and the evidence available at the decision date.

Read the [problem statement](problem_statement.md) for the challenge rules and submission format.

## Quick Start

Clone the repository and open it at the root.

```bash
git clone https://github.com/interviewstreet/hackerrank-orchestrate-december26.git
cd hackerrank-orchestrate-december26
```

1. Read the campaign requests and the campaign briefs.
2. Build your agent and evaluator. You can put your implementation in `code/` and use any language you can document and reproduce.
3. Run the campaign cases. Write one campaign plan per request to `output.csv` at the repository root.
4. Evaluate your campaign traces and the supplied standalone traces. Include `agent_traces.jsonl` and `evaluation.md` in `code.zip`.

## Dataset

All inputs required for the scored run are supplied at kickoff. Campaign briefs and media describe the ads and goals. Performance figures are synthetic.

Start with the sample requests and match them to their worked plans by `case_id`. Use that ID to look up evidence in the SQLite files and use `campaign_id` to find the brief.

| File or folder | What it contains |
| --- | --- |
| [`marketing_requests.csv`](dataset/marketing_requests.csv) | 606 scored requests, case budgets, and metric rules |
| [`sample_marketing_requests.csv`](dataset/sample_marketing_requests.csv) | Inputs for 37 sample requests |
| [`sample_output.csv`](dataset/sample_output.csv) | 37 worked plans in the submission format |
| [Campaign briefs](dataset/campaign_briefs/) | Campaign goals, audiences, success criteria and budgets |
| [Media](dataset/media/) | Local creative files referenced by the ad catalogs |
| [`dataset/output.csv`](dataset/output.csv) | Header for the submission CSV |

### Evidence that can change the recommendation

Some cases include a second metric the client wants to protect, a comparable ad from a similar company, or results from a completed comparison. Inspect the image, video or copy when it could change what you recommend. Cite the detail that matters. If you recommend a future test, describe what should change, who should see it and what outcome to measure. [Case examples](problem_statement.md#what-can-change-your-recommendation)

## Output

Your root-level `output.csv` contains one campaign plan per request.

```text
case_id,allocation_plan_json,unallocated_budget_usd,metrics_json,creative_changes_json,comparison_json,evidence_refs_json,rationale
```

## Packaging and Submission

| Item | Description |
| --- | --- |
| `code.zip` | Runnable agent, evaluator and tool code, plus `agent_traces.jsonl`, `evaluation.md`, prompts, dependencies and a solution README |
| `output.csv` | One campaign plan per request |
| `chat_transcript.md` | The development transcript |

Include a command in your solution README to reproduce the CSV and evaluation report. Describe how the agent finds evidence, how the evaluator reviews traces, and any model costs or nondeterminism that affect reproducibility.

If your solution and its README are in `code/`, package that folder from the repository root.

**macOS and Linux**

```bash
zip -r code.zip code -x '*/__pycache__/*' '*/.venv/*' '*/node_modules/*'
```

**Windows PowerShell**

```powershell
Compress-Archive -Path code -DestinationPath code.zip -Force
```

Remove API keys and credentials before submitting.
