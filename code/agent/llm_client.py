"""Configurable API-based LLM client with timeouts, retries, and Pydantic validation."""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
from abc import ABC, abstractmethod
from collections import deque
from typing import Any, Optional, Type, TypeVar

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


GROQ_BASE_URL = "https://api.groq.com/openai/v1"


def _parse_reset_seconds(val: Optional[str]) -> float:
    """Parse Groq x-ratelimit-reset-* strings such as '12s', '1m5s', or '250ms'."""
    if not val:
        return 1.0
    total = 0.0
    for num, unit in re.findall(r"([0-9]+(?:\.[0-9]+)?)(ms|s|m|h)", val.strip().lower()):
        n = float(num)
        if unit == "ms":
            total += n / 1000.0
        elif unit == "s":
            total += n
        elif unit == "m":
            total += n * 60.0
        elif unit == "h":
            total += n * 3600.0
    return max(0.1, total) if total > 0 else 1.0


def discover_groq_models(
    api_key: str,
    base_url: str = GROQ_BASE_URL,
    transport: Optional[httpx.BaseTransport] = None,
) -> list[dict[str, Any]]:
    """Query Groq /models endpoint and return active model metadata dicts."""
    url = f"{base_url.rstrip('/')}/models"
    with httpx.Client(timeout=15.0, transport=transport) as client:
        resp = client.get(url, headers={"Authorization": f"Bearer {api_key}"})
        resp.raise_for_status()
        data = resp.json().get("data", [])
    return [m for m in data if m.get("active", True)]


def select_preferred_groq_model(
    models: list[dict[str, Any]],
    preferred_model: Optional[str] = None,
) -> str:
    """Select an active Groq model, preferring GROQ_MODEL or an active Qwen model."""
    ids = [m["id"] for m in models if "id" in m]
    if not ids:
        raise LLMClientError("No active models returned by Groq /models endpoint.")
    if preferred_model and preferred_model in ids:
        return preferred_model
    if preferred_model and preferred_model not in ids:
        raise LLMClientError(
            f"Configured GROQ_MODEL '{preferred_model}' is not available in active Groq models."
        )
    # Exclude whisper/guard/tts models when auto-selecting chat reasoning model
    chat_ids = [
        mid
        for mid in ids
        if not any(bad in mid.lower() for bad in ("whisper", "guard", "tts", "safeguard"))
    ]
    qwen_ids = [mid for mid in chat_ids if "qwen" in mid.lower()]
    if qwen_ids:
        return sorted(qwen_ids)[0]
    if chat_ids:
        return sorted(chat_ids)[0]
    return sorted(ids)[0]


class TokenAwareRateLimiter:
    """Async rolling-window RPM/TPM rate limiter informed by Groq response headers."""

    def __init__(self, rpm: int = 30, tpm: int = 6000) -> None:
        self.rpm = max(1, rpm)
        self.tpm = max(500, tpm)
        self._req_times: deque[float] = deque()
        self._tok_events: deque[tuple[float, int]] = deque()
        self._blocked_until: float = 0.0
        self._lock = asyncio.Lock()

    def _prune(self, now: float) -> None:
        cutoff = now - 60.0
        while self._req_times and self._req_times[0] < cutoff:
            self._req_times.popleft()
        while self._tok_events and self._tok_events[0][0] < cutoff:
            self._tok_events.popleft()

    async def acquire(self, estimated_tokens: int = 1200) -> None:
        while True:
            wait_for = 0.0
            async with self._lock:
                now = time.monotonic()
                if now < self._blocked_until:
                    wait_for = self._blocked_until - now
                else:
                    self._prune(now)
                    used_tokens = sum(t for _, t in self._tok_events)
                    if len(self._req_times) >= self.rpm:
                        wait_for = max(0.05, (self._req_times[0] + 60.0) - now)
                    elif used_tokens + estimated_tokens > self.tpm and self._tok_events:
                        wait_for = max(0.05, (self._tok_events[0][0] + 60.0) - now)
                    else:
                        self._req_times.append(now)
                        self._tok_events.append((now, estimated_tokens))
                        return
            await asyncio.sleep(min(wait_for, 15.0))

    async def record_headers(
        self, headers: httpx.Headers, actual_tokens: int = 0
    ) -> None:
        async with self._lock:
            now = time.monotonic()
            if actual_tokens > 0 and self._tok_events:
                self._tok_events.append((now, max(0, actual_tokens - 1200)))
            rem_req = headers.get("x-ratelimit-remaining-requests")
            rem_tok = headers.get("x-ratelimit-remaining-tokens")
            lim_req = headers.get("x-ratelimit-limit-requests")
            lim_tok = headers.get("x-ratelimit-limit-tokens")
            if lim_req and lim_req.isdigit():
                self.rpm = max(1, int(lim_req))
            if lim_tok and lim_tok.isdigit():
                self.tpm = max(500, int(lim_tok))
            if rem_req is not None and rem_req.isdigit() and int(rem_req) <= 1:
                reset_s = _parse_reset_seconds(headers.get("x-ratelimit-reset-requests"))
                self._blocked_until = max(self._blocked_until, now + reset_s)
            if rem_tok is not None and rem_tok.isdigit() and int(rem_tok) < 1200:
                reset_s = _parse_reset_seconds(headers.get("x-ratelimit-reset-tokens"))
                self._blocked_until = max(self._blocked_until, now + reset_s)

    async def backoff(self, delay_sec: float) -> None:
        async with self._lock:
            self._blocked_until = max(self._blocked_until, time.monotonic() + delay_sec)


class AsyncOpenAICompatibleClient:
    """Async OpenAI-compatible client (supports Groq) with rate limiting and retries."""

    def __init__(
        self,
        config: LLMConfig,
        rate_limiter: Optional[TokenAwareRateLimiter] = None,
        transport: Optional[httpx.AsyncBaseTransport] = None,
        backoff_sec: float = 1.0,
    ) -> None:
        self.config = config
        self.rate_limiter = rate_limiter or TokenAwareRateLimiter()
        self.transport = transport
        self.backoff_sec = backoff_sec

    async def generate_structured_async(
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

        default_base = GROQ_BASE_URL if self.config.provider.lower() == "groq" else "https://api.openai.com/v1"
        base_url = (self.config.base_url or default_base).rstrip("/")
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
        est_tokens = max(400, (len(system_prompt) + len(user_prompt)) // 4 + 400)
        usage = LLMUsage(provider=self.config.provider, model=self.config.model)
        last_err: Optional[Exception] = None
        t_start = time.perf_counter()

        async with httpx.AsyncClient(timeout=self.config.timeout_sec, transport=self.transport) as client:
            for attempt in range(self.config.max_retries + 1):
                usage.calls += 1
                if attempt > 0:
                    usage.retries += 1
                await self.rate_limiter.acquire(estimated_tokens=est_tokens)
                try:
                    resp = await client.post(url, headers=headers, json=payload)
                    await self.rate_limiter.record_headers(resp.headers)
                    if resp.status_code == 429 or resp.status_code in (500, 502, 503, 504):
                        retry_after = resp.headers.get("Retry-After")
                        delay = float(retry_after) if retry_after and retry_after.replace(".", "", 1).isdigit() else (self.backoff_sec * (2 ** attempt))
                        last_err = LLMClientError(f"HTTP {resp.status_code}: {resp.text[:200]}")
                        await self.rate_limiter.backoff(delay)
                        await asyncio.sleep(min(delay, 30.0))
                        continue
                    resp.raise_for_status()
                    data = resp.json()

                    tok = data.get("usage", {})
                    usage.prompt_tokens += int(tok.get("prompt_tokens", 0))
                    usage.completion_tokens += int(tok.get("completion_tokens", 0))
                    usage.total_tokens += int(tok.get("total_tokens", 0))
                    await self.rate_limiter.record_headers(resp.headers, actual_tokens=int(tok.get("total_tokens", 0)))

                    content = data["choices"][0]["message"]["content"]
                    cleaned = _strip_json_fences(content)
                    parsed = response_model.model_validate_json(cleaned)
                    usage.latency_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
                    return parsed, usage
                except (httpx.HTTPError, KeyError, IndexError, json.JSONDecodeError, ValidationError) as exc:
                    last_err = exc
                    if attempt < self.config.max_retries:
                        await asyncio.sleep(self.backoff_sec * (2 ** attempt))
                    continue

        usage.latency_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
        raise LLMClientError(
            f"Async LLM call failed after {usage.calls} attempt(s): {last_err}"
        )


def create_llm_client(
    config: LLMConfig,
    transport: Optional[httpx.BaseTransport] = None,
) -> BaseLLMClient:
    """Factory for creating a configured synchronous LLM client."""
    prov = config.provider.lower()
    if prov == "gemini":
        return GeminiClient(config, transport=transport)
    if prov in ("openai", "openai_compatible", "groq"):
        if prov == "groq" and not config.base_url:
            config = config.model_copy(update={"base_url": GROQ_BASE_URL})
        return OpenAICompatibleClient(config, transport=transport)
    raise ValueError(f"Unsupported LLM provider: {config.provider}")
