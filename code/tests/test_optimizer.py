"""Phase 3 unit tests for Constrained Budget Optimization."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CODE_DIR = REPO_ROOT / "code"
DATASET_DIR = REPO_ROOT / "dataset"

if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from data_engine import load_marketing_requests  # noqa: E402
from optimizer import (  # noqa: E402
    AdCandidate,
    BudgetOptimizer,
    EvidenceState,
    OptimizationInput,
    ScopeConstraint,
    SpendSegment,
    solve_budget_lp,
    verify_allocation,
)


def test_simple_two_ad_allocation_and_reconciliation() -> None:
    opt_in = OptimizationInput(
        case_id="c1",
        budget_usd=100.0,
        objective="cost_per_outcome",
        scopes=[ScopeConstraint(scope_id="s1", eligible=True, max_spend_usd=200.0)],
        candidates=[
            AdCandidate(ad_id="ad1", scope_id="s1", evidence_state=EvidenceState.SUPPORTED, marginal_kpi_per_usd=0.5, ad_max_spend_usd=60.0),
            AdCandidate(ad_id="ad2", scope_id="s1", evidence_state=EvidenceState.SUPPORTED, marginal_kpi_per_usd=0.2, ad_max_spend_usd=80.0),
        ],
    )
    res = solve_budget_lp(opt_in)
    assert res.status == "optimal"
    assert res.verification.passed
    alloc_map = {a.ad_variant_id: a.allocation_usd for a in res.allocations}
    assert alloc_map["ad1"] == pytest.approx(60.0)
    assert alloc_map["ad2"] == pytest.approx(40.0)
    assert res.unallocated_budget_usd == pytest.approx(0.0)


def test_spending_caps_remaining_capacity_and_scope_caps() -> None:
    opt_in = OptimizationInput(
        case_id="c2",
        budget_usd=200.0,
        objective="cost_per_outcome",
        scopes=[
            ScopeConstraint(scope_id="s1", eligible=True, max_spend_usd=90.0),
            ScopeConstraint(scope_id="s2", eligible=True, max_spend_usd=50.0),
        ],
        candidates=[
            # remaining_capacity=5 * cpo=10 => effective cap 50
            AdCandidate(ad_id="ad1", scope_id="s1", evidence_state=EvidenceState.SUPPORTED, marginal_kpi_per_usd=0.8, ad_max_spend_usd=100.0, remaining_capacity=5, cost_per_outcome=10.0),
            AdCandidate(ad_id="ad2", scope_id="s1", evidence_state=EvidenceState.SUPPORTED, marginal_kpi_per_usd=0.4, ad_max_spend_usd=100.0),
            AdCandidate(ad_id="ad3", scope_id="s2", evidence_state=EvidenceState.SUPPORTED, marginal_kpi_per_usd=0.3, ad_max_spend_usd=100.0),
        ],
    )
    res = solve_budget_lp(opt_in)
    assert res.status == "optimal"
    assert res.verification.passed
    alloc = {(a.ad_variant_id, a.scope_id): a.allocation_usd for a in res.allocations}
    assert alloc[("ad1", "s1")] == pytest.approx(50.0)
    assert alloc[("ad2", "s1")] == pytest.approx(40.0)  # scope s1 cap 90 - 50
    assert alloc[("ad3", "s2")] == pytest.approx(50.0)  # scope s2 cap 50
    assert res.unallocated_budget_usd == pytest.approx(60.0)


def test_ineligible_unknown_and_violated_abstention() -> None:
    opt_in = OptimizationInput(
        case_id="c3",
        budget_usd=150.0,
        objective="cost_per_outcome",
        scopes=[
            ScopeConstraint(scope_id="s_ok", eligible=True, max_spend_usd=200.0),
            ScopeConstraint(scope_id="s_no", eligible=False, max_spend_usd=200.0),
        ],
        candidates=[
            AdCandidate(ad_id="ad_good", scope_id="s_ok", evidence_state=EvidenceState.SUPPORTED, marginal_kpi_per_usd=0.5, ad_max_spend_usd=40.0),
            AdCandidate(ad_id="ad_unk", scope_id="s_ok", evidence_state=EvidenceState.UNKNOWN, marginal_kpi_per_usd=0.9, ad_max_spend_usd=100.0),
            AdCandidate(ad_id="ad_vio", scope_id="s_ok", evidence_state=EvidenceState.VIOLATED, marginal_kpi_per_usd=0.9, ad_max_spend_usd=100.0),
            AdCandidate(ad_id="ad_inel", scope_id="s_no", evidence_state=EvidenceState.SUPPORTED, marginal_kpi_per_usd=0.9, ad_max_spend_usd=100.0),
        ],
    )
    res = solve_budget_lp(opt_in)
    assert res.status == "optimal"
    assert res.verification.passed
    assert len(res.allocations) == 1
    assert res.allocations[0].ad_variant_id == "ad_good"
    assert res.allocations[0].allocation_usd == pytest.approx(40.0)
    assert res.unallocated_budget_usd == pytest.approx(110.0)
    assert len(res.abstained_candidates) == 3


def test_diminishing_returns_piecewise_linear() -> None:
    opt_in = OptimizationInput(
        case_id="c4",
        budget_usd=100.0,
        objective="net_value",
        scopes=[ScopeConstraint(scope_id="s1", eligible=True, max_spend_usd=200.0)],
        candidates=[
            AdCandidate(
                ad_id="ad1",
                scope_id="s1",
                evidence_state=EvidenceState.SUPPORTED,
                segments=[
                    SpendSegment(segment_index=0, cap_usd=40.0, marginal_kpi_per_usd=3.2),
                    SpendSegment(segment_index=1, cap_usd=40.0, marginal_kpi_per_usd=1.5),
                ],
            ),
            AdCandidate(
                ad_id="ad2",
                scope_id="s1",
                evidence_state=EvidenceState.SUPPORTED,
                segments=[
                    SpendSegment(segment_index=0, cap_usd=50.0, marginal_kpi_per_usd=2.0),
                ],
            ),
        ],
    )
    res = solve_budget_lp(opt_in)
    assert res.status == "optimal"
    assert res.verification.passed
    alloc = {a.ad_variant_id: a.allocation_usd for a in res.allocations}
    # Best segments: ad1 seg0 ($40 @ 3.2), ad2 seg0 ($50 @ 2.0), ad1 seg1 ($10 @ 1.5)
    assert alloc["ad1"] == pytest.approx(50.0)
    assert alloc["ad2"] == pytest.approx(50.0)
    assert res.total_expected_kpi == pytest.approx(40 * 3.2 + 50 * 2.0 + 10 * 1.5)

    # Non-concave segment should raise ValueError
    bad_opt = OptimizationInput(
        case_id="c_bad",
        budget_usd=50.0,
        objective="net_value",
        scopes=[ScopeConstraint(scope_id="s1", eligible=True)],
        candidates=[
            AdCandidate(
                ad_id="ad1",
                scope_id="s1",
                evidence_state=EvidenceState.SUPPORTED,
                segments=[
                    SpendSegment(segment_index=0, cap_usd=25.0, marginal_kpi_per_usd=1.0),
                    SpendSegment(segment_index=1, cap_usd=25.0, marginal_kpi_per_usd=2.0),
                ],
            )
        ],
    )
    with pytest.raises(ValueError, match="concavity"):
        solve_budget_lp(bad_opt)


def test_insufficient_budget_zero_budget_and_infeasible() -> None:
    # Insufficient budget: only $30 available, cap is $100
    opt_insuff = OptimizationInput(
        case_id="c_insuff",
        budget_usd=30.0,
        objective="cost_per_outcome",
        scopes=[ScopeConstraint(scope_id="s1", eligible=True, max_spend_usd=100.0)],
        candidates=[
            AdCandidate(ad_id="ad1", scope_id="s1", evidence_state=EvidenceState.SUPPORTED, marginal_kpi_per_usd=0.5, ad_max_spend_usd=100.0),
        ],
    )
    res_insuff = solve_budget_lp(opt_insuff)
    assert res_insuff.status == "optimal"
    assert res_insuff.allocations[0].allocation_usd == pytest.approx(30.0)
    assert res_insuff.unallocated_budget_usd == pytest.approx(0.0)

    # Zero budget
    opt_zero = opt_insuff.model_copy(update={"budget_usd": 0.0})
    res_zero = solve_budget_lp(opt_zero)
    assert res_zero.status == "zero_budget"
    assert res_zero.verification.passed
    assert res_zero.unallocated_budget_usd == pytest.approx(0.0)

    # Infeasible: allow_partial_allocation=False when cap (50) < budget (100)
    opt_inf = OptimizationInput(
        case_id="c_inf",
        budget_usd=100.0,
        objective="cost_per_outcome",
        allow_partial_allocation=False,
        scopes=[ScopeConstraint(scope_id="s1", eligible=True, max_spend_usd=50.0)],
        candidates=[
            AdCandidate(ad_id="ad1", scope_id="s1", evidence_state=EvidenceState.SUPPORTED, marginal_kpi_per_usd=0.5, ad_max_spend_usd=50.0),
        ],
    )
    res_inf = solve_budget_lp(opt_inf)
    assert res_inf.status == "infeasible"
    assert res_inf.diagnosis is not None
    assert "allow_partial_allocation=False" in res_inf.diagnosis
    assert res_inf.verification.budget_reconciled


def test_independent_verifier_catches_violations() -> None:
    opt_in = OptimizationInput(
        case_id="c_ver",
        budget_usd=100.0,
        objective="cost_per_outcome",
        scopes=[ScopeConstraint(scope_id="s1", eligible=True, max_spend_usd=50.0)],
        candidates=[
            AdCandidate(ad_id="ad1", scope_id="s1", evidence_state=EvidenceState.SUPPORTED, marginal_kpi_per_usd=0.5, segments=[SpendSegment(segment_index=0, cap_usd=50.0, marginal_kpi_per_usd=0.5)]),
        ],
    )
    bad_ver = verify_allocation(opt_in, {("ad1", "s1"): 80.0}, 20.0, 40.0)
    assert not bad_ver.passed
    assert any("exceeds" in v for v in bad_ver.violations)


def test_real_dataset_case_01_optimization() -> None:
    reqs = load_marketing_requests(DATASET_DIR / "sample_marketing_requests.csv")
    case_01 = next(r for r in reqs if r.case_id == "case_01")
    optimizer = BudgetOptimizer(DATASET_DIR)
    res = optimizer.optimize_request(case_01)
    assert res.status == "optimal"
    assert res.verification.passed
    assert res.verification.budget_reconciled
