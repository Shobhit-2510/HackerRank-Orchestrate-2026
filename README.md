# HackerRank Orchestrate · December 2026

## Creative Elements Lab

Build a system that decides how to spend the remaining budget for an ad campaign. The **agent** looks up the campaign, its ads and their results, then decides what to fund, test or hold. The **simulator** applies the budget and timing rules and returns the supplied test observations. The **evaluator** checks whether the recommendation follows from the evidence.

Read the [problem statement](problem_statement.md) for the challenge rules and submission format.

## Quick Start

Clone the repository and open it at the root.

```bash
git clone https://github.com/interviewstreet/hackerrank-orchestrate-december26.git
cd hackerrank-orchestrate-december26
```

1. Read the campaign requests and the campaign briefs.
2. Build your agent, simulator and evaluator. You can put your implementation in `code/` and use any language you can document and reproduce.
3. Run the campaign cases and the standalone simulator and evaluator exercises supplied in the release pack.
4. Write `output.csv` at the repository root using the [provided header](dataset/output.csv).

## Dataset

All inputs required for the scored run are supplied at kickoff. Campaign briefs and media describe the ads and goals. Performance and test results are synthetic.

| File or folder | What it contains |
| --- | --- |
| [`dataset/marketing_request.csv`](dataset/marketing_request.csv) | The decision to make for each campaign case |
| [Campaign briefs](dataset/archive/campaign_briefs/) | Campaign goals, audiences, success criteria and budgets |
| [SQLite archive](dataset/archive/) | Case controls, creative variants, booking revisions, delivery records, outcome reports and media mappings |
| [Media](dataset/media/) | Local creative files linked from the media mapping |
| [Simulator](dataset/simulator/) | Test choices, observation receipts and simulator exam scripts |
| [Evaluation](dataset/evaluation/) | Labeled development examples and blind evaluator inputs |
| [`dataset/output.csv`](dataset/output.csv) | Header for the submission CSV |

## Output

Your root-level `output.csv` includes the campaign traces and the standalone simulator and evaluator results.

```text
case_id,run_id,seed,step_no,record_type,action_json,observation_json,hypothesis_json,decision_json,evidence_refs_json,eval_case_id,eval_result_json
```

Log each campaign tool call as an `AGENT_STEP`. Include at least one `EVAL_RESULT` before the campaign’s single `FINAL_DECISION`. In the simulator exam, report each scripted action, including rejected actions, as a `SIMULATOR_CHECK`. Use JSON `null` for a pending count and numeric `0` for a confirmed zero. [Required output](problem_statement.md#required-output)

## Evaluation

The organizer checks `output.csv` against the supplied evidence and a private grading key. Scoring considers whether the agent uses the right records, makes a supported decision, and responds to new observations. It also checks simulator transitions and evaluator verdicts. Code and transcript review help assess trace consistency without executing participant code.

## Chat Transcript

Use `chat_transcript.md` for a chronological record of AI-assisted development. Include speaker labels, relevant visible tool calls and corrections, and identify any omissions or redactions. If you worked without a development assistant, say so and include a representative interaction with your campaign agent.

## Packaging and Submission

| Item | Description |
| --- | --- |
| `code.zip` | Runnable agent, simulator, evaluator and tool code, plus prompts, dependencies and a solution README |
| `output.csv` | Campaign traces, simulator exam responses and evaluator results |
| `chat_transcript.md` | The development transcript |

Include one command in your solution README to reproduce the CSV. Describe how the simulator releases observations, how the evaluator reviews proposals, and any model costs or nondeterminism that affect reproducibility.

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
