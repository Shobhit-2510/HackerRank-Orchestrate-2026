"""Independent post-solve verification of allocations, caps, and math."""

from __future__ import annotations

from collections import defaultdict

from .models import (
    EvidenceState,
    OptimizationInput,
    OptimizationResult,
    VerificationReport,
)


def verify_allocation(
    opt_input: OptimizationInput,
    allocations_map: dict[tuple[str, str], float],
    unallocated_usd: float,
    reported_objective: float,
    tol: float = 1e-5,
) -> VerificationReport:
    """Independently verify budget reconciliation, caps, eligibility, and objective."""
    violations: list[str] = []
    scope_by_id = {s.scope_id: s for s in opt_input.scopes}
    cand_by_key = {(c.ad_id, c.scope_id): c for c in opt_input.candidates}

    total_allocated = sum(allocations_map.values())
    budget_diff = abs((total_allocated + unallocated_usd) - opt_input.budget_usd)
    budget_reconciled = budget_diff <= tol
    if not budget_reconciled:
        violations.append(
            f"Budget mismatch: allocated({total_allocated:.4f}) + unallocated({unallocated_usd:.4f}) != budget({opt_input.budget_usd:.4f})"
        )

    if unallocated_usd < -tol:
        violations.append(f"Negative unallocated_budget_usd: {unallocated_usd:.4f}")

    scope_totals: dict[str, float] = defaultdict(float)
    recomputed_obj = 0.0

    for (ad_id, scope_id), amt in allocations_map.items():
        if amt < -tol:
            violations.append(f"Negative allocation for ({ad_id}, {scope_id}): {amt:.4f}")
        if amt <= tol:
            continue

        scope_totals[scope_id] += amt
        scope = scope_by_id.get(scope_id)
        if scope is None or not scope.eligible:
            violations.append(f"Allocated ${amt:.2f} to ineligible/missing scope {scope_id}")

        cand = cand_by_key.get((ad_id, scope_id))
        if cand is None:
            violations.append(f"Allocated ${amt:.2f} to unknown candidate ({ad_id}, {scope_id})")
            continue
        if cand.evidence_state != EvidenceState.SUPPORTED:
            violations.append(
                f"Allocated ${amt:.2f} to {cand.evidence_state.value} candidate ({ad_id}, {scope_id})"
            )

        eff_cap = cand.effective_cap_usd(scope.max_spend_usd if scope else None)
        if eff_cap is not None and amt > eff_cap + tol:
            violations.append(
                f"Allocation ${amt:.2f} for ({ad_id}, {scope_id}) exceeds cap ${eff_cap:.2f}"
            )

        # Recompute piecewise-linear objective for this candidate
        rem = amt
        for seg in sorted(cand.segments, key=lambda s: s.segment_index):
            if rem <= 0:
                break
            used = min(rem, seg.cap_usd)
            recomputed_obj += used * seg.marginal_kpi_per_usd
            rem -= used

    for scope_id, stotal in scope_totals.items():
        scope = scope_by_id.get(scope_id)
        if scope and scope.max_spend_usd is not None and stotal > scope.max_spend_usd + tol:
            violations.append(
                f"Scope {scope_id} total ${stotal:.2f} exceeds scope cap ${scope.max_spend_usd:.2f}"
            )

    if abs(recomputed_obj - reported_objective) > max(tol, 1e-4 * max(1.0, abs(recomputed_obj))):
        violations.append(
            f"Objective mismatch: reported={reported_objective:.6f}, recomputed={recomputed_obj:.6f}"
        )

    return VerificationReport(
        passed=len(violations) == 0,
        total_allocated_usd=round(total_allocated, 4),
        unallocated_budget_usd=round(unallocated_usd, 4),
        budget_reconciled=budget_reconciled,
        recomputed_objective=round(recomputed_obj, 6),
        violations=violations,
    )
