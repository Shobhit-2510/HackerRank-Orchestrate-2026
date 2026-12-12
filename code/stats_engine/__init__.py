"""Phase 2 Statistical Engine package."""

from .ab_testing import analyze_ab_test, check_assignment_validity
from .engine import StatisticalEngine
from .metrics import compute_ad_performance, evaluate_guardrail, poisson_rate_ci, wilson_interval
from .models import (
    ABArmStats,
    ABTestAnalysis,
    ABTestVerdict,
    AdPerformanceStats,
    CaseStatisticalReport,
    ConfidenceInterval,
    GuardrailStatus,
    MetricResult,
    SecondaryGuardrailResult,
)

__all__ = [
    "ABArmStats",
    "ABTestAnalysis",
    "ABTestVerdict",
    "AdPerformanceStats",
    "CaseStatisticalReport",
    "ConfidenceInterval",
    "GuardrailStatus",
    "MetricResult",
    "SecondaryGuardrailResult",
    "StatisticalEngine",
    "analyze_ab_test",
    "check_assignment_validity",
    "compute_ad_performance",
    "evaluate_guardrail",
    "poisson_rate_ci",
    "wilson_interval",
]
