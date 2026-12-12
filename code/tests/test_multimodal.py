"""Phase 5 unit tests for Selective Multimodal Inspection."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CODE_DIR = REPO_ROOT / "code"
DATASET_DIR = REPO_ROOT / "dataset"

if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from agent.models import CreativeRecommendation, LLMConfig, LLMUsage  # noqa: E402
from data_engine import EvidenceStatus  # noqa: E402
from multimodal import (  # noqa: E402
    BaseVLMClient,
    CreativeActionType,
    KeyframeSpec,
    OpenAIVLMClient,
    SelectiveMediaInspector,
    VLMObservation,
    evaluate_inspection_trigger,
    extract_jpg_frame,
)
from stats_engine.models import (  # noqa: E402
    AdPerformanceStats,
    GuardrailStatus,
    MetricResult,
    SecondaryGuardrailResult,
)


def _make_stats(ctr: float = 0.05, conv: float = 0.01, violated: bool = False) -> AdPerformanceStats:
    return AdPerformanceStats(
        ad_id="ad_28",
        scope_id="sc_1",
        ctr=MetricResult(name="ctr", value=ctr, unit="ratio", status=EvidenceStatus.CONFIRMED),
        conversion_rate=MetricResult(name="conversion_rate", value=conv, unit="ratio", status=EvidenceStatus.CONFIRMED),
        cost_per_outcome=MetricResult(name="cost_per_outcome", value=12.0, unit="USD", status=EvidenceStatus.CONFIRMED),
        primary_kpi=MetricResult(name="cost_per_outcome", value=12.0, unit="USD", status=EvidenceStatus.CONFIRMED),
        secondary_guardrail=SecondaryGuardrailResult(
            name="uninstall_rate",
            value_pct=15.0 if violated else 4.0,
            guardrail_status=GuardrailStatus.VIOLATED if violated else GuardrailStatus.SUPPORTED,
        ),
    )


def test_conditional_triggering_and_video_dropoff_selection() -> None:
    # Normal stats, no dropoff -> not triggered
    normal = _make_stats(ctr=0.015, conv=0.05, violated=False)
    trig, reasons, drops = evaluate_inspection_trigger(normal, [])
    assert not trig
    assert reasons == []
    assert drops == []

    # High CTR + low conversion + video dropoff -> triggered with timestamp
    anom = _make_stats(ctr=0.05, conv=0.01, violated=False)
    segs = [{"segment_start_ms": 6000, "segment_end_ms": 10000, "playbacks_at_start": 1000, "playbacks_at_end": 300}]
    trig2, reasons2, drops2 = evaluate_inspection_trigger(anom, segs)
    assert trig2
    assert len(reasons2) == 2
    assert drops2 == [6000]


def test_real_jpg_extraction_and_missing_media() -> None:
    jpg_path = DATASET_DIR / "media/att/bring-your-phone-still-1448495016928983.jpg"
    kf = extract_jpg_frame(jpg_path)
    assert kf.label == "image"
    assert len(kf.image_b64) > 100

    # Missing media safely returns insufficient_visual_evidence
    inspector = SelectiveMediaInspector(DATASET_DIR)
    res = inspector.inspect_ad(
        {"ad_id": "ad_missing", "media_path": "media/does_not_exist.jpg"},
        _make_stats(ctr=0.05, conv=0.01),
        [],
    )
    assert res.triggered
    assert res.status == "insufficient_visual_evidence"
    assert res.error is not None


def test_mocked_vlm_http_retries_invalid_json_and_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TEST_VLM_KEY", "sk-vlm")
    attempts = {"n": 0}
    valid_obs = json.dumps(
        {
            "opening_clarity": "Clear hook",
            "visual_relevance": "Matches offer",
            "cta_visibility": "Low contrast CTA",
            "misleading_claims": None,
            "offer_mismatch": None,
            "action_type": "creative_edit",
            "element": "CTA button",
            "proposed_change": "Increase CTA contrast at 00:15.",
            "reference": "00:15",
        }
    )

    def handler(req: httpx.Request) -> httpx.Response:
        attempts["n"] += 1
        if attempts["n"] == 1:
            return httpx.Response(200, json={"choices": [{"message": {"content": "bad json"}}]})
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": valid_obs}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 40, "total_tokens": 140},
            },
        )

    cfg = LLMConfig(provider="openai", model="gpt-4o-mini", api_key_env="TEST_VLM_KEY", max_retries=1)
    vlm = OpenAIVLMClient(cfg, transport=httpx.MockTransport(handler), backoff_sec=0.0)
    obs, usage = vlm.inspect_frames("copy", "Learn More", [KeyframeSpec(label="image", image_b64="abc")], "CTR=0.05")
    assert obs.action_type == CreativeActionType.CREATIVE_EDIT
    assert usage.retries == 1

    # API failure handled gracefully by SelectiveMediaInspector
    def fail_handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="VLM down")

    fail_vlm = OpenAIVLMClient(cfg, transport=httpx.MockTransport(fail_handler), backoff_sec=0.0)
    inspector = SelectiveMediaInspector(DATASET_DIR, vlm_client=fail_vlm)
    res = inspector.inspect_ad(
        {"ad_id": "ad_28", "media_path": "media/att/bring-your-phone-still-1448495016928983.jpg"},
        _make_stats(ctr=0.05, conv=0.01),
        [],
    )
    assert res.status == "insufficient_visual_evidence"
    assert res.creative_recommendation is None


def test_mp4_frame_extraction_mocked_and_recommendation_schema(monkeypatch: pytest.MonkeyPatch) -> None:
    import multimodal.inspector as insp_mod

    monkeypatch.setattr(
        insp_mod,
        "extract_mp4_keyframes",
        lambda path, dropoff_ms=None: [
            KeyframeSpec(label="hook", timestamp_ms=0, image_b64="aG9vaw=="),
            KeyframeSpec(label="dropoff", timestamp_ms=6000, image_b64="ZHJvcA=="),
            KeyframeSpec(label="cta", timestamp_ms=14000, image_b64="Y3Rh"),
        ],
    )

    class _MockVLM(BaseVLMClient):
        def inspect_frames(self, ad_copy, cta, keyframes, stats_summary):
            return (
                VLMObservation(
                    opening_clarity="Unclear product",
                    visual_relevance="Generic stock",
                    cta_visibility="Hidden",
                    action_type=CreativeActionType.CREATIVE_OVERHAUL,
                    element="video opening",
                    proposed_change="Lead with product demo at 00:00.",
                    reference="00:00-00:06",
                ),
                LLMUsage(provider="mock", model="vlm-1", total_tokens=50, calls=1),
            )

    inspector = SelectiveMediaInspector(DATASET_DIR, vlm_client=_MockVLM())
    res = inspector.inspect_ad(
        {"ad_id": "ad_52", "media_path": "media/barnes-and-noble/calico-critters-cozy-cottage-1540755104503237.mp4"},
        _make_stats(ctr=0.05, conv=0.01),
        [{"segment_start_ms": 6000, "segment_end_ms": 10000, "playbacks_at_start": 100, "playbacks_at_end": 30}],
    )
    assert res.status == "inspected"
    assert res.keyframes_extracted == 3
    assert isinstance(res.creative_recommendation, CreativeRecommendation)
    assert res.creative_recommendation.ad_variant_id == "ad_52"
    assert res.creative_recommendation.reference == "00:00-00:06"
