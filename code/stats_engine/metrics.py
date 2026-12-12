"""Deterministic metric, confidence interval, and guardrail calculations."""

from __future__ import annotations

import math
from typing import Any, Optional

from statsmodels.stats.proportion import proportion_confint

from data_engine.models import EvidenceStatus, MarketingRequest
from .models import (
    AdPerformanceStats,
    ConfidenceInterval,
    GuardrailStatus,
    MetricResult,
    SecondaryGuardrailResult,
)


def wilson_interval(
    successes: int, trials: int, alpha: float = 0.05
) -> Optional[ConfidenceInterval]:
    """Compute Wilson score confidence interval for a binomial proportion."""
    if trials <= 0 or successes < 0 or successes > trials:
        return None
    low, high = proportion_confint(successes, trials, alpha=alpha, method="wilson")
    return ConfidenceInterval(
        lower=round(float(low), 6),
        upper=round(float(high), 6),
        level=1.0 - alpha,
        method="wilson",
    )


def poisson_rate_ci(
    count: int, exposure: float, alpha: float = 0.05
) -> Optional[ConfidenceInterval]:
    """Approximate 95% CI for rate = count / exposure using Byar's / normal log approximation."""
    if exposure <= 0 or count < 0:
        return None
    if count == 0:
        upper = -math.log(alpha / 2.0) / exposure
        return ConfidenceInterval(
            lower=0.0, upper=round(upper, 6), level=1.0 - alpha, method="exact_zero_poisson"
        )
    z = 1.959963984540054  # normal 97.5th percentile
    se_log = 1.0 / math.sqrt(count)
    rate = count / exposure
    low = rate * math.exp(-z * se_log)
    high = rate * math.exp(z * se_log)
    return ConfidenceInterval(
        lower=round(low, 6), upper=round(high, 6), level=1.0 - alpha, method="log_poisson"
    )


def evaluate_guardrail(
    metric_name: str,
    numerator: Optional[int],
    denominator: Optional[int],
    status: EvidenceStatus,
    operator: Optional[str],
    limit_pct: Optional[float],
    window_days: Optional[int] = None,
    min_sample_size: int = 10,
) -> SecondaryGuardrailResult:
    """Evaluate secondary guardrail without treating pending/missing data as violated."""
    if (
        status in (EvidenceStatus.PENDING, EvidenceStatus.UNAVAILABLE, EvidenceStatus.PARTIAL_WINDOW)
        or numerator is None
        or denominator is None
        or denominator <= 0
    ):
        return SecondaryGuardrailResult(
            name=metric_name,
            value_pct=None,
            numerator=numerator,
            denominator=denominator,
            status=status,
            guardrail_status=GuardrailStatus.UNKNOWN,
            operator=operator,
            limit_pct=limit_pct,
            ci=None,
            window_days=window_days,
        )

    rate = numerator / denominator
    value_pct = round(rate * 100.0, 4)
    ci_raw = wilson_interval(numerator, denominator)
    ci_pct = (
        ConfidenceInterval(
            lower=round(ci_raw.lower * 100.0, 4),
            upper=round(ci_raw.upper * 100.0, 4),
            level=ci_raw.level,
            method="wilson_pct",
        )
        if ci_raw
        else None
    )

    guardrail_status = GuardrailStatus.UNKNOWN
    if operator and limit_pct is not None:
        if operator == "<=":
            passes = value_pct <= limit_pct
        elif operator == ">=":
            passes = value_pct >= limit_pct
        else:
            passes = False

        if denominator < min_sample_size and passes:
            # Small sample cannot reliably confirm compliance, though clear breach is still noted
            guardrail_status = GuardrailStatus.UNKNOWN
        else:
            guardrail_status = GuardrailStatus.SUPPORTED if passes else GuardrailStatus.VIOLATED

    return SecondaryGuardrailResult(
        name=metric_name,
        value_pct=value_pct,
        numerator=numerator,
        denominator=denominator,
        status=status,
        guardrail_status=guardrail_status,
        operator=operator,
        limit_pct=limit_pct,
        ci=ci_pct,
        window_days=window_days,
    )


def _aggregate_status(statuses: list[EvidenceStatus]) -> EvidenceStatus:
    if not statuses:
        return EvidenceStatus.UNAVAILABLE
    if all(s == EvidenceStatus.CONFIRMED for s in statuses):
        return EvidenceStatus.CONFIRMED
    if any(s == EvidenceStatus.PENDING for s in statuses):
        return EvidenceStatus.PENDING
    if any(s == EvidenceStatus.PARTIAL_WINDOW for s in statuses):
        return EvidenceStatus.PARTIAL_WINDOW
    return EvidenceStatus.UNAVAILABLE


def compute_ad_performance(
    request: MarketingRequest,
    scope_id: str,
    ad_id: str,
    deliveries: list[dict[str, Any]],
    outcome_reports: list[dict[str, Any]],
    secondary_reports: list[dict[str, Any]],
    min_sample_size: int = 20,
) -> AdPerformanceStats:
    """Compute all performance metrics, CIs, and primary/secondary KPIs for (ad_id, scope_id)."""
    delivery_ids = [d["delivery_id"] for d in deliveries]
    impressions = sum(int(d.get("impressions") or 0) for d in deliveries)
    clicks = sum(int(d.get("clicks") or 0) for d in deliveries)
    spend_usd = round(sum(float(d.get("spend_usd") or 0.0) for d in deliveries), 4)
    evidence_refs: list[str] = list(delivery_ids)
    limitations: list[str] = []

    # CTR
    ctr_val = round(clicks / impressions, 6) if impressions > 0 else None
    ctr_metric = MetricResult(
        name="ctr",
        value=ctr_val,
        unit="ratio",
        numerator=clicks,
        denominator=impressions,
        status=EvidenceStatus.CONFIRMED if impressions > 0 else EvidenceStatus.UNAVAILABLE,
        ci=wilson_interval(clicks, impressions) if impressions > 0 else None,
        sample_size=impressions,
    )

    # Filter outcome_reports matching success_event and stage == 'outcome' (fallback to any matching event)
    matching_outcomes = [
        r for r in outcome_reports if r.get("event") == request.success_event and r.get("stage") == "outcome"
    ]
    if not matching_outcomes:
        matching_outcomes = [r for r in outcome_reports if r.get("event") == request.success_event]

    outcome_statuses = [EvidenceStatus(r.get("_status", "unavailable")) for r in matching_outcomes]
    outcome_status = _aggregate_status(outcome_statuses)
    evidence_refs.extend(r["report_id"] for r in matching_outcomes)

    if outcome_status == EvidenceStatus.CONFIRMED:
        outcomes: Optional[int] = sum(int(r["count"]) for r in matching_outcomes if r.get("count") is not None)
    else:
        outcomes = None
        if outcome_status == EvidenceStatus.PENDING:
            limitations.append("Outcome report(s) are pending settlement at as_of.")
        else:
            limitations.append("Outcome report(s) are unavailable at as_of.")

    # Conversion rate (outcomes / clicks)
    conv_denom = clicks if clicks > 0 else impressions
    conv_val = (
        round(outcomes / conv_denom, 6)
        if (outcomes is not None and conv_denom > 0 and outcomes <= conv_denom)
        else None
    )
    conv_metric = MetricResult(
        name="conversion_rate",
        value=conv_val,
        unit="ratio",
        numerator=outcomes,
        denominator=conv_denom if conv_denom > 0 else None,
        status=outcome_status if conv_denom > 0 else EvidenceStatus.UNAVAILABLE,
        ci=wilson_interval(outcomes, conv_denom) if (outcomes is not None and conv_denom > 0 and outcomes <= conv_denom) else None,
        sample_size=conv_denom,
    )

    # Cost per outcome
    cpo_val = (
        round(spend_usd / outcomes, 4)
        if (outcomes is not None and outcomes > 0)
        else None
    )
    cpo_status = (
        outcome_status
        if (outcomes is not None and outcomes > 0)
        else (EvidenceStatus.UNAVAILABLE if outcome_status == EvidenceStatus.CONFIRMED else outcome_status)
    )
    if outcomes == 0 and outcome_status == EvidenceStatus.CONFIRMED:
        limitations.append("Zero confirmed outcomes; cost_per_outcome is undefined.")

    cpo_metric = MetricResult(
        name="cost_per_outcome",
        value=cpo_val,
        unit="USD",
        numerator=spend_usd,
        denominator=outcomes,
        status=cpo_status,
        ci=None,
        sample_size=outcomes or 0,
    )

    # Net value / Value per dollar spent
    net_val: Optional[float] = None
    vpd_metric: Optional[MetricResult] = None
    if request.outcome_value_usd is not None and outcomes is not None:
        unit_margin = request.outcome_value_usd - (request.incentive_cost_usd or 0.0)
        gross_val = outcomes * unit_margin
        net_val = round(gross_val - spend_usd, 4)
        vpd_val = round(gross_val / spend_usd, 4) if spend_usd > 0 else None
        vpd_metric = MetricResult(
            name="value_per_dollar_spent",
            value=vpd_val,
            unit="ratio",
            numerator=round(gross_val, 4),
            denominator=spend_usd if spend_usd > 0 else None,
            status=outcome_status if spend_usd > 0 else EvidenceStatus.UNAVAILABLE,
            ci=None,
            sample_size=outcomes,
        )

    # Primary KPI selection based on request.objective
    if request.objective == "cost_per_outcome":
        primary_kpi = cpo_metric
    elif request.objective == "max_confirmed_outcomes":
        primary_kpi = MetricResult(
            name="confirmed_outcomes",
            value=float(outcomes) if outcomes is not None else None,
            unit="count",
            numerator=outcomes,
            denominator=1,
            status=outcome_status,
            ci=poisson_rate_ci(outcomes, 1.0) if outcomes is not None else None,
            sample_size=outcomes or 0,
        )
    elif request.objective == "net_value":
        primary_kpi = MetricResult(
            name="net_value",
            value=net_val,
            unit="USD",
            numerator=net_val,
            denominator=1,
            status=outcome_status,
            ci=None,
            sample_size=outcomes or 0,
        )
    else:
        primary_kpi = cpo_metric

    # Secondary guardrail
    sec_guardrail: Optional[SecondaryGuardrailResult] = None
    if request.secondary_metric:
        matching_sec = [r for r in secondary_reports if r.get("metric") == request.secondary_metric]
        evidence_refs.extend(r["report_id"] for r in matching_sec)
        sec_statuses = [EvidenceStatus(r.get("_status", "unavailable")) for r in matching_sec]
        sec_status = _aggregate_status(sec_statuses)
        if matching_sec and sec_status == EvidenceStatus.CONFIRMED:
            sec_num = sum(int(r["numerator"]) for r in matching_sec if r.get("numerator") is not None)
            sec_den = sum(int(r["denominator"]) for r in matching_sec if r.get("denominator") is not None)
            win = matching_sec[0].get("window_days")
        else:
            sec_num = None
            sec_den = None
            win = matching_sec[0].get("window_days") if matching_sec else None
            if sec_status == EvidenceStatus.PENDING:
                limitations.append("Secondary metric report(s) are pending settlement at as_of.")
            elif not matching_sec:
                limitations.append("No secondary metric reports found at as_of.")

        sec_guardrail = evaluate_guardrail(
            metric_name=request.secondary_metric,
            numerator=sec_num,
            denominator=sec_den,
            status=sec_status,
            operator=request.secondary_operator,
            limit_pct=request.secondary_limit_pct,
            window_days=win,
            min_sample_size=min_sample_size,
        )
        if sec_den is not None and 0 < sec_den < min_sample_size:
            limitations.append(
                f"Small secondary sample size (n={sec_den} < {min_sample_size})."
            )

    if 0 < clicks < min_sample_size:
        limitations.append(f"Small click sample size (n={clicks} < {min_sample_size}).")

    return AdPerformanceStats(
        ad_id=ad_id,
        scope_id=scope_id,
        delivery_ids=delivery_ids,
        impressions=impressions,
        clicks=clicks,
        spend_usd=spend_usd,
        outcomes=outcomes,
        ctr=ctr_metric,
        conversion_rate=conv_metric,
        cost_per_outcome=cpo_metric,
        net_value_usd=net_val,
        value_per_dollar=vpd_metric,
        primary_kpi=primary_kpi,
        secondary_guardrail=sec_guardrail,
        measurement_maturity=outcome_status,
        evidence_refs=sorted(set(evidence_refs)),
        limitations=limitations,
    )
