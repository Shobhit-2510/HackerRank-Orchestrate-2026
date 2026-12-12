"""Evidence grounding validation to reject fabricated or unretrieved IDs."""

from __future__ import annotations

from .models import ComparisonEntry, EvidenceRef, LLMReasoningOutput


def validate_evidence_grounding(
    reasoning: LLMReasoningOutput,
    valid_source_ids: set[str],
) -> tuple[LLMReasoningOutput, list[str]]:
    """Filter out any evidence_refs or analyzed comparison_ids not in valid_source_ids."""
    warnings: list[str] = []

    grounded_refs: list[EvidenceRef] = []
    for ref in reasoning.evidence_refs:
        if ref.source_id in valid_source_ids:
            grounded_refs.append(ref)
        else:
            warnings.append(f"Rejected ungrounded evidence source_id '{ref.source_id}'.")

    grounded_comparisons: list[ComparisonEntry] = []
    for comp in reasoning.comparisons:
        if comp.status == "analyzed" and comp.comparison_id:
            if comp.comparison_id not in valid_source_ids:
                warnings.append(
                    f"Rejected ungrounded analyzed comparison_id '{comp.comparison_id}'."
                )
                continue
        grounded_comparisons.append(comp)

    cleaned = reasoning.model_copy(
        update={
            "evidence_refs": grounded_refs,
            "comparisons": grounded_comparisons,
        }
    )
    return cleaned, warnings
