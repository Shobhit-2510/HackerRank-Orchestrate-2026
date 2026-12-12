"""Mocked unit tests for Groq integration, async rate limiting, no-silent-fallback, and resume."""

from __future__ import annotations

import asyncio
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

from agent import (  # noqa: E402
    GROQ_BASE_URL,
    AsyncOpenAICompatibleClient,
    CampaignAgent,
    LLMConfig,
    LLMReasoningOutput,
    TokenAwareRateLimiter,
    discover_groq_models,
    load_env_file,
    select_preferred_groq_model,
)
from data_engine import load_marketing_requests  # noqa: E402


def test_env_loader(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TEST_GROQ_KEY_X", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text("# comment\nTEST_GROQ_KEY_X=gsk_mock_123\n", encoding="utf-8")
    loaded = load_env_file(env_file)
    assert "TEST_GROQ_KEY_X" in loaded
    assert Path(env_file).exists()


def test_discover_and_select_qwen_model() -> None:
    models_payload = {
        "data": [
            {"id": "llama-3.1-8b-instant", "active": True},
            {"id": "qwen/qwen3-32b", "active": True},
            {"id": "whisper-large-v3", "active": True},
            {"id": "inactive-qwen", "active": False},
        ]
    }
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json=models_payload))
    models = discover_groq_models("gsk_test", base_url=GROQ_BASE_URL, transport=transport)
    assert select_preferred_groq_model(models) == "qwen/qwen3-32b"
    assert select_preferred_groq_model(models, preferred_model="llama-3.1-8b-instant") == "llama-3.1-8b-instant"


def test_async_groq_429_retry_after_and_rate_limiter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_async")
    calls = {"n": 0}
    valid_json = json.dumps(
        {
            "creative_recommendations": [],
            "comparisons": [],
            "evidence_refs": [{"source_id": "ad_12", "detail": "Boston ad"}],
            "rationale": "Async Groq grounded rationale.",
        }
    )

    def handler(req: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "0.01"}, text="rate limited")
        return httpx.Response(
            200,
            headers={
                "x-ratelimit-limit-requests": "30",
                "x-ratelimit-remaining-requests": "29",
                "x-ratelimit-limit-tokens": "6000",
                "x-ratelimit-remaining-tokens": "5500",
            },
            json={
                "choices": [{"message": {"content": valid_json}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 40, "total_tokens": 140},
            },
        )

    cfg = LLMConfig(provider="groq", model="qwen/qwen3-32b", api_key_env="GROQ_API_KEY", max_retries=2)
    client = AsyncOpenAICompatibleClient(
        cfg,
        rate_limiter=TokenAwareRateLimiter(rpm=30, tpm=6000),
        transport=httpx.MockTransport(handler),
        backoff_sec=0.01,
    )
    parsed, usage = asyncio.run(client.generate_structured_async("sys", "usr", LLMReasoningOutput))
    assert parsed.rationale == "Async Groq grounded rationale."
    assert usage.retries == 1
    assert usage.total_tokens == 140


def test_no_silent_fallback_and_checkpoint_resume(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_resume")
    reqs = load_marketing_requests(DATASET_DIR / "sample_marketing_requests.csv")[:2]
    ckpt = tmp_path / "ckpt.jsonl"
    call_count = {"n": 0}

    def handler_partial_fail(req: httpx.Request) -> httpx.Response:
        call_count["n"] += 1
        body = json.loads(req.content.decode("utf-8"))
        usr = body["messages"][1]["content"]
        if reqs[1].case_id in usr:
            return httpx.Response(500, text="Simulated error on case 2")
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "creative_recommendations": [],
                                    "comparisons": [],
                                    "evidence_refs": [],
                                    "rationale": "Case 1 succeeded.",
                                }
                            )
                        }
                    }
                ],
                "usage": {"prompt_tokens": 50, "completion_tokens": 20, "total_tokens": 70},
            },
        )

    cfg = LLMConfig(provider="groq", model="qwen/qwen3-32b", api_key_env="GROQ_API_KEY", max_retries=0)
    async_client = AsyncOpenAICompatibleClient(cfg, transport=httpx.MockTransport(handler_partial_fail), backoff_sec=0.0)
    agent = CampaignAgent(DATASET_DIR, async_llm_client=async_client, llm_config=cfg, fail_on_llm_error=True)

    res1 = asyncio.run(agent.process_batch_async(reqs, concurrency=2, checkpoint_path=ckpt, resume=True))
    assert res1[0].status == "completed"
    assert res1[0].trace.llm_used is True
    assert res1[1].status == "failed"  # No silent fallback!
    assert call_count["n"] == 2

    # Resume: case 1 must be loaded from checkpoint, only case 2 should call API
    def handler_all_ok(req: httpx.Request) -> httpx.Response:
        call_count["n"] += 1
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "creative_recommendations": [],
                                    "comparisons": [],
                                    "evidence_refs": [],
                                    "rationale": "Resumed case 2 succeeded.",
                                }
                            )
                        }
                    }
                ],
                "usage": {"prompt_tokens": 50, "completion_tokens": 20, "total_tokens": 70},
            },
        )

    async_client2 = AsyncOpenAICompatibleClient(cfg, transport=httpx.MockTransport(handler_all_ok), backoff_sec=0.0)
    agent2 = CampaignAgent(DATASET_DIR, async_llm_client=async_client2, llm_config=cfg, fail_on_llm_error=True)
    res2 = asyncio.run(agent2.process_batch_async(reqs, concurrency=2, checkpoint_path=ckpt, resume=True))
    assert all(r.status == "completed" for r in res2)
    assert call_count["n"] == 3  # Only 1 additional API call on resume!
