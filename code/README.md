# HackerRank Orchestrate · December 2026 — Campaign Budget Allocation Agent

## Architecture
- `data_engine/`: Point-in-time read-only SQLite query tools across all 8 databases (`<= as_of`), CSV/brief loaders, and evidence provenance tracking.
- `stats_engine/`: Deterministic primary/secondary KPI calculations, Wilson/Poisson confidence intervals, 3-state guardrail evaluation (`supported`, `violated`, `unknown`), and causal A/B test validation (`scipy.stats`, `statsmodels`).
- `optimizer/`: Piecewise-linear LP budget allocator (`scipy.optimize.linprog` HiGHS) with hard eligibility, scope cap, ad limit, remaining capacity, and guardrail enforcement, plus independent post-solve verification.
- `multimodal/`: Selective JPG/MP4 keyframe inspection triggered by metric or video drop-off anomalies.
- `agent/`: Configurable OpenAI/Gemini `httpx` client with Pydantic validation, logged `AgentToolkit`, evidence grounding, and per-request failure isolation.
- `evaluation/`: Independent verifier generating `evaluation/evaluation.md` and `evaluation/usage_report.md`.

## Setup & Reproduction
```bash
pip install -r code/requirements.txt
python code/main.py --requests-csv dataset/marketing_requests.csv --output-csv output.csv --traces-path code/evaluation/scored_traces.jsonl
python code/evaluation/main.py
```

## Notes on Reproducibility & API Usage
- When `OPENAI_API_KEY` (or `GEMINI_API_KEY` with `--provider gemini`) is set, the agent uses the configured LLM/VLM API for qualitative reasoning and creative recommendations while keeping all numerical metrics and LP allocations strictly deterministic.
- When no API key is present (or `--no-llm` is passed), the agent runs in deterministic grounded fallback mode (`$0.00` API cost, zero nondeterminism).
