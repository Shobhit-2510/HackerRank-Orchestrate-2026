"""BudgetOptimizer orchestrator connecting Phase 1 & Phase 2 to the LP solver."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from data_engine import DataEngine, EvidenceStatus, MarketingRequest
from stats_engine import GuardrailStatus, StatisticalEngine
from .models import (
    AdCandidate,
    EvidenceState,
    OptimizationInput,
    OptimizationResult,
    ScopeConstraint,
)
from .solver import solve_budget_lp


class BudgetOptimizer:
    """Builds constrained optimization problems from DataEngine + StatisticalEngine."""

    def __init__(self, dataset_dir: str | Path, min_sample_size: int = 20) -> None:
        self.data_engine = DataEngine(dataset_dir)
        self.stats_engine = StatisticalEngine(dataset_dir, min_sample_size=min_sample_size)

    def _marginal_kpi_per_usd(
        self, request: MarketingRequest, outcomes: Optional[int], spend_usd: float
    ) -> Optional[float]:
        if outcomes is None or spend_usd <= 0 or outcomes <= 0:
            return None
        if request.objective == "net_value" and request.outcome_value_usd is not None:
            margin = request.outcome_value_usd - (request.incentive_cost_usd or 0.0)
            net = outcomes * margin - spend_usd
            return net / spend_usd if net > 0 else 0.0
        # cost_per_outcome or max_confirmed_outcomes -> outcomes per dollar
        return outcomes / spend_usd

    def build_input(self, request: MarketingRequest) -> OptimizationInput:
        """Construct OptimizationInput deterministically from DataEngine and StatisticalEngine."""
        scopes_res = self.data_engine.get_case_scopes(request.case_id)
        scope_ids = [s["scope_id"] for s in scopes_res.records]
        scopes = [
            ScopeConstraint(
                scope_id=s["scope_id"],
                eligible=bool(s["eligible"]),
                max_spend_usd=s.get("max_spend_usd"),
            )
            for s in scopes_res.records
        ]
        scope_map = {s.scope_id: s for s in scopes}

        limits_res = self.data_engine.get_ad_limits(scope_ids, as_of=request.as_of)
        limits_by_pair: dict[tuple[str, str], dict] = {}
        for lim in limits_res.records:
            limits_by_pair[(lim["ad_id"], lim["scope_id"])] = lim

        stats_report = self.stats_engine.evaluate_request(request)
        candidates: list[AdCandidate] = []

        for st in stats_report.ad_stats:
            scope = scope_map.get(st.scope_id)
            lim = limits_by_pair.get((st.ad_id, st.scope_id), {})
            ad_max = lim.get("max_spend_usd")
            rem_cap = lim.get("remaining_capacity")

            marginal = self._marginal_kpi_per_usd(request, st.outcomes, st.spend_usd)

            if scope is None or not scope.eligible:
                state = EvidenceState.VIOLATED
                reason = "Scope is ineligible."
            elif st.secondary_guardrail and st.secondary_guardrail.guardrail_status == GuardrailStatus.VIOLATED:
                state = EvidenceState.VIOLATED
                reason = f"Secondary guardrail {st.secondary_guardrail.name} violated."
            elif ad_max is not None and ad_max <= 0:
                state = EvidenceState.VIOLATED
                reason = lim.get("reason") or "Ad limit max_spend_usd is 0."
            elif rem_cap is not None and rem_cap <= 0:
                state = EvidenceState.VIOLATED
                reason = lim.get("reason") or "Remaining capacity is 0."
            elif st.measurement_maturity != EvidenceStatus.CONFIRMED or marginal is None or marginal <= 0:
                state = EvidenceState.UNKNOWN
                reason = "Immature, missing, or zero-outcome primary evidence."
            elif st.secondary_guardrail and st.secondary_guardrail.guardrail_status == GuardrailStatus.UNKNOWN:
                state = EvidenceState.UNKNOWN
                reason = f"Secondary guardrail {st.secondary_guardrail.name} is unknown/pending."
            else:
                state = EvidenceState.SUPPORTED
                reason = None

            candidates.append(
                AdCandidate(
                    ad_id=st.ad_id,
                    scope_id=st.scope_id,
                    evidence_state=state,
                    marginal_kpi_per_usd=marginal,
                    ad_max_spend_usd=ad_max,
                    remaining_capacity=rem_cap,
                    cost_per_outcome=st.cost_per_outcome.value,
                    exclusion_reason=reason,
                    evidence_refs=st.evidence_refs,
                )
            )

        return OptimizationInput(
            case_id=request.case_id,
            budget_usd=request.budget_usd,
            objective=request.objective,
            candidates=candidates,
            scopes=scopes,
        )

    def optimize_request(self, request: MarketingRequest) -> OptimizationResult:
        """Build optimization input and solve via LP."""
        opt_input = self.build_input(request)
        return solve_budget_lp(opt_input)
