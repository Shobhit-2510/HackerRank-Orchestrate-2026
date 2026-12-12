"""Phase 3 Constrained Budget Optimization package."""

from .engine import BudgetOptimizer
from .models import (
    AdCandidate,
    AllocationItem,
    EvidenceState,
    OptimizationInput,
    OptimizationResult,
    ScopeConstraint,
    SpendSegment,
    VerificationReport,
)
from .solver import solve_budget_lp
from .verifier import verify_allocation

__all__ = [
    "AdCandidate",
    "AllocationItem",
    "BudgetOptimizer",
    "EvidenceState",
    "OptimizationInput",
    "OptimizationResult",
    "ScopeConstraint",
    "SpendSegment",
    "VerificationReport",
    "solve_budget_lp",
    "verify_allocation",
]
