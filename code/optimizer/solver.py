"""Deterministic piecewise-linear LP budget solver using scipy.optimize.linprog."""

from __future__ import annotations

from collections import defaultdict
from typing import Optional

import numpy as np
from scipy.optimize import linprog

from .models import (
    AdCandidate,
    AllocationItem,
    EvidenceState,
    OptimizationInput,
    OptimizationResult,
    SpendSegment,
)
from .verifier import verify_allocation


def _prepare_segments(cand: AdCandidate, eff_cap: Optional[float], budget_usd: float) -> list[SpendSegment]:
    """Return validated non-increasing piecewise-linear spend segments for a candidate."""
    if cand.segments:
        ordered = sorted(cand.segments, key=lambda s: s.segment_index)
        for prev, curr in zip(ordered, ordered[1:]):
            if curr.marginal_kpi_per_usd > prev.marginal_kpi_per_usd + 1e-9:
                raise ValueError(
                    f"Candidate ({cand.ad_id}, {cand.scope_id}) has increasing marginal return "
                    f"({prev.marginal_kpi_per_usd} -> {curr.marginal_kpi_per_usd}); violates concavity."
                )
        return ordered

    rate = cand.marginal_kpi_per_usd or 0.0
    cap = eff_cap if eff_cap is not None else budget_usd
    return [SpendSegment(segment_index=0, cap_usd=max(0.0, cap), marginal_kpi_per_usd=rate)]


def _diagnose_infeasibility(
    opt_input: OptimizationInput,
    eligible_candidates: list[tuple[AdCandidate, Optional[float]]],
    scope_by_id: dict[str, object],
) -> str:
    """Explain why the LP is infeasible without relaxing any hard constraints."""
    if opt_input.budget_usd < 0:
        return f"Negative budget_usd ({opt_input.budget_usd}) is infeasible."

    total_cap = sum(
        (cap if cap is not None else opt_input.budget_usd)
        for _, cap in eligible_candidates
    )
    reasons: list[str] = []
    if not opt_input.allow_partial_allocation and total_cap < opt_input.budget_usd - 1e-6:
        reasons.append(
            f"allow_partial_allocation=False requires spending ${opt_input.budget_usd:.2f}, "
            f"but total eligible/supported capacity is only ${total_cap:.2f}."
        )
    if opt_input.min_total_allocation_usd > total_cap + 1e-6:
        reasons.append(
            f"min_total_allocation_usd (${opt_input.min_total_allocation_usd:.2f}) exceeds "
            f"total eligible/supported capacity (${total_cap:.2f})."
        )
    if opt_input.min_total_allocation_usd > opt_input.budget_usd + 1e-6:
        reasons.append(
            f"min_total_allocation_usd (${opt_input.min_total_allocation_usd:.2f}) exceeds "
            f"budget_usd (${opt_input.budget_usd:.2f})."
        )
    if not reasons:
        reasons.append("Conflicting scope caps, ad caps, and minimum allocation constraints.")
    return " ".join(reasons)


def solve_budget_lp(opt_input: OptimizationInput) -> OptimizationResult:
    """Solve the constrained budget allocation problem via continuous LP (HiGHS)."""
    scope_by_id = {s.scope_id: s for s in opt_input.scopes}

    if opt_input.budget_usd < -1e-9:
        diag = f"Negative budget_usd ({opt_input.budget_usd}) is infeasible."
        ver = verify_allocation(opt_input, {}, 0.0, 0.0)
        return OptimizationResult(
            case_id=opt_input.case_id,
            status="infeasible",
            allocations=[],
            unallocated_budget_usd=0.0,
            total_expected_kpi=0.0,
            diagnosis=diag,
            verification=ver,
        )

    if abs(opt_input.budget_usd) <= 1e-9:
        ver = verify_allocation(opt_input, {}, 0.0, 0.0)
        return OptimizationResult(
            case_id=opt_input.case_id,
            status="zero_budget",
            allocations=[],
            unallocated_budget_usd=0.0,
            total_expected_kpi=0.0,
            verification=ver,
        )

    abstained: list[dict[str, str]] = []
    active: list[tuple[AdCandidate, list[SpendSegment], Optional[float]]] = []

    for cand in opt_input.candidates:
        scope = scope_by_id.get(cand.scope_id)
        if scope is None or not scope.eligible:
            abstained.append(
                {
                    "ad_id": cand.ad_id,
                    "scope_id": cand.scope_id,
                    "reason": cand.exclusion_reason or "Scope is ineligible.",
                }
            )
            continue

        if cand.evidence_state != EvidenceState.SUPPORTED:
            abstained.append(
                {
                    "ad_id": cand.ad_id,
                    "scope_id": cand.scope_id,
                    "reason": cand.exclusion_reason or f"Evidence state is {cand.evidence_state.value}.",
                }
            )
            continue

        eff_cap = cand.effective_cap_usd(scope.max_spend_usd)
        if eff_cap is not None and eff_cap <= 1e-9:
            abstained.append(
                {
                    "ad_id": cand.ad_id,
                    "scope_id": cand.scope_id,
                    "reason": cand.exclusion_reason or "Effective spend cap is $0.",
                }
            )
            continue

        segs = _prepare_segments(cand, eff_cap, opt_input.budget_usd)
        cand.segments = segs
        active.append((cand, segs, eff_cap))

    # If no active candidates
    if not active:
        if not opt_input.allow_partial_allocation or opt_input.min_total_allocation_usd > 1e-6:
            diag = _diagnose_infeasibility(opt_input, [], scope_by_id)
            ver = verify_allocation(opt_input, {}, opt_input.budget_usd, 0.0)
            return OptimizationResult(
                case_id=opt_input.case_id,
                status="infeasible",
                allocations=[],
                unallocated_budget_usd=round(opt_input.budget_usd, 4),
                total_expected_kpi=0.0,
                abstained_candidates=abstained,
                diagnosis=diag,
                verification=ver,
            )
        ver = verify_allocation(opt_input, {}, opt_input.budget_usd, 0.0)
        return OptimizationResult(
            case_id=opt_input.case_id,
            status="optimal",
            allocations=[],
            unallocated_budget_usd=round(opt_input.budget_usd, 4),
            total_expected_kpi=0.0,
            abstained_candidates=abstained,
            verification=ver,
        )

    # Build LP variables: [seg_vars..., U]
    var_map: list[tuple[int, AdCandidate, SpendSegment]] = []
    c_vec: list[float] = []
    bounds: list[tuple[float, Optional[float]]] = []

    for idx, (cand, segs, _) in enumerate(active):
        for seg in segs:
            var_map.append((idx, cand, seg))
            c_vec.append(-seg.marginal_kpi_per_usd)
            bounds.append((0.0, max(0.0, seg.cap_usd)))

    u_idx = len(var_map)
    c_vec.append(0.0)  # Unallocated budget has 0 objective contribution
    u_bound = (0.0, None) if opt_input.allow_partial_allocation else (0.0, 0.0)
    bounds.append(u_bound)
    n_vars = len(c_vec)

    # Equality: sum(x) + U = budget_usd
    A_eq = np.ones((1, n_vars), dtype=float)
    b_eq = np.array([opt_input.budget_usd], dtype=float)

    # Inequalities
    A_ub_rows: list[np.ndarray] = []
    b_ub_vals: list[float] = []

    # Per-candidate effective cap
    cand_var_indices: dict[int, list[int]] = defaultdict(list)
    scope_var_indices: dict[str, list[int]] = defaultdict(list)
    for v_idx, (c_idx, cand, _) in enumerate(var_map):
        cand_var_indices[c_idx].append(v_idx)
        scope_var_indices[cand.scope_id].append(v_idx)

    for c_idx, (cand, _, eff_cap) in enumerate(active):
        if eff_cap is not None:
            row = np.zeros(n_vars, dtype=float)
            for v_idx in cand_var_indices[c_idx]:
                row[v_idx] = 1.0
            A_ub_rows.append(row)
            b_ub_vals.append(eff_cap)

    # Per-scope cap
    for scope_id, v_indices in scope_var_indices.items():
        scope = scope_by_id[scope_id]
        if scope.max_spend_usd is not None:
            row = np.zeros(n_vars, dtype=float)
            for v_idx in v_indices:
                row[v_idx] = 1.0
            A_ub_rows.append(row)
            b_ub_vals.append(scope.max_spend_usd)

    # Min total allocation
    if opt_input.min_total_allocation_usd > 0:
        row = np.zeros(n_vars, dtype=float)
        for v_idx in range(u_idx):
            row[v_idx] = -1.0
        A_ub_rows.append(row)
        b_ub_vals.append(-opt_input.min_total_allocation_usd)

    A_ub = np.vstack(A_ub_rows) if A_ub_rows else None
    b_ub = np.array(b_ub_vals, dtype=float) if b_ub_vals else None

    res = linprog(
        c=np.array(c_vec, dtype=float),
        A_ub=A_ub,
        b_ub=b_ub,
        A_eq=A_eq,
        b_eq=b_eq,
        bounds=bounds,
        method="highs",
    )

    if not res.success:
        diag = _diagnose_infeasibility(
            opt_input, [(c, cap) for c, _, cap in active], scope_by_id
        )
        ver = verify_allocation(opt_input, {}, opt_input.budget_usd, 0.0)
        return OptimizationResult(
            case_id=opt_input.case_id,
            status="infeasible",
            allocations=[],
            unallocated_budget_usd=round(opt_input.budget_usd, 4),
            total_expected_kpi=0.0,
            abstained_candidates=abstained,
            diagnosis=f"Solver status ({res.message}): {diag}",
            verification=ver,
        )

    x = res.x
    alloc_by_pair: dict[tuple[str, str], float] = defaultdict(float)
    kpi_by_pair: dict[tuple[str, str], float] = defaultdict(float)
    for v_idx, (_, cand, seg) in enumerate(var_map):
        val = float(x[v_idx])
        if val > 1e-7:
            key = (cand.ad_id, cand.scope_id)
            alloc_by_pair[key] += val
            kpi_by_pair[key] += val * seg.marginal_kpi_per_usd

    unallocated = float(x[u_idx])
    total_kpi = sum(kpi_by_pair.values())

    allocations = [
        AllocationItem(
            ad_variant_id=ad_id,
            scope_id=scope_id,
            allocation_usd=round(amt, 4),
            expected_kpi_gain=round(kpi_by_pair[(ad_id, scope_id)], 6),
        )
        for (ad_id, scope_id), amt in sorted(alloc_by_pair.items())
    ]

    ver = verify_allocation(opt_input, dict(alloc_by_pair), unallocated, total_kpi)
    return OptimizationResult(
        case_id=opt_input.case_id,
        status="optimal",
        allocations=allocations,
        unallocated_budget_usd=round(unallocated, 4),
        total_expected_kpi=round(total_kpi, 6),
        abstained_candidates=abstained,
        verification=ver,
    )
