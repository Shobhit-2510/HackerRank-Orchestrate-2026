"""Pydantic models for the Data Engine, provenance, and data quality."""

from __future__ import annotations

from enum import Enum
from typing import Any, Optional
from pydantic import BaseModel, Field


class EvidenceStatus(str, Enum):
    """Point-in-time settlement status of a record."""

    CONFIRMED = "confirmed"
    PENDING = "pending"
    PARTIAL_WINDOW = "partial_window"
    UNAVAILABLE = "unavailable"


class EvidenceProvenance(BaseModel):
    """Provenance metadata retained for every retrieved record."""

    source_db: str
    source_table: str
    record_id: str
    foreign_keys: dict[str, Any] = Field(default_factory=dict)
    timestamp_field: Optional[str] = None
    timestamp_value: Optional[str] = None
    status: EvidenceStatus = EvidenceStatus.CONFIRMED


class DataQualityFlag(BaseModel):
    """Explicit data quality or conflict observation."""

    flag_type: str  # null_value, measured_zero, duplicate_record, missing_record, invalid_join, conflicting_record
    detail: str
    record_ids: list[str] = Field(default_factory=list)


class MarketingRequest(BaseModel):
    """A single row from marketing_requests.csv or sample_marketing_requests.csv."""

    case_id: str
    campaign_id: str
    question: str
    as_of: str
    decision_deadline: Optional[str] = None
    budget_usd: float
    objective: str
    success_event: str
    outcome_value_usd: Optional[float] = None
    incentive_cost_usd: Optional[float] = None
    secondary_metric: Optional[str] = None
    secondary_operator: Optional[str] = None
    secondary_limit_pct: Optional[float] = None


class CampaignBrief(BaseModel):
    """Parsed campaign brief from dataset/campaign_briefs/*.md."""

    campaign_id: str
    title: str
    about: str
    primary_metric: Optional[str] = None
    qualifying_outcome: Optional[str] = None
    total_budget_usd: Optional[float] = None
    testing_allowance_usd: Optional[float] = None
    decision_deadline: Optional[str] = None
    raw_text: str
    file_path: str


class QueryResult(BaseModel):
    """Container for retrieved records with provenance and quality flags."""

    records: list[dict[str, Any]] = Field(default_factory=list)
    provenance: list[EvidenceProvenance] = Field(default_factory=list)
    quality_flags: list[DataQualityFlag] = Field(default_factory=list)
