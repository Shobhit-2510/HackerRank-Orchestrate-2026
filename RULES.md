# December 2026 Orchestrate rules

These rules apply to the December 2026 HackerRank Orchestrate challenge. Use the [problem statement](problem_statement.md) for what the solution must do and [SUBMISSION.md](SUBMISSION.md) for how to package and upload it.

## Fair play

- Use the participant-facing kickoff inputs under `dataset/` for scored runs. Keep those files intact. Use the published examples to understand the format. Keep private grading data and hardcoded case answers out of the solution.
- Use the evidence available at each step. Apply the historical cutoff. Use supplied comparison results only when available, and describe proposed tests as proposals. Report the evidence and evaluator reviews from the actual run.
- Submit the `output.csv` produced by the solution's API run. If a check fails, correct the solution or CSV writer and rerun it. Follow the [output checks](SUBMISSION.md#output-csv) for the expected record count and format.

## AI assistance

If you use a coding assistant, append your actual development turns to `log.txt`, including the tool and model when available. Use the [transcript format](AGENTS.md#development-transcript) and [trace export guide](agent_trace_instructions.md) to record and package the work. Disclose redactions, omissions, and unavailable exports. Keep credentials and private data out of the submission.

If you work without a coding assistant, say so in `log.txt` and include a representative interaction with your campaign agent.

## Judging

The organizer checks the generated CSV against the supplied evidence and a private grading key. Scoring considers:

- Whether the campaign agent uses the relevant evidence, responds to new observations, and reaches a supported final decision.
- Whether the allocation and comparison reflect the client's budget, scope, and secondary metric limit.
- Whether the evaluator gives the appropriate verdict and cites the evidence behind it.
- Whether the submitted code and transcript are consistent with the trace. This review can be done without executing participant code.

## Official event details

Use the official December challenge page for eligibility, event deadlines, and any interview requirements. The page and the selected challenge's live Orchestrate MCP context provide current submission requirements. You can upload the same artifacts manually in the browser or with MCP assistance. See [upload and review](SUBMISSION.md#upload-and-review).
