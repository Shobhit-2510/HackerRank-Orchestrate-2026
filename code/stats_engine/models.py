"""Pydantic models for the Phase 2 Statistical Engine."""

from __future__ import annotations

from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field

from data_engine.models import EvidenceStatus


class GuardrailStatus(str, Enum):
    """Three-state secondary guardrail classification."""

    SUPPORTED = "supported"
    VIOLATED = "violated"
    UNKNOWN = "unknown"


class ABTestVerdict(str, Enum):
    """Causal A/B test evaluation verdict."""

    SUPPORTED_SUPERIORITY = "supported_superiority"
    NO_ESTABLISHED_DIFFERENCE = "no_established_difference"
    UNDERPOWERED = "underpowered"
    INVALID_DESIGN = "invalid_design"
    PENDING_MEASUREMENTS = "pending_measurements"


class ConfidenceInterval(BaseModel):
    """Confidence interval for a measured rate or metric."""

    lower: Optional[float] = None
    upper: Optional[float] = None
    level: float = 0.95
    method: str


class MetricResult(BaseModel):
    """Structured metric with numerator, denominator, CI, and maturity."""

    name: str
    value: Optional[float] = None
    unit: str
    numerator: Optional[float] = None
    denominator: Optional[float] = None
    status: EvidenceStatus = EvidenceStatus.UNAVAILABLE
    ci: Optional[ConfidenceInterval] = None
    sample_size: int = 0


class SecondaryGuardrailResult(BaseModel):
    """Secondary metric evaluation against client limit."""

    name: str
    value_pct: Optional[float] = None
    numerator: Optional[int] = None
    denominator: Optional[int] = None
    status: EvidenceStatus = EvidenceStatus.UNAVAILABLE
    guardrail_status: GuardrailStatus = GuardrailStatus.UNKNOWN
    operator: Optional[str] = None
    limit_pct: Optional[float] = None
    ci: Optional[ConfidenceInterval] = None
    window_days: Optional[int] = None


class AdPerformanceStats(BaseModel):
    """Complete statistical evaluation for one (ad_id, scope_id) pair."""

    ad_id: str
    scope_id: str
    delivery_ids: list[str] = Field(default_factory=list)
    impressions: int = 0
    clicks: int = 0
    spend_usd: float = 0.0
    outcomes: Optional[int] = None
    ctr: MetricResult
    conversion_rate: MetricResult
    cost_per_outcome: MetricResult
    net_value_usd: Optional[float] = None
    value_per_dollar: Optional[MetricResult] = None
    primary_kpi: MetricResult
    secondary_guardrail: Optional[SecondaryGuardrailResult] = None
    measurement_maturity: EvidenceStatus = EvidenceStatus.UNAVAILABLE
    evidence_refs: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class ABArmStats(BaseModel):
    """Aggregated statistics for a single arm of an A/B comparison."""

    arm_id: str
    delivery_ids: list[str] = Field(default_factory=list)
    ad_ids: list[str] = Field(default_factory=list)
    impressions: int = 0
    clicks: int = 0
    spend_usd: float = 0.0
    outcomes: Optional[int] = None
    outcome_rate: Optional[float] = None
    outcome_rate_ci: Optional[ConfidenceInterval] = None
    primary_value: Optional[float] = None
    secondary_rate_pct: Optional[float] = None
    secondary_numerator: Optional[int] = None
    secondary_denominator: Optional[int] = None
    status: EvidenceStatus = EvidenceStatus.UNAVAILABLE
    assignment_valid: bool = True
    assignment_notes: str = ""


class ABTestAnalysis(BaseModel):
    """Causal A/B test analysis result."""

    comparison_id: str
    verdict: ABTestVerdict
    p_value: Optional[float] = None
    power: Optional[float] = None
    effect_size: Optional[float] = None
    arms: list[ABArmStats] = Field(default_factory=list)
    varied: list[str] = Field(default_factory=list)
    held_fixed: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    evidence_refs: list[str] = Field(default_factory=list)


class CaseStatisticalReport(BaseModel):
    """Full statistical report for a marketing request."""

    case_id: str
    campaign_id: str
    as_of: str
    objective: str
    ad_stats: list[AdPerformanceStats] = Field(default_factory=list)
    ab_tests: list[ABTestAnalysis] = Field(default_factory=list)
    evidence_refs: list[str] = Field(default_factory=list)
