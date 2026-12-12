"""Selective multimodal creative inspector combining metrics, frames, and VLM."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from agent.llm_client import LLMClientError
from agent.models import CreativeRecommendation
from stats_engine.models import AdPerformanceStats
from .extractor import MediaExtractionError, extract_jpg_frame, extract_mp4_keyframes
from .models import (
    CreativeActionType,
    KeyframeSpec,
    MediaInspectionResult,
)
from .trigger import evaluate_inspection_trigger
from .vlm_client import BaseVLMClient


class SelectiveMediaInspector:
    """Conditionally inspects JPG/MP4 ad creatives when performance anomalies trigger."""

    def __init__(
        self,
        dataset_dir: str | Path,
        vlm_client: Optional[BaseVLMClient] = None,
    ) -> None:
        self.dataset_dir = Path(dataset_dir)
        self.vlm_client = vlm_client

    def inspect_ad(
        self,
        ad_record: dict[str, Any],
        ad_stats: AdPerformanceStats,
        video_segments: list[dict[str, Any]],
        force: bool = False,
    ) -> MediaInspectionResult:
        ad_id = ad_record["ad_id"]
        rel_media = ad_record.get("media_path")

        triggered, reasons, dropoff_ms = evaluate_inspection_trigger(ad_stats, video_segments)
        if not triggered and not force:
            return MediaInspectionResult(
                ad_id=ad_id,
                media_path=rel_media,
                triggered=False,
                trigger_reasons=[],
                status="skipped",
            )

        if not rel_media:
            return MediaInspectionResult(
                ad_id=ad_id,
                media_path=None,
                triggered=True,
                trigger_reasons=reasons,
                status="insufficient_visual_evidence",
                error="No media_path recorded in ads.sqlite.",
            )

        full_path = self.dataset_dir / rel_media
        ext = full_path.suffix.lower()
        keyframes: list[KeyframeSpec] = []
        try:
            if ext in (".jpg", ".jpeg", ".png"):
                keyframes = [extract_jpg_frame(full_path)]
            elif ext in (".mp4", ".mov", ".avi"):
                keyframes = extract_mp4_keyframes(full_path, dropoff_ms=dropoff_ms)
            else:
                raise MediaExtractionError(f"Unsupported media extension: {ext}")
        except MediaExtractionError as exc:
            return MediaInspectionResult(
                ad_id=ad_id,
                media_path=rel_media,
                triggered=True,
                trigger_reasons=reasons,
                keyframes_extracted=0,
                status="insufficient_visual_evidence",
                error=str(exc),
            )

        if self.vlm_client is None:
            return MediaInspectionResult(
                ad_id=ad_id,
                media_path=rel_media,
                triggered=True,
                trigger_reasons=reasons,
                keyframes_extracted=len(keyframes),
                status="insufficient_visual_evidence",
                error="No VLM client configured.",
            )

        stats_summary = (
            f"CTR={ad_stats.ctr.value}, conv_rate={ad_stats.conversion_rate.value}, "
            f"CPO={ad_stats.cost_per_outcome.value}, triggers={reasons}"
        )
        try:
            obs, _ = self.vlm_client.inspect_frames(
                ad_copy=ad_record.get("ad_copy") or "",
                cta=ad_record.get("cta") or "",
                keyframes=keyframes,
                stats_summary=stats_summary,
            )
        except LLMClientError as exc:
            return MediaInspectionResult(
                ad_id=ad_id,
                media_path=rel_media,
                triggered=True,
                trigger_reasons=reasons,
                keyframes_extracted=len(keyframes),
                status="insufficient_visual_evidence",
                error=str(exc),
            )

        rec: Optional[CreativeRecommendation] = None
        if obs.action_type in (
            CreativeActionType.CREATIVE_EDIT,
            CreativeActionType.CREATIVE_OVERHAUL,
        ):
            rec = CreativeRecommendation(
                ad_variant_id=ad_id,
                element=obs.element,
                proposed_change=obs.proposed_change,
                reference=obs.reference,
            )

        return MediaInspectionResult(
            ad_id=ad_id,
            media_path=rel_media,
            triggered=True,
            trigger_reasons=reasons,
            keyframes_extracted=len(keyframes),
            vlm_observation=obs,
            creative_recommendation=rec,
            status="inspected",
        )
