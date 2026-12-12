"""Serializer converting AgentCaseResult objects into output.csv rows."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from agent.models import AgentCaseResult
from stats_engine.models import GuardrailStatus


OUTPUT_COLUMNS = [
    "case_id",
    "allocations_json",
    "unallocated_budget_usd",
    "decision_metrics_json",
    "creative_recommendations_json",
    "comparisons_json",
    "evidence_refs_json",
    "rationale",
]


def _compact_json(obj: Any) -> str:
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False)


def _format_num(val: float) -> int | float:
    rounded = round(val, 4)
    if abs(rounded - round(rounded)) < 1e-6:
        return int(round(rounded))
    return rounded


def serialize_case_result(res: AgentCaseResult) -> dict[str, Any]:
    """Convert an AgentCaseResult into a single output.csv row dict."""
    opt = res.optimization_result
    stats = res.stats_report
    reasoning = res.llm_reasoning

    if opt is not None:
        allocs = [
            {
                "ad_variant_id": a.ad_variant_id,
                "scope": {"scope_id": a.scope_id},
                "allocation_usd": _format_num(a.allocation_usd),
            }
            for a in opt.allocations
        ]
        unallocated = _format_num(opt.unallocated_budget_usd)
    else:
        allocs = []
        unallocated = _format_num(res.request.budget_usd)

    decision_metrics: list[dict[str, Any]] = []
    if stats is not None:
        for st in stats.ad_stats:
            entry: dict[str, Any] = {
                "ad_variant_id": st.ad_id,
                "scope": {"scope_id": st.scope_id},
                "primary": {
                    "name": st.primary_kpi.name,
                    "value": st.primary_kpi.value,
                    "unit": st.primary_kpi.unit,
                    "status": st.primary_kpi.status.value,
                },
            }
            if st.secondary_guardrail is not None:
                sg = st.secondary_guardrail
                meets: bool | None
                if sg.guardrail_status == GuardrailStatus.SUPPORTED:
                    meets = True
                elif sg.guardrail_status == GuardrailStatus.VIOLATED:
                    meets = False
                else:
                    meets = None
                entry["secondary"] = {
                    "name": sg.name,
                    "value": sg.value_pct,
                    "unit": "percent",
                    "status": sg.status.value,
                    "operator": sg.operator,
                    "limit": sg.limit_pct,
                    "meets_limit": meets,
                }
            decision_metrics.append(entry)

    creative_recs = (
        [c.model_dump() for c in reasoning.creative_recommendations]
        if reasoning is not None
        else []
    )
    comparisons = (
        [c.model_dump() for c in reasoning.comparisons]
        if reasoning is not None
        else []
    )
    evidence_refs = (
        [e.model_dump() for e in reasoning.evidence_refs]
        if reasoning is not None
        else []
    )

    if reasoning is not None:
        rationale = reasoning.rationale
    else:
        rationale = f"Processing failed for {res.case_id}: {res.error or 'unknown error'}"

    return {
        "case_id": res.case_id,
        "allocations_json": _compact_json(allocs),
        "unallocated_budget_usd": unallocated,
        "decision_metrics_json": _compact_json(decision_metrics),
        "creative_recommendations_json": _compact_json(creative_recs),
        "comparisons_json": _compact_json(comparisons),
        "evidence_refs_json": _compact_json(evidence_refs),
        "rationale": rationale,
    }


def write_output_csv(results: list[AgentCaseResult], output_path: str | Path) -> None:
    """Write AgentCaseResult rows to output.csv using UTF-8 and LF line endings."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=OUTPUT_COLUMNS, lineterminator="\n")
        writer.writeheader()
        for res in results:
            writer.writerow(serialize_case_result(res))
