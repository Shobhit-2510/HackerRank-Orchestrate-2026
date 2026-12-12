"""Conditional trigger logic for selective multimodal inspection."""

from __future__ import annotations

from typing import Any

from stats_engine.models import AdPerformanceStats, GuardrailStatus


def evaluate_inspection_trigger(
    ad_stats: AdPerformanceStats,
    video_segments: list[dict[str, Any]],
    ctr_threshold: float = 0.025,
    conv_threshold: float = 0.02,
    dropoff_threshold: float = 0.40,
) -> tuple[bool, list[str], list[int]]:
    """Decide whether to trigger VLM inspection based on measured anomalies."""
    reasons: list[str] = []
    dropoff_timestamps_ms: list[int] = []

    ctr_val = ad_stats.ctr.value
    conv_val = ad_stats.conversion_rate.value

    if ctr_val is not None and ctr_val >= ctr_threshold:
        if conv_val is not None and conv_val <= conv_threshold:
            reasons.append(
                f"high_ctr_low_conversion (CTR={ctr_val:.3f}, conv={conv_val:.3f})"
            )
        if (
            ad_stats.secondary_guardrail is not None
            and ad_stats.secondary_guardrail.guardrail_status == GuardrailStatus.VIOLATED
        ):
            reasons.append(
                f"high_ctr_guardrail_violated (CTR={ctr_val:.3f}, guardrail={ad_stats.secondary_guardrail.name})"
            )

    for seg in video_segments:
        start_pb = seg.get("playbacks_at_start") or 0
        end_pb = seg.get("playbacks_at_end") or 0
        if start_pb > 0:
            drop_rate = (start_pb - end_pb) / start_pb
            if drop_rate >= dropoff_threshold:
                reasons.append(
                    f"video_dropoff_anomaly ({drop_rate:.1%} drop at {seg.get('segment_start_ms')}ms-{seg.get('segment_end_ms')}ms)"
                )
                if seg.get("segment_start_ms") is not None:
                    dropoff_timestamps_ms.append(int(seg["segment_start_ms"]))

    return (len(reasons) > 0), reasons, sorted(set(dropoff_timestamps_ms))
