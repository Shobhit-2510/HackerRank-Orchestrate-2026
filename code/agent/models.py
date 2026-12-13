"""Pydantic models for Phase 4 LLM Agent, Tools, Grounding, and Trace Logging."""

from __future__ import annotations

from typing import Any, Optional
from pydantic import BaseModel, Field

from data_engine.models import MarketingRequest
from optimizer.models import OptimizationResult
from stats_engine.models import CaseStatisticalReport


class LLMConfig(BaseModel):
    """Configuration for the API-based LLM/VLM client."""

    provider: str = "groq"  # "groq" for text, "gemini" for VLM
    model: str = "qwen/qwen3.8-27b"
    api_key_env: str = "GROQ_API_KEY"
    base_url: Optional[str] = "https://api.groq.com/openai/v1"
    timeout_sec: float = 30.0
    max_retries: int = 2
    temperature: float = 0.0


class LLMUsage(BaseModel):
    """Token and retry accounting for an LLM interaction."""

    provider: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    calls: int = 0
    retries: int = 0
    latency_ms: float = 0.0


class CreativeRecommendation(BaseModel):
    """Structured creative recommendation matching output_json.md."""

    ad_variant_id: Optional[str] = None
    element: str
    proposed_change: str
    reference: Optional[str] = None


class ComparisonEntry(BaseModel):
    """Structured A/B comparison or proposed test matching output_json.md."""

    status: str  # "analyzed" or "proposed"
    comparison_id: Optional[str] = None
    arms: list[str] = Field(default_factory=list)
    varied: list[str] = Field(default_factory=list)
    held_fixed: list[str] = Field(default_factory=list)
    finding: Optional[str] = None
    decision_rule: Optional[str] = None
    estimated_cost_usd: Optional[float] = None
    available_for_test_usd: Optional[float] = None
    fits_budget: Optional[bool] = None
    fits_deadline: Optional[bool] = None


class EvidenceRef(BaseModel):
    """Grounded evidence reference matching output_json.md."""

    source_id: str
    detail: str


class LLMReasoningOutput(BaseModel):
    """Structured qualitative reasoning output from the LLM (never sets spend)."""

    creative_recommendations: list[CreativeRecommendation] = Field(default_factory=list)
    comparisons: list[ComparisonEntry] = Field(default_factory=list)
    evidence_refs: list[EvidenceRef] = Field(default_factory=list)
    rationale: str
    unlock_criteria: Optional[str] = None


class ToolCallLog(BaseModel):
    """Log entry for a single deterministic tool call."""

    tool_name: str
    args: dict[str, Any] = Field(default_factory=dict)
    result_summary: str
    duration_ms: float


class CaseTraceLog(BaseModel):
    """Full execution trace for one marketing request."""

    case_id: str
    status: str  # "completed", "completed_with_fallback", "failed"
    provider: str
    model: str
    llm_used: bool = False
    tool_calls: list[ToolCallLog] = Field(default_factory=list)
    usage: LLMUsage
    grounding_warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    retries: int = 0
    processing_time_ms: float = 0.0
    decision_summary: str = ""


class AgentCaseResult(BaseModel):
    """End-to-end result for a single marketing request."""

    case_id: str
    status: str
    request: MarketingRequest
    stats_report: Optional[CaseStatisticalReport] = None
    llm_reasoning: Optional[LLMReasoningOutput] = None
    optimization_result: Optional[OptimizationResult] = None
    trace: CaseTraceLog
    error: Optional[str] = None
