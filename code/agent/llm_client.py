"""Configurable API-based LLM client with timeouts, retries, and Pydantic validation."""

from __future__ import annotations

import json
import os
import time
from abc import ABC, abstractmethod
from typing import Optional, Type, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from .models import LLMConfig, LLMUsage

T = TypeVar("T", bound=BaseModel)


class LLMClientError(RuntimeError):
    """Raised when an LLM API call fails after retries or returns invalid output."""


class MissingAPIKeyError(LLMClientError):
    """Raised when the configured API key environment variable is missing/empty."""


class BaseLLMClient(ABC):
    """Abstract base class for structured LLM generation."""

    @abstractmethod
    def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: Type[T],
    ) -> tuple[T, LLMUsage]:
        """Generate and validate a Pydantic-structured response."""


def _strip_json_fences(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text


class OpenAICompatibleClient(BaseLLMClient):
    """OpenAI-compatible Chat Completions client using httpx."""

    def __init__(
        self,
        config: LLMConfig,
        transport: Optional[httpx.BaseTransport] = None,
        backoff_sec: float = 0.2,
    ) -> None:
        self.config = config
        self.transport = transport
        self.backoff_sec = backoff_sec

    def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: Type[T],
    ) -> tuple[T, LLMUsage]:
        api_key = os.environ.get(self.config.api_key_env, "").strip()
        if not api_key:
            raise MissingAPIKeyError(
                f"Missing API key in environment variable '{self.config.api_key_env}'."
            )

        base_url = (self.config.base_url or "https://api.openai.com/v1").rstrip("/")
        url = f"{base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.config.model,
            "temperature": self.config.temperature,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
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
                        last_err = LLMClientError(
                            f"Transient HTTP {resp.status_code}: {resp.text[:200]}"
                        )
                        continue
                    resp.raise_for_status()
                    data = resp.json()

                    tok = data.get("usage", {})
                    usage.prompt_tokens += int(tok.get("prompt_tokens", 0))
                    usage.completion_tokens += int(tok.get("completion_tokens", 0))
                    usage.total_tokens += int(tok.get("total_tokens", 0))

                    content = data["choices"][0]["message"]["content"]
                    cleaned = _strip_json_fences(content)
                    parsed = response_model.model_validate_json(cleaned)
                    return parsed, usage
                except (httpx.HTTPError, KeyError, IndexError, json.JSONDecodeError, ValidationError) as exc:
                    last_err = exc
                    continue

        raise LLMClientError(
            f"LLM call failed after {usage.calls} attempt(s): {last_err}"
        )


class GeminiClient(BaseLLMClient):
    """Google Gemini REST API client using httpx."""

    def __init__(
        self,
        config: LLMConfig,
        transport: Optional[httpx.BaseTransport] = None,
        backoff_sec: float = 0.2,
    ) -> None:
        self.config = config
        self.transport = transport
        self.backoff_sec = backoff_sec

    def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: Type[T],
    ) -> tuple[T, LLMUsage]:
        api_key = os.environ.get(self.config.api_key_env, "").strip()
        if not api_key:
            raise MissingAPIKeyError(
                f"Missing API key in environment variable '{self.config.api_key_env}'."
            )

        base_url = (
            self.config.base_url or "https://generativelanguage.googleapis.com/v1beta"
        ).rstrip("/")
        url = f"{base_url}/models/{self.config.model}:generateContent?key={api_key}"
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": self.config.temperature,
                "responseMimeType": "application/json",
            },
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
                    resp = client.post(url, json=payload)
                    if resp.status_code in (429, 500, 502, 503, 504):
                        last_err = LLMClientError(
                            f"Transient HTTP {resp.status_code}: {resp.text[:200]}"
                        )
                        continue
                    resp.raise_for_status()
                    data = resp.json()

                    meta = data.get("usageMetadata", {})
                    usage.prompt_tokens += int(meta.get("promptTokenCount", 0))
                    usage.completion_tokens += int(meta.get("candidatesTokenCount", 0))
                    usage.total_tokens += int(meta.get("totalTokenCount", 0))

                    content = data["candidates"][0]["content"]["parts"][0]["text"]
                    cleaned = _strip_json_fences(content)
                    parsed = response_model.model_validate_json(cleaned)
                    return parsed, usage
                except (httpx.HTTPError, KeyError, IndexError, json.JSONDecodeError, ValidationError) as exc:
                    last_err = exc
                    continue

        raise LLMClientError(
            f"Gemini call failed after {usage.calls} attempt(s): {last_err}"
        )


def create_llm_client(
    config: LLMConfig,
    transport: Optional[httpx.BaseTransport] = None,
) -> BaseLLMClient:
    """Factory for creating a configured LLM client."""
    prov = config.provider.lower()
    if prov == "gemini":
        return GeminiClient(config, transport=transport)
    if prov in ("openai", "openai_compatible"):
        return OpenAICompatibleClient(config, transport=transport)
    raise ValueError(f"Unsupported LLM provider: {config.provider}")
