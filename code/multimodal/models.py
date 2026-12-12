"""Pydantic models for Phase 5 Selective Multimodal Inspection."""

from __future__ import annotations

from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field

from agent.models import CreativeRecommendation


class CreativeActionType(str, Enum):
    """Classification of creative inspection outcome."""

    CREATIVE_EDIT = "creative_edit"
    CREATIVE_OVERHAUL = "creative_overhaul"
    NO_RECOMMENDATION = "no_recommendation"
    INSUFFICIENT_VISUAL_EVIDENCE = "insufficient_visual_evidence"


class KeyframeSpec(BaseModel):
    """Extracted image or video keyframe encoded as base64 JPEG."""

    label: str  # "image", "hook", "body", "dropoff", "cta"
    timestamp_ms: Optional[int] = None
    image_b64: str
    mime_type: str = "image/jpeg"


class VLMObservation(BaseModel):
    """Structured VLM creative inspection output."""

    opening_clarity: str
    visual_relevance: str
    cta_visibility: str
    misleading_claims: Optional[str] = None
    offer_mismatch: Optional[str] = None
    action_type: CreativeActionType
    element: str
    proposed_change: str
    reference: Optional[str] = None


class MediaInspectionResult(BaseModel):
    """End-to-end result of selective multimodal inspection for one ad."""

    ad_id: str
    media_path: Optional[str] = None
    triggered: bool
    trigger_reasons: list[str] = Field(default_factory=list)
    keyframes_extracted: int = 0
    vlm_observation: Optional[VLMObservation] = None
    creative_recommendation: Optional[CreativeRecommendation] = None
    status: str  # "inspected", "skipped", "insufficient_visual_evidence"
    error: Optional[str] = None
