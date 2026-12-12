"""Phase 5 Selective Multimodal Inspection package."""

from .extractor import MediaExtractionError, extract_jpg_frame, extract_mp4_keyframes
from .inspector import SelectiveMediaInspector
from .models import (
    CreativeActionType,
    KeyframeSpec,
    MediaInspectionResult,
    VLMObservation,
)
from .trigger import evaluate_inspection_trigger
from .vlm_client import BaseVLMClient, OpenAIVLMClient

__all__ = [
    "BaseVLMClient",
    "CreativeActionType",
    "KeyframeSpec",
    "MediaExtractionError",
    "MediaInspectionResult",
    "OpenAIVLMClient",
    "SelectiveMediaInspector",
    "VLMObservation",
    "evaluate_inspection_trigger",
    "extract_jpg_frame",
    "extract_mp4_keyframes",
]
