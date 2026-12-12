"""Statistical Engine orchestrator reusing Phase 1 DataEngine."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from data_engine import DataEngine, MarketingRequest
from .ab_testing import analyze_ab_test
from .metrics import compute_ad_performance
from .models import ABTestAnalysis, AdPerformanceStats, CaseStatisticalReport


class StatisticalEngine:
    """Evaluates ad performance and A/B tests for a MarketingRequest."""

    def __init__(self, dataset_dir: str | Path, min_sample_size: int = 20) -> None:
        self.data_engine = DataEngine(dataset_dir)
        self.min_sample_size = min_sample_size

    def evaluate_request(self, request: MarketingRequest) -> CaseStatisticalReport:
        """Run deterministic statistical evaluation for a single MarketingRequest."""
        scopes_res = self.data_engine.get_case_scopes(request.case_id)
        scope_ids = [s["scope_id"] for s in scopes_res.records]

        deliveries_res = self.data_engine.get_deliveries(scope_ids, as_of=request.as_of)
        deliveries = deliveries_res.records
        delivery_ids = [d["delivery_id"] for d in deliveries]
        deliveries_by_id = {d["delivery_id"]: d for d in deliveries}

        outcomes_res = self.data_engine.get_outcome_reports(
            delivery_ids, as_of=request.as_of, include_pending=True
        )
        secondary_res = self.data_engine.get_secondary_reports(
            delivery_ids, as_of=request.as_of, include_pending=True
        )
        ab_res = self.data_engine.get_ab_tests(delivery_ids, as_of=request.as_of)

        outcomes_by_delivery: dict[str, list[dict]] = defaultdict(list)
        for o in outcomes_res.records:
            outcomes_by_delivery[o["delivery_id"]].append(o)

        secondary_by_delivery: dict[str, list[dict]] = defaultdict(list)
        for s in secondary_res.records:
            secondary_by_delivery[s["delivery_id"]].append(s)

        # Group deliveries by (ad_id, scope_id)
        grouped_deliveries: dict[tuple[str, str], list[dict]] = defaultdict(list)
        for d in deliveries:
            grouped_deliveries[(d["ad_id"], d["scope_id"])].append(d)

        ad_stats: list[AdPerformanceStats] = []
        all_refs: set[str] = set()
        for (ad_id, scope_id) in sorted(grouped_deliveries.keys()):
            d_list = grouped_deliveries[(ad_id, scope_id)]
            o_list = [o for d in d_list for o in outcomes_by_delivery.get(d["delivery_id"], [])]
            s_list = [s for d in d_list for s in secondary_by_delivery.get(d["delivery_id"], [])]
            stats = compute_ad_performance(
                request=request,
                scope_id=scope_id,
                ad_id=ad_id,
                deliveries=d_list,
                outcome_reports=o_list,
                secondary_reports=s_list,
                min_sample_size=self.min_sample_size,
            )
            ad_stats.append(stats)
            all_refs.update(stats.evidence_refs)

        # Group A/B tests by comparison_id
        ab_by_comp: dict[str, list[dict]] = defaultdict(list)
        for row in ab_res.records:
            ab_by_comp[row["comparison_id"]].append(row)

        ab_analyses: list[ABTestAnalysis] = []
        for comp_id in sorted(ab_by_comp.keys()):
            analysis = analyze_ab_test(
                comparison_id=comp_id,
                ab_rows=ab_by_comp[comp_id],
                deliveries_by_id=deliveries_by_id,
                outcomes_by_delivery=outcomes_by_delivery,
                secondary_by_delivery=secondary_by_delivery,
                request=request,
            )
            ab_analyses.append(analysis)
            all_refs.update(analysis.evidence_refs)

        return CaseStatisticalReport(
            case_id=request.case_id,
            campaign_id=request.campaign_id,
            as_of=request.as_of,
            objective=request.objective,
            ad_stats=ad_stats,
            ab_tests=ab_analyses,
            evidence_refs=sorted(all_refs),
        )
