"""Causal A/B test validation, hypothesis testing, and power analysis."""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Any, Optional

from scipy.stats import fisher_exact
from statsmodels.stats.power import NormalIndPower
from statsmodels.stats.proportion import proportions_ztest

from data_engine.models import EvidenceStatus, MarketingRequest
from .metrics import wilson_interval
from .models import ABArmStats, ABTestAnalysis, ABTestVerdict


_INVALID_ASSIGNMENT_PHRASES = (
    "never used the",
    "automatic audience expansion",
    "non-random",
    "not randomized",
    "observational",
    "post-hoc",
    "confounded",
    "contaminated",
)

_VALID_ASSIGNMENT_PHRASES = (
    "at random",
    "randomized",
    "mutually exclusive arms",
    "disjoint subjects",
    "randomization",
)


def check_assignment_validity(assignment_methods: list[str]) -> tuple[bool, str]:
    """Verify whether experimental assignment supports causal inference."""
    combined = " ".join(m.lower() for m in assignment_methods if m)
    for phrase in _INVALID_ASSIGNMENT_PHRASES:
        if phrase in combined:
            return False, f"Invalid/contaminated assignment detected: '{phrase}'."
    if any(phrase in combined for phrase in _VALID_ASSIGNMENT_PHRASES):
        return True, "Randomized / mutually exclusive assignment confirmed."
    return False, "No explicit randomization or mutually exclusive assignment documented."


def _cohens_h(p1: float, p2: float) -> float:
    p1_c = min(max(p1, 0.0), 1.0)
    p2_c = min(max(p2, 0.0), 1.0)
    return 2.0 * math.asin(math.sqrt(p1_c)) - 2.0 * math.asin(math.sqrt(p2_c))


def analyze_ab_test(
    comparison_id: str,
    ab_rows: list[dict[str, Any]],
    deliveries_by_id: dict[str, dict[str, Any]],
    outcomes_by_delivery: dict[str, list[dict[str, Any]]],
    secondary_by_delivery: dict[str, list[dict[str, Any]]],
    request: MarketingRequest,
    alpha: float = 0.05,
    min_power: float = 0.80,
) -> ABTestAnalysis:
    """Analyze a single A/B comparison from ab_tests.sqlite."""
    arms_grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in ab_rows:
        arms_grouped[row["arm_id"]].append(row)

    varied = sorted({r.get("changed_element", "") for r in ab_rows if r.get("changed_element")})
    held_fixed = sorted({r.get("held_fixed", "") for r in ab_rows if r.get("held_fixed")})
    evidence_refs: list[str] = [comparison_id]
    limitations: list[str] = []

    arm_stats_list: list[ABArmStats] = []
    overall_valid = True

    for arm_id in sorted(arms_grouped.keys()):
        rows = arms_grouped[arm_id]
        assignment_texts = [r.get("assignment_method", "") for r in rows]
        is_valid, reason = check_assignment_validity(assignment_texts)
        if not is_valid:
            overall_valid = False
            limitations.append(f"{arm_id}: {reason}")

        dids = [r["delivery_id"] for r in rows]
        evidence_refs.extend(dids)
        arm_deliveries = [deliveries_by_id[d] for d in dids if d in deliveries_by_id]
        ad_ids = sorted({d["ad_id"] for d in arm_deliveries})
        impressions = sum(int(d.get("impressions") or 0) for d in arm_deliveries)
        clicks = sum(int(d.get("clicks") or 0) for d in arm_deliveries)
        spend = round(sum(float(d.get("spend_usd") or 0.0) for d in arm_deliveries), 4)

        # Aggregate outcomes matching request.success_event
        arm_outcomes_rows = []
        for did in dids:
            for o in outcomes_by_delivery.get(did, []):
                if o.get("event") == request.success_event and o.get("stage") == "outcome":
                    arm_outcomes_rows.append(o)
        if not arm_outcomes_rows:
            for did in dids:
                for o in outcomes_by_delivery.get(did, []):
                    if o.get("event") == request.success_event:
                        arm_outcomes_rows.append(o)

        evidence_refs.extend(o["report_id"] for o in arm_outcomes_rows)
        statuses = [EvidenceStatus(o.get("_status", "unavailable")) for o in arm_outcomes_rows]
        if not statuses:
            arm_status = EvidenceStatus.UNAVAILABLE
        elif all(s == EvidenceStatus.CONFIRMED for s in statuses):
            arm_status = EvidenceStatus.CONFIRMED
        elif any(s == EvidenceStatus.PENDING for s in statuses):
            arm_status = EvidenceStatus.PENDING
        else:
            arm_status = EvidenceStatus.UNAVAILABLE

        outcomes: Optional[int] = (
            sum(int(o["count"]) for o in arm_outcomes_rows if o.get("count") is not None)
            if arm_status == EvidenceStatus.CONFIRMED
            else None
        )

        denom = clicks if clicks > 0 else impressions
        rate = (outcomes / denom) if (outcomes is not None and denom > 0 and outcomes <= denom) else None
        ci = wilson_interval(outcomes, denom) if (rate is not None) else None

        primary_val: Optional[float] = None
        if outcomes is not None:
            if request.objective == "cost_per_outcome" and outcomes > 0:
                primary_val = round(spend / outcomes, 4)
            elif request.objective == "max_confirmed_outcomes":
                primary_val = float(outcomes)
            elif request.objective == "net_value" and request.outcome_value_usd is not None:
                margin = request.outcome_value_usd - (request.incentive_cost_usd or 0.0)
                primary_val = round(outcomes * margin - spend, 4)

        # Secondary rate
        sec_num: Optional[int] = None
        sec_den: Optional[int] = None
        sec_rate_pct: Optional[float] = None
        if request.secondary_metric:
            sec_rows = [
                s
                for did in dids
                for s in secondary_by_delivery.get(did, [])
                if s.get("metric") == request.secondary_metric
            ]
            evidence_refs.extend(s["report_id"] for s in sec_rows)
            if sec_rows and all(s.get("_status") == EvidenceStatus.CONFIRMED.value for s in sec_rows):
                sec_num = sum(int(s["numerator"]) for s in sec_rows if s.get("numerator") is not None)
                sec_den = sum(int(s["denominator"]) for s in sec_rows if s.get("denominator") is not None)
                if sec_den > 0:
                    sec_rate_pct = round((sec_num / sec_den) * 100.0, 4)

        arm_stats_list.append(
            ABArmStats(
                arm_id=arm_id,
                delivery_ids=dids,
                ad_ids=ad_ids,
                impressions=impressions,
                clicks=clicks,
                spend_usd=spend,
                outcomes=outcomes,
                outcome_rate=round(rate, 6) if rate is not None else None,
                outcome_rate_ci=ci,
                primary_value=primary_val,
                secondary_rate_pct=sec_rate_pct,
                secondary_numerator=sec_num,
                secondary_denominator=sec_den,
                status=arm_status,
                assignment_valid=is_valid,
                assignment_notes=reason,
            )
        )

    if not overall_valid:
        return ABTestAnalysis(
            comparison_id=comparison_id,
            verdict=ABTestVerdict.INVALID_DESIGN,
            arms=arm_stats_list,
            varied=varied,
            held_fixed=held_fixed,
            limitations=limitations,
            evidence_refs=sorted(set(evidence_refs)),
        )

    if any(a.status != EvidenceStatus.CONFIRMED for a in arm_stats_list) or len(arm_stats_list) < 2:
        limitations.append("One or more arms have pending or unavailable outcome measurements.")
        return ABTestAnalysis(
            comparison_id=comparison_id,
            verdict=ABTestVerdict.PENDING_MEASUREMENTS,
            arms=arm_stats_list,
            varied=varied,
            held_fixed=held_fixed,
            limitations=limitations,
            evidence_refs=sorted(set(evidence_refs)),
        )

    # Compare first two arms
    a0, a1 = arm_stats_list[0], arm_stats_list[1]
    n0 = a0.clicks if a0.clicks > 0 else a0.impressions
    n1 = a1.clicks if a1.clicks > 0 else a1.impressions
    k0 = a0.outcomes or 0
    k1 = a1.outcomes or 0

    if n0 <= 0 or n1 <= 0 or k0 > n0 or k1 > n1:
        limitations.append("Insufficient or invalid denominator for two-arm rate test.")
        return ABTestAnalysis(
            comparison_id=comparison_id,
            verdict=ABTestVerdict.UNDERPOWERED,
            arms=arm_stats_list,
            varied=varied,
            held_fixed=held_fixed,
            limitations=limitations,
            evidence_refs=sorted(set(evidence_refs)),
        )

    if min(k0, n0 - k0, k1, n1 - k1) < 5:
        _, p_val = fisher_exact([[k0, n0 - k0], [k1, n1 - k1]])
    else:
        _, p_val = proportions_ztest([k0, k1], [n0, n1])

    p_val_f = round(float(p_val), 6)
    h = _cohens_h(k0 / n0, k1 / n1)
    power_val: Optional[float] = None
    if abs(h) > 1e-6:
        power_val = round(
            float(NormalIndPower().solve_power(effect_size=abs(h), nobs1=n0, ratio=n1 / n0, alpha=alpha)),
            4,
        )
    else:
        power_val = alpha

    if p_val_f < alpha:
        verdict = ABTestVerdict.SUPPORTED_SUPERIORITY
    elif power_val is not None and power_val < min_power:
        verdict = ABTestVerdict.UNDERPOWERED
        limitations.append(f"Underpowered test (estimated power={power_val:.2f} < {min_power:.2f}).")
    else:
        verdict = ABTestVerdict.NO_ESTABLISHED_DIFFERENCE

    return ABTestAnalysis(
        comparison_id=comparison_id,
        verdict=verdict,
        p_value=p_val_f,
        power=power_val,
        effect_size=round(h, 4),
        arms=arm_stats_list,
        varied=varied,
        held_fixed=held_fixed,
        limitations=limitations,
        evidence_refs=sorted(set(evidence_refs)),
    )
