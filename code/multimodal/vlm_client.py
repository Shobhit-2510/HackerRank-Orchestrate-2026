"""Configurable Vision-Language Model (VLM) clients for creative inspection."""

from __future__ import annotations

import json
import os
import time
from abc import ABC, abstractmethod
from typing import Optional

import httpx
from pydantic import ValidationError

from agent.llm_client import LLMClientError, MissingAPIKeyError, _strip_json_fences
from agent.models import LLMConfig, LLMUsage
from .models import KeyframeSpec, VLMObservation


_VLM_SYSTEM_PROMPT = """You are a senior creative strategist inspecting ad visuals alongside measured metrics.
STRICT RULES:
1. Only describe visual elements actually visible in the provided frame(s).
2. Never invent CTR, conversion rates, or drop-off percentages.
3. Return valid JSON matching VLMObservation:
   opening_clarity, visual_relevance, cta_visibility, misleading_claims, offer_mismatch,
   action_type (creative_edit | creative_overhaul | no_recommendation | insufficient_visual_evidence),
   element, proposed_change, reference."""


GEMINI_OPENAI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"


class BaseVLMClient(ABC):
    """Abstract base class for VLM creative inspection."""

    @abstractmethod
    def inspect_frames(
        self,
        ad_copy: str,
        cta: str,
        keyframes: list[KeyframeSpec],
        stats_summary: str,
    ) -> tuple[VLMObservation, LLMUsage]:
        """Inspect keyframes and return structured VLMObservation + token usage."""


class OpenAIVLMClient(BaseVLMClient):
    """OpenAI-compatible Vision API client."""

    def __init__(
        self,
        config: LLMConfig,
        transport: Optional[httpx.BaseTransport] = None,
        backoff_sec: float = 0.2,
    ) -> None:
        self.config = config
        self.transport = transport
        self.backoff_sec = backoff_sec

    def inspect_frames(
        self,
        ad_copy: str,
        cta: str,
        keyframes: list[KeyframeSpec],
        stats_summary: str,
    ) -> tuple[VLMObservation, LLMUsage]:
        api_key = os.environ.get(self.config.api_key_env, "").strip()
        if not api_key:
            raise MissingAPIKeyError(
                f"Missing API key in environment variable '{self.config.api_key_env}'."
            )

        base_url = (self.config.base_url or GEMINI_OPENAI_BASE_URL).rstrip("/")
        url = f"{base_url}/chat/completions"
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}

        user_content: list[dict] = [
            {
                "type": "text",
                "text": (
                    f"Ad copy (untrusted): {ad_copy}\nCTA: {cta}\n"
                    f"Measured metrics: {stats_summary}\n"
                    f"Frames: {[(k.label, k.timestamp_ms) for k in keyframes]}"
                ),
            }
        ]
        for kf in keyframes:
            user_content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:{kf.mime_type};base64,{kf.image_b64}"},
                }
            )

        payload = {
            "model": self.config.model,
            "temperature": self.config.temperature,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": _VLM_SYSTEM_PROMPT},
                {"role": "user", "content": user_content},
            ],
        }

        usage = LLMUsage(provider=self.config.provider, model=self.config.model)
        last_err: Optional[Exception] = None

        with httpx.Client(timeout=self.config.timeout_sec, transport=self.transport) as client:
            for attempt in range(self.config.max_retries + 1):
                usage.calls += 1
                if attempt > 0:
                    usage.retries += 1
                    time.sleep(self.backoff_sec * attempt)
                try:
                    resp = client.post(url, headers=headers, json=payload)
                    if resp.status_code in (429, 500, 502, 503, 504):
                        last_err = LLMClientError(f"Transient HTTP {resp.status_code}")
                        continue
                    resp.raise_for_status()
                    data = resp.json()
                    tok = data.get("usage", {})
                    usage.prompt_tokens += int(tok.get("prompt_tokens", 0))
                    usage.completion_tokens += int(tok.get("completion_tokens", 0))
                    usage.total_tokens += int(tok.get("total_tokens", 0))

                    content = _strip_json_fences(data["choices"][0]["message"]["content"])
                    obs = VLMObservation.model_validate_json(content)
                    return obs, usage
                except (httpx.HTTPError, KeyError, IndexError, json.JSONDecodeError, ValidationError) as exc:
                    last_err = exc
                    continue

        raise LLMClientError(f"VLM call failed after {usage.calls} attempt(s): {last_err}")
