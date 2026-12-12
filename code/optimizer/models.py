"""Pydantic models for Phase 3 Constrained Budget Optimization."""

from __future__ import annotations

from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field


class EvidenceState(str, Enum):
    """Three-state evidence eligibility classification for optimization."""

    SUPPORTED = "supported"
    VIOLATED = "violated"
    UNKNOWN = "unknown"


class SpendSegment(BaseModel):
    """A single piecewise-linear spend segment with constant marginal KPI/USD."""

    segment_index: int
    cap_usd: float
    marginal_kpi_per_usd: float


class AdCandidate(BaseModel):
    """Candidate (ad_id, scope_id) placement for budget optimization."""

    ad_id: str
    scope_id: str
    evidence_state: EvidenceState
    marginal_kpi_per_usd: Optional[float] = None
    segments: list[SpendSegment] = Field(default_factory=list)
    ad_max_spend_usd: Optional[float] = None
    remaining_capacity: Optional[int] = None
    cost_per_outcome: Optional[float] = None
    exclusion_reason: Optional[str] = None
    evidence_refs: list[str] = Field(default_factory=list)

    def effective_cap_usd(self, scope_cap_usd: Optional[float] = None) -> Optional[float]:
        """Compute tightest non-negative USD cap from ad_limits, capacity, and scope."""
        caps: list[float] = []
        if self.ad_max_spend_usd is not None:
            caps.append(max(0.0, self.ad_max_spend_usd))
        if self.remaining_capacity is not None:
            if self.remaining_capacity <= 0:
                caps.append(0.0)
            elif self.cost_per_outcome is not None and self.cost_per_outcome > 0:
                caps.append(self.remaining_capacity * self.cost_per_outcome)
        if scope_cap_usd is not None:
            caps.append(max(0.0, scope_cap_usd))
        return min(caps) if caps else None


class ScopeConstraint(BaseModel):
    """Scope-level eligibility and spending cap."""

    scope_id: str
    eligible: bool
    max_spend_usd: Optional[float] = None


class OptimizationInput(BaseModel):
    """Complete deterministic input to the LP budget solver."""

    case_id: str
    budget_usd: float
    objective: str
    candidates: list[AdCandidate] = Field(default_factory=list)
    scopes: list[ScopeConstraint] = Field(default_factory=list)
    allow_partial_allocation: bool = True
    min_total_allocation_usd: float = 0.0


class AllocationItem(BaseModel):
    """A single funded placement."""

    ad_variant_id: str
    scope_id: str
    allocation_usd: float
    expected_kpi_gain: float


class VerificationReport(BaseModel):
    """Independent post-solve constraint and math verification."""

    passed: bool
    total_allocated_usd: float
    unallocated_budget_usd: float
    budget_reconciled: bool
    recomputed_objective: float
    violations: list[str] = Field(default_factory=list)


class OptimizationResult(BaseModel):
    """Output of the constrained LP budget optimizer."""

    case_id: str
    status: str  # optimal, infeasible, zero_budget
    allocations: list[AllocationItem] = Field(default_factory=list)
    unallocated_budget_usd: float
    total_expected_kpi: float
    abstained_candidates: list[dict[str, str]] = Field(default_factory=list)
    diagnosis: Optional[str] = None
    verification: VerificationReport
