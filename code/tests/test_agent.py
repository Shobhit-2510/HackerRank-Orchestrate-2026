"""Phase 4 unit tests for LLM Agent and Orchestration (all mocked, no real API calls)."""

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

from agent import (  # noqa: E402
    BaseLLMClient,
    CampaignAgent,
    ComparisonEntry,
    EvidenceRef,
    GeminiClient,
    LLMClientError,
    LLMConfig,
    LLMReasoningOutput,
    LLMUsage,
    MissingAPIKeyError,
    OpenAICompatibleClient,
    validate_evidence_grounding,
)
from data_engine import load_marketing_requests  # noqa: E402


def _sample_case_01():
    reqs = load_marketing_requests(DATASET_DIR / "sample_marketing_requests.csv")
    return next(r for r in reqs if r.case_id == "case_01")


def test_missing_api_key_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TEST_MISSING_KEY", raising=False)
    cfg = LLMConfig(provider="openai", model="gpt-4o-mini", api_key_env="TEST_MISSING_KEY")
    client = OpenAICompatibleClient(cfg)
    with pytest.raises(MissingAPIKeyError):
        client.generate_structured("sys", "usr", LLMReasoningOutput)


def test_mocked_openai_retries_and_invalid_json(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TEST_OPENAI_KEY", "sk-test")
    attempts = {"count": 0}
    valid_json = json.dumps(
        {
            "creative_recommendations": [],
            "comparisons": [],
            "evidence_refs": [{"source_id": "ad_12", "detail": "Supported ad."}],
            "rationale": "Grounded rationale.",
            "unlock_criteria": None,
        }
    )

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        if attempts["count"] == 1:
            return httpx.Response(503, text="Service Unavailable")
        if attempts["count"] == 2:
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": "NOT_JSON{{{"}}], "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}},
            )
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": valid_json}}], "usage": {"prompt_tokens": 20, "completion_tokens": 10, "total_tokens": 30}},
        )

    cfg = LLMConfig(provider="openai", model="gpt-4o-mini", api_key_env="TEST_OPENAI_KEY", max_retries=2)
    client = OpenAICompatibleClient(cfg, transport=httpx.MockTransport(handler), backoff_sec=0.0)
    parsed, usage = client.generate_structured("sys", "usr", LLMReasoningOutput)
    assert parsed.rationale == "Grounded rationale."
    assert usage.calls == 3
    assert usage.retries == 2
    assert usage.total_tokens == 45


def test_mocked_gemini_and_api_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TEST_GEMINI_KEY", "gem-test")
    valid_json = json.dumps(
        {
            "creative_recommendations": [],
            "comparisons": [],
            "evidence_refs": [],
            "rationale": "Gemini rationale.",
        }
    )

    def ok_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": valid_json}]}}],
                "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 8, "totalTokenCount": 20},
            },
        )

    cfg = LLMConfig(provider="gemini", model="gemini-2.5-flash", api_key_env="TEST_GEMINI_KEY", max_retries=1)
    client = GeminiClient(cfg, transport=httpx.MockTransport(ok_handler), backoff_sec=0.0)
    parsed, usage = client.generate_structured("sys", "usr", LLMReasoningOutput)
    assert parsed.rationale == "Gemini rationale."
    assert usage.total_tokens == 20

    def fail_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="Internal Error")

    fail_client = GeminiClient(cfg, transport=httpx.MockTransport(fail_handler), backoff_sec=0.0)
    with pytest.raises(LLMClientError):
        fail_client.generate_structured("sys", "usr", LLMReasoningOutput)


def test_evidence_grounding_rejects_fabricated_ids() -> None:
    raw = LLMReasoningOutput(
        evidence_refs=[
            EvidenceRef(source_id="ad_12", detail="Real ID"),
            EvidenceRef(source_id="fabricated_id_999", detail="Hallucinated ID"),
        ],
        comparisons=[
            ComparisonEntry(status="analyzed", comparison_id="ab-test_01", arms=["a", "b"], finding="Real"),
            ComparisonEntry(status="analyzed", comparison_id="fake_comp_99", arms=["a", "b"], finding="Fake"),
            ComparisonEntry(status="proposed", comparison_id=None, arms=["c", "d"], decision_rule="Switch if better"),
        ],
        rationale="Test",
    )
    cleaned, warnings = validate_evidence_grounding(raw, {"ad_12", "ab-test_01"})
    assert [r.source_id for r in cleaned.evidence_refs] == ["ad_12"]
    assert len(cleaned.comparisons) == 2
    assert len(warnings) == 2


class _MockSuccessLLM(BaseLLMClient):
    def generate_structured(self, system_prompt, user_prompt, response_model):
        out = LLMReasoningOutput(
            evidence_refs=[
                EvidenceRef(source_id="ad_12", detail="Boston ad."),
                EvidenceRef(source_id="invented_999", detail="Should be stripped."),
            ],
            rationale="Mocked grounded reasoning.",
        )
        return out, LLMUsage(provider="mock", model="mock-1", prompt_tokens=50, completion_tokens=20, total_tokens=70, calls=1)


class _MockFailingLLM(BaseLLMClient):
    def generate_structured(self, system_prompt, user_prompt, response_model):
        raise LLMClientError("Simulated API outage")


def test_end_to_end_orchestration_tools_and_optimizer() -> None:
    case_01 = _sample_case_01()
    agent = CampaignAgent(DATASET_DIR, llm_client=_MockSuccessLLM(), llm_config=LLMConfig(provider="mock", model="mock-1"))
    res = agent.process_request(case_01)

    assert res.status == "completed"
    assert res.optimization_result is not None
    assert res.optimization_result.verification.passed
    assert res.optimization_result.verification.budget_reconciled
    assert res.llm_reasoning is not None
    assert [r.source_id for r in res.llm_reasoning.evidence_refs] == ["ad_12"]
    assert len(res.trace.grounding_warnings) == 1
    assert len(res.trace.tool_calls) >= 5
    assert res.trace.usage.total_tokens == 70


def test_batch_isolation_and_point_in_time_compliance() -> None:
    case_01 = _sample_case_01()
    early_case = case_01.model_copy(update={"case_id": "case_early", "as_of": "2000-01-01"})
    bad_case = case_01.model_copy(update={"case_id": "case_bad", "budget_usd": -10.0})

    # Even with a failing LLM, fallback keeps batch running; with fail_on_llm_error=True, batch still isolates failures
    agent = CampaignAgent(DATASET_DIR, llm_client=_MockFailingLLM(), fail_on_llm_error=True)
    results = agent.process_batch([bad_case, early_case])
    assert len(results) == 2
    assert results[0].status == "failed"
    assert results[1].status == "failed"

    # With fallback enabled, early_case completes with 0 allocated (unknown evidence) and full unallocated budget
    fallback_agent = CampaignAgent(DATASET_DIR, llm_client=_MockFailingLLM(), fail_on_llm_error=False)
    fb_results = fallback_agent.process_batch([case_01, early_case])
    assert fb_results[0].status == "completed_with_fallback"
    assert fb_results[0].optimization_result is not None
    assert fb_results[1].status == "completed_with_fallback"
    assert fb_results[1].optimization_result is not None
    assert fb_results[1].optimization_result.unallocated_budget_usd == pytest.approx(early_case.budget_usd)
