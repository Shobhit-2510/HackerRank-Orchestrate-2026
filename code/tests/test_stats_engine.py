"""Phase 2 unit tests for the Statistical Engine."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CODE_DIR = REPO_ROOT / "code"
DATASET_DIR = REPO_ROOT / "dataset"

if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from data_engine import EvidenceStatus, MarketingRequest, load_marketing_requests  # noqa: E402
from stats_engine import (  # noqa: E402
    ABTestVerdict,
    GuardrailStatus,
    StatisticalEngine,
    analyze_ab_test,
    compute_ad_performance,
    evaluate_guardrail,
    poisson_rate_ci,
    wilson_interval,
)


def _make_request(
    objective: str = "cost_per_outcome",
    outcome_value_usd: float | None = None,
    incentive_cost_usd: float | None = None,
    secondary_operator: str = "<=",
    secondary_limit_pct: float = 10.0,
) -> MarketingRequest:
    return MarketingRequest(
        case_id="case_syn",
        campaign_id="camp_syn",
        question="Synthetic test",
        as_of="2026-06-05",
        decision_deadline="2026-06-08",
        budget_usd=200.0,
        objective=objective,
        success_event="order",
        outcome_value_usd=outcome_value_usd,
        incentive_cost_usd=incentive_cost_usd,
        secondary_metric="uninstall_rate",
        secondary_operator=secondary_operator,
        secondary_limit_pct=secondary_limit_pct,
    )


def test_ctr_conversion_and_cost_per_outcome() -> None:
    req = _make_request(objective="cost_per_outcome")
    deliveries = [{"delivery_id": "d1", "impressions": 1000, "clicks": 100, "spend_usd": 50.0}]
    outcomes = [{"report_id": "o1", "delivery_id": "d1", "event": "order", "stage": "outcome", "count": 10, "_status": "confirmed"}]
    sec = [{"report_id": "s1", "delivery_id": "d1", "metric": "uninstall_rate", "numerator": 2, "denominator": 50, "window_days": 7, "_status": "confirmed"}]

    stats = compute_ad_performance(req, "sc1", "ad1", deliveries, outcomes, sec)
    assert stats.ctr.value == pytest.approx(0.10)
    assert stats.conversion_rate.value == pytest.approx(0.10)
    assert stats.cost_per_outcome.value == pytest.approx(5.0)
    assert stats.primary_kpi.name == "cost_per_outcome"
    assert stats.primary_kpi.value == pytest.approx(5.0)
    assert stats.secondary_guardrail is not None
    assert stats.secondary_guardrail.guardrail_status == GuardrailStatus.SUPPORTED
    assert {"d1", "o1", "s1"}.issubset(set(stats.evidence_refs))


def test_zero_denominators_and_null_pending() -> None:
    req = _make_request()
    deliveries = [{"delivery_id": "d1", "impressions": 0, "clicks": 0, "spend_usd": 0.0}]
    outcomes = [{"report_id": "o1", "delivery_id": "d1", "event": "order", "stage": "outcome", "count": None, "_status": "pending"}]
    sec = [{"report_id": "s1", "delivery_id": "d1", "metric": "uninstall_rate", "numerator": 0, "denominator": 0, "_status": "confirmed"}]

    stats = compute_ad_performance(req, "sc1", "ad1", deliveries, outcomes, sec)
    assert stats.ctr.value is None
    assert stats.ctr.status == EvidenceStatus.UNAVAILABLE
    assert stats.cost_per_outcome.value is None
    assert stats.measurement_maturity == EvidenceStatus.PENDING
    assert stats.secondary_guardrail is not None
    assert stats.secondary_guardrail.guardrail_status == GuardrailStatus.UNKNOWN


def test_confidence_intervals_and_small_samples() -> None:
    ci = wilson_interval(5, 100)
    assert ci is not None
    assert 0.01 < ci.lower < 0.05 < ci.upper < 0.12

    p_ci = poisson_rate_ci(10, 1.0)
    assert p_ci is not None
    assert p_ci.lower < 10.0 < p_ci.upper

    # Small sample guardrail should not be classified as SUPPORTED
    g = evaluate_guardrail("uninstall_rate", 0, 5, EvidenceStatus.CONFIRMED, "<=", 10.0, min_sample_size=10)
    assert g.guardrail_status == GuardrailStatus.UNKNOWN

    # Clear violation
    g_bad = evaluate_guardrail("uninstall_rate", 15, 100, EvidenceStatus.CONFIRMED, "<=", 10.0, min_sample_size=10)
    assert g_bad.guardrail_status == GuardrailStatus.VIOLATED

    # Pending must be UNKNOWN, never VIOLATED
    g_pend = evaluate_guardrail("uninstall_rate", None, None, EvidenceStatus.PENDING, "<=", 10.0)
    assert g_pend.guardrail_status == GuardrailStatus.UNKNOWN


def test_different_client_objectives() -> None:
    deliveries = [{"delivery_id": "d1", "impressions": 1000, "clicks": 100, "spend_usd": 50.0}]
    outcomes = [{"report_id": "o1", "delivery_id": "d1", "event": "order", "stage": "outcome", "count": 10, "_status": "confirmed"}]

    req_max = _make_request(objective="max_confirmed_outcomes")
    s_max = compute_ad_performance(req_max, "sc1", "ad1", deliveries, outcomes, [])
    assert s_max.primary_kpi.name == "confirmed_outcomes"
    assert s_max.primary_kpi.value == pytest.approx(10.0)

    req_net = _make_request(objective="net_value", outcome_value_usd=20.0, incentive_cost_usd=2.0)
    s_net = compute_ad_performance(req_net, "sc1", "ad1", deliveries, outcomes, [])
    assert s_net.primary_kpi.name == "net_value"
    # 10 * (20 - 2) - 50 = 130
    assert s_net.primary_kpi.value == pytest.approx(130.0)
    assert s_net.value_per_dollar is not None
    assert s_net.value_per_dollar.value == pytest.approx(3.6)


def test_ab_testing_verdicts() -> None:
    req = _make_request()
    deliveries_by_id = {
        "d1": {"delivery_id": "d1", "ad_id": "ad1", "impressions": 2000, "clicks": 500, "spend_usd": 100.0},
        "d2": {"delivery_id": "d2", "ad_id": "ad2", "impressions": 2000, "clicks": 500, "spend_usd": 100.0},
    }
    outcomes_by_del = {
        "d1": [{"report_id": "o1", "delivery_id": "d1", "event": "order", "stage": "outcome", "count": 20, "_status": "confirmed"}],
        "d2": [{"report_id": "o2", "delivery_id": "d2", "event": "order", "stage": "outcome", "count": 60, "_status": "confirmed"}],
    }

    # 1. Supported superiority
    ab_sup = [
        {"comparison_id": "c1", "arm_id": "arm_a", "delivery_id": "d1", "assignment_method": "Assigned at random", "changed_element": "hook", "held_fixed": "audience"},
        {"comparison_id": "c1", "arm_id": "arm_b", "delivery_id": "d2", "assignment_method": "Assigned at random", "changed_element": "hook", "held_fixed": "audience"},
    ]
    res_sup = analyze_ab_test("c1", ab_sup, deliveries_by_id, outcomes_by_del, {}, req)
    assert res_sup.verdict == ABTestVerdict.SUPPORTED_SUPERIORITY
    assert res_sup.p_value is not None and res_sup.p_value < 0.05

    # 2. Invalid design (contaminated)
    ab_inv = [
        {"comparison_id": "c2", "arm_id": "arm_a", "delivery_id": "d1", "assignment_method": "Main control delivery.", "changed_element": "hook", "held_fixed": "audience"},
        {"comparison_id": "c2", "arm_id": "arm_b", "delivery_id": "d2", "assignment_method": "automatic audience expansion never used the roster", "changed_element": "hook", "held_fixed": "audience"},
    ]
    res_inv = analyze_ab_test("c2", ab_inv, deliveries_by_id, outcomes_by_del, {}, req)
    assert res_inv.verdict == ABTestVerdict.INVALID_DESIGN

    # 3. Pending measurements
    outcomes_pend = {
        "d1": [{"report_id": "o1", "delivery_id": "d1", "event": "order", "stage": "outcome", "count": 20, "_status": "confirmed"}],
        "d2": [{"report_id": "o2", "delivery_id": "d2", "event": "order", "stage": "outcome", "count": None, "_status": "pending"}],
    }
    res_pend = analyze_ab_test("c1", ab_sup, deliveries_by_id, outcomes_pend, {}, req)
    assert res_pend.verdict == ABTestVerdict.PENDING_MEASUREMENTS

    # 4. Underpowered
    deliveries_small = {
        "d1": {"delivery_id": "d1", "ad_id": "ad1", "impressions": 100, "clicks": 20, "spend_usd": 10.0},
        "d2": {"delivery_id": "d2", "ad_id": "ad2", "impressions": 100, "clicks": 20, "spend_usd": 10.0},
    }
    outcomes_small = {
        "d1": [{"report_id": "o1", "delivery_id": "d1", "event": "order", "stage": "outcome", "count": 2, "_status": "confirmed"}],
        "d2": [{"report_id": "o2", "delivery_id": "d2", "event": "order", "stage": "outcome", "count": 3, "_status": "confirmed"}],
    }
    res_under = analyze_ab_test("c1", ab_sup, deliveries_small, outcomes_small, {}, req)
    assert res_under.verdict == ABTestVerdict.UNDERPOWERED


def test_real_dataset_case_01_and_future_cutoff() -> None:
    reqs = load_marketing_requests(DATASET_DIR / "sample_marketing_requests.csv")
    case_01 = next(r for r in reqs if r.case_id == "case_01")
    engine = StatisticalEngine(DATASET_DIR)

    report = engine.evaluate_request(case_01)
    assert report.case_id == "case_01"
    assert len(report.ad_stats) > 0
    assert len(report.ab_tests) > 0
    assert len(report.evidence_refs) > 0

    # Future-data exclusion check
    early_req = case_01.model_copy(update={"as_of": "2000-01-01"})
    early_report = engine.evaluate_request(early_req)
    assert len(early_report.ad_stats) == 0
    assert len(early_report.ab_tests) == 0
