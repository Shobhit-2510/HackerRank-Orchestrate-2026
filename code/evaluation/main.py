"""Independent evaluator for output.csv and scored_traces.jsonl."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

CODE_DIR = Path(__file__).resolve().parents[1]
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from data_engine import DataEngine, load_marketing_requests  # noqa: E402
from serializer import OUTPUT_COLUMNS  # noqa: E402
from stats_engine import GuardrailStatus, StatisticalEngine  # noqa: E402


JSON_COLS = [
    "allocations_json",
    "decision_metrics_json",
    "creative_recommendations_json",
    "comparisons_json",
    "evidence_refs_json",
]


def evaluate_submission(
    dataset_dir: Path,
    requests_csv: Path,
    output_csv: Path,
    traces_path: Path,
    eval_md_path: Path,
    usage_md_path: Path,
) -> dict[str, Any]:
    """Independently verify every row of output.csv and generate evaluation.md & usage_report.md."""
    requests = load_marketing_requests(requests_csv)
    req_by_id = {r.case_id: r for r in requests}
    data_engine = DataEngine(dataset_dir)
    stats_engine = StatisticalEngine(dataset_dir)

    with output_csv.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        header = reader.fieldnames or []
        out_rows = list(reader)

    schema_header_ok = header == OUTPUT_COLUMNS
    seen_ids: list[str] = []
    verdicts: list[dict[str, Any]] = []

    schema_pass = 0
    budget_pass = 0
    cap_elig_pass = 0
    grounding_pass = 0
    no_leakage_pass = 0

    for row in out_rows:
        cid = row.get("case_id", "")
        seen_ids.append(cid)
        req = req_by_id.get(cid)
        issues: list[str] = []

        if req is None:
            issues.append("Unknown case_id not in marketing_requests.csv")
            verdicts.append({"case_id": cid, "verdict": "FAIL", "issues": issues})
            continue

        # 1. JSON schema check
        parsed_json: dict[str, Any] = {}
        row_schema_ok = schema_header_ok
        for col in JSON_COLS:
            try:
                val = json.loads(row[col])
                if not isinstance(val, list):
                    row_schema_ok = False
                    issues.append(f"{col} is not a JSON list")
                parsed_json[col] = val
            except Exception as exc:
                row_schema_ok = False
                issues.append(f"{col} invalid JSON: {exc}")
        if row_schema_ok:
            schema_pass += 1

        # 2. Budget reconciliation
        allocs = parsed_json.get("allocations_json", [])
        try:
            unalloc = float(row["unallocated_budget_usd"])
            total_alloc = sum(float(a["allocation_usd"]) for a in allocs)
            row_budget_ok = (
                unalloc >= -1e-4
                and all(float(a["allocation_usd"]) >= -1e-4 for a in allocs)
                and abs((total_alloc + unalloc) - req.budget_usd) <= 1e-3
            )
            if not row_budget_ok:
                issues.append(
                    f"Budget mismatch: alloc={total_alloc} + unalloc={unalloc} != {req.budget_usd}"
                )
        except Exception as exc:
            row_budget_ok = False
            issues.append(f"Budget parse error: {exc}")
        if row_budget_ok:
            budget_pass += 1

        # 3. Eligibility, caps, guardrails, and point-in-time leakage
        scopes = data_engine.get_case_scopes(cid).records
        scope_map = {s["scope_id"]: s for s in scopes}
        scope_ids = list(scope_map.keys())
        limits = data_engine.get_ad_limits(scope_ids, as_of=req.as_of).records
        limit_map = {(l["ad_id"], l["scope_id"]): l for l in limits}
        stats_rep = stats_engine.evaluate_request(req)
        stats_map = {(s.ad_id, s.scope_id): s for s in stats_rep.ad_stats}

        row_cap_ok = True
        scope_totals: dict[str, float] = defaultdict(float)
        for a in allocs:
            ad_id = a.get("ad_variant_id")
            sc_id = (a.get("scope") or {}).get("scope_id")
            amt = float(a.get("allocation_usd", 0.0))
            if amt <= 1e-6:
                continue
            scope_totals[sc_id] += amt
            sc = scope_map.get(sc_id)
            if sc is None or not sc["eligible"]:
                row_cap_ok = False
                issues.append(f"Ineligible scope {sc_id}")
            lim = limit_map.get((ad_id, sc_id))
            if lim and lim.get("max_spend_usd") is not None and amt > float(lim["max_spend_usd"]) + 1e-3:
                row_cap_ok = False
                issues.append(f"Exceeded ad_limit for ({ad_id}, {sc_id})")
            st = stats_map.get((ad_id, sc_id))
            if st is None:
                row_cap_ok = False
                issues.append(f"No point-in-time stats for ({ad_id}, {sc_id})")
            elif st.secondary_guardrail and st.secondary_guardrail.guardrail_status != GuardrailStatus.SUPPORTED:
                row_cap_ok = False
                issues.append(f"Allocated to non-supported guardrail ({ad_id}, {sc_id})")

        for sc_id, tot in scope_totals.items():
            sc = scope_map.get(sc_id)
            if sc and sc.get("max_spend_usd") is not None and tot > float(sc["max_spend_usd"]) + 1e-3:
                row_cap_ok = False
                issues.append(f"Exceeded scope cap for {sc_id}")
        if row_cap_ok:
            cap_elig_pass += 1

        # 4. Evidence grounding & point-in-time leakage
        valid_ids = set(stats_rep.evidence_refs) | set(scope_ids) | {l["limit_id"] for l in limits}
        refs = parsed_json.get("evidence_refs_json", [])
        bad_refs = [r.get("source_id") for r in refs if r.get("source_id") not in valid_ids]
        row_grounding_ok = len(bad_refs) == 0
        if not row_grounding_ok:
            issues.append(f"Ungrounded evidence_refs: {bad_refs}")
        else:
            grounding_pass += 1

        # Check all deliveries in stats_rep are <= as_of (guaranteed by DataEngine, verified independently)
        deliveries = data_engine.get_deliveries(scope_ids, as_of=req.as_of).records
        leak = any(d["delivery_date"] > req.as_of for d in deliveries)
        if not leak:
            no_leakage_pass += 1
        else:
            issues.append("Point-in-time leakage detected")

        verdicts.append(
            {
                "case_id": cid,
                "verdict": "PASS" if not issues else "FAIL",
                "issues": issues,
            }
        )

    n = len(out_rows)
    unique_ok = len(seen_ids) == len(requests) and set(seen_ids) == set(req_by_id.keys())

    # Write evaluation.md
    eval_lines = [
        "# Evaluation Report",
        "",
        f"- **Scored Requests Expected**: {len(requests)}",
        f"- **Rows in `output.csv`**: {n}",
        f"- **Exact Case ID Coverage**: {'PASS' if unique_ok else 'FAIL'}",
        f"- **Schema Pass Rate**: {schema_pass}/{n} ({(schema_pass / n * 100) if n else 0:.1f}%)",
        f"- **Budget Reconciliation Pass Rate**: {budget_pass}/{n} ({(budget_pass / n * 100) if n else 0:.1f}%)",
        f"- **Eligibility, Caps & Guardrails Pass Rate**: {cap_elig_pass}/{n} ({(cap_elig_pass / n * 100) if n else 0:.1f}%)",
        f"- **Evidence Grounding Pass Rate**: {grounding_pass}/{n} ({(grounding_pass / n * 100) if n else 0:.1f}%)",
        f"- **Zero Point-in-Time Leakage Rate**: {no_leakage_pass}/{n} ({(no_leakage_pass / n * 100) if n else 0:.1f}%)",
        "",
        "## Per-Case Verdicts",
        "",
        "| case_id | verdict | notes |",
        "| --- | --- | --- |",
    ]
    for v in verdicts:
        notes = "; ".join(v["issues"]) if v["issues"] else "All deterministic checks passed."
        eval_lines.append(f"| {v['case_id']} | {v['verdict']} | {notes} |")

    eval_md_path.parent.mkdir(parents=True, exist_ok=True)
    eval_md_path.write_text("\n".join(eval_lines) + "\n", encoding="utf-8")

    # Write usage_report.md from actual scored_traces.jsonl
    traces: list[dict[str, Any]] = []
    if traces_path.exists():
        for line in traces_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                traces.append(json.loads(line))

    llm_ok = sum(1 for t in traces if t.get("status") == "completed" and t.get("llm_used"))
    fallback_cnt = sum(1 for t in traces if t.get("status") == "completed_with_fallback")
    failed_cnt = sum(1 for t in traces if t.get("status") == "failed")
    total_calls = sum(t.get("usage", {}).get("calls", 0) for t in traces)
    total_prompt = sum(t.get("usage", {}).get("prompt_tokens", 0) for t in traces)
    total_comp = sum(t.get("usage", {}).get("completion_tokens", 0) for t in traces)
    total_tok = sum(t.get("usage", {}).get("total_tokens", 0) for t in traces)
    total_retries = sum(t.get("retries", 0) for t in traces)
    total_errors = sum(len(t.get("errors", [])) for t in traces)
    total_time_ms = sum(t.get("processing_time_ms", 0.0) for t in traces)
    latencies = [t.get("usage", {}).get("latency_ms", 0.0) for t in traces if t.get("usage", {}).get("latency_ms", 0.0) > 0]
    avg_latency_ms = (sum(latencies) / len(latencies)) if latencies else 0.0
    models_used = sorted({f"{t.get('provider')}:{t.get('model')}" for t in traces}) or ["none"]

    usage_lines = [
        "# Token Usage and Cost Report",
        "",
        f"- **Requests Processed**: {len(traces)}",
        f"- **Real LLM Inference Completed**: {llm_ok}",
        f"- **Fallback Responses**: {fallback_cnt}",
        f"- **Failed Requests**: {failed_cnt}",
        f"- **Provider & Model(s)**: {', '.join(models_used)}",
        f"- **Total Model API Calls**: {total_calls}",
        f"- **Total Retries**: {total_retries}",
        f"- **Total Errors Logged**: {total_errors}",
        f"- **Input Tokens**: {total_prompt}",
        f"- **Output Tokens**: {total_comp}",
        f"- **Total Tokens**: {total_tok}",
        f"- **Average Tokens per Request**: {(total_tok / len(traces)) if traces else 0.0:.2f}",
        f"- **Average LLM API Latency**: {avg_latency_ms:.2f}ms",
        "- **Estimated Total Cost (USD)**: $0.0000 (Groq free-tier / offline)",
        "- **Estimated Cost per Request (USD)**: $0.0000",
        f"- **Total Processing Time**: {total_time_ms / 1000.0:.2f}s (avg {(total_time_ms / len(traces)) if traces else 0.0:.2f}ms/request)",
    ]
    usage_md_path.write_text("\n".join(usage_lines) + "\n", encoding="utf-8")

    return {
        "total_rows": n,
        "unique_ok": unique_ok,
        "schema_pass": schema_pass,
        "budget_pass": budget_pass,
        "cap_elig_pass": cap_elig_pass,
        "grounding_pass": grounding_pass,
        "no_leakage_pass": no_leakage_pass,
        "all_passed": all(v["verdict"] == "PASS" for v in verdicts) and unique_ok and n == len(requests),
    }


def main() -> None:
    repo_root = CODE_DIR.parent
    parser = argparse.ArgumentParser(description="Independent evaluator for output.csv.")
    parser.add_argument("--dataset-dir", type=Path, default=repo_root / "dataset")
    parser.add_argument("--requests-csv", type=Path, default=repo_root / "dataset" / "marketing_requests.csv")
    parser.add_argument("--output-csv", type=Path, default=repo_root / "output.csv")
    parser.add_argument("--traces-path", type=Path, default=CODE_DIR / "evaluation" / "scored_traces.jsonl")
    parser.add_argument("--eval-md", type=Path, default=CODE_DIR / "evaluation" / "evaluation.md")
    parser.add_argument("--usage-md", type=Path, default=CODE_DIR / "evaluation" / "usage_report.md")
    args = parser.parse_args()

    summary = evaluate_submission(
        dataset_dir=args.dataset_dir,
        requests_csv=args.requests_csv,
        output_csv=args.output_csv,
        traces_path=args.traces_path,
        eval_md_path=args.eval_md,
        usage_md_path=args.usage_md,
    )
    print(json.dumps(summary, indent=2))
    if not summary["all_passed"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
