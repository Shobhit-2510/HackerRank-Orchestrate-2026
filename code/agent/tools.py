"""Logged agent tools wrapping Phase 1 DataEngine and Phase 2 StatisticalEngine."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Optional

from data_engine import DataEngine, MarketingRequest, load_campaign_briefs
from stats_engine import CaseStatisticalReport, StatisticalEngine
from .models import ToolCallLog


class AgentToolkit:
    """Deterministic toolset with call logging for the CampaignAgent."""

    def __init__(self, dataset_dir: str | Path) -> None:
        self.dataset_dir = Path(dataset_dir)
        self.data_engine = DataEngine(self.dataset_dir)
        self.stats_engine = StatisticalEngine(self.dataset_dir)
        self._briefs_cache = load_campaign_briefs(self.dataset_dir / "campaign_briefs")

    def _log(
        self,
        logs: list[ToolCallLog],
        name: str,
        args: dict[str, Any],
        summary: str,
        t0: float,
    ) -> None:
        logs.append(
            ToolCallLog(
                tool_name=name,
                args=args,
                result_summary=summary,
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )
        )

    def get_campaign_brief(self, campaign_id: str, logs: list[ToolCallLog]) -> Optional[dict[str, Any]]:
        t0 = time.perf_counter()
        brief = self._briefs_cache.get(campaign_id)
        if brief is None:
            self._log(logs, "get_campaign_brief", {"campaign_id": campaign_id}, "not found", t0)
            return None
        data = brief.model_dump()
        self._log(logs, "get_campaign_brief", {"campaign_id": campaign_id}, f"loaded {brief.title}", t0)
        return data

    def get_scopes(
        self, case_id: str, logs: list[ToolCallLog], eligible_only: Optional[bool] = None
    ) -> list[dict[str, Any]]:
        t0 = time.perf_counter()
        res = self.data_engine.get_case_scopes(case_id, eligible_only=eligible_only)
        self._log(
            logs,
            "get_scopes",
            {"case_id": case_id, "eligible_only": eligible_only},
            f"{len(res.records)} scope(s)",
            t0,
        )
        return res.records

    def get_statistical_results(
        self, request: MarketingRequest, logs: list[ToolCallLog]
    ) -> CaseStatisticalReport:
        t0 = time.perf_counter()
        report = self.stats_engine.evaluate_request(request)
        self._log(
            logs,
            "get_statistical_results",
            {"case_id": request.case_id, "as_of": request.as_of},
            f"{len(report.ad_stats)} ad_stats, {len(report.ab_tests)} ab_tests",
            t0,
        )
        return report

    def get_creative_metadata(
        self,
        campaign_id: str,
        logs: list[ToolCallLog],
        ad_ids: Optional[list[str]] = None,
    ) -> list[dict[str, Any]]:
        t0 = time.perf_counter()
        res = self.data_engine.get_ads(campaign_id=campaign_id, ad_ids=ad_ids)
        self._log(
            logs,
            "get_creative_metadata",
            {"campaign_id": campaign_id, "ad_ids": ad_ids},
            f"{len(res.records)} creative(s)",
            t0,
        )
        return res.records

    def get_video_segments(
        self, delivery_ids: list[str], as_of: str, logs: list[ToolCallLog]
    ) -> list[dict[str, Any]]:
        t0 = time.perf_counter()
        res = self.data_engine.get_video_segment_metrics(delivery_ids, as_of=as_of)
        self._log(
            logs,
            "get_video_segments",
            {"delivery_count": len(delivery_ids), "as_of": as_of},
            f"{len(res.records)} segment(s)",
            t0,
        )
        return res.records

    def get_ad_limits(
        self, scope_ids: list[str], as_of: str, logs: list[ToolCallLog]
    ) -> list[dict[str, Any]]:
        t0 = time.perf_counter()
        res = self.data_engine.get_ad_limits(scope_ids, as_of=as_of)
        self._log(
            logs,
            "get_ad_limits",
            {"scope_count": len(scope_ids), "as_of": as_of},
            f"{len(res.records)} limit(s)",
            t0,
        )
        return res.records
