"""Phase 4 LLM Agent and Orchestration package."""

from .env_loader import load_env_file
from .grounding import validate_evidence_grounding
from .llm_client import (
    GROQ_BASE_URL,
    AsyncOpenAICompatibleClient,
    BaseLLMClient,
    GeminiClient,
    LLMClientError,
    MissingAPIKeyError,
    OpenAICompatibleClient,
    TokenAwareRateLimiter,
    create_llm_client,
    discover_groq_models,
    select_preferred_groq_model,
)
from .models import (
    AgentCaseResult,
    CaseTraceLog,
    ComparisonEntry,
    CreativeRecommendation,
    EvidenceRef,
    LLMConfig,
    LLMReasoningOutput,
    LLMUsage,
    ToolCallLog,
)
from .orchestrator import CampaignAgent
from .tools import AgentToolkit

__all__ = [
    "AgentCaseResult",
    "AgentToolkit",
    "AsyncOpenAICompatibleClient",
    "BaseLLMClient",
    "CampaignAgent",
    "CaseTraceLog",
    "ComparisonEntry",
    "CreativeRecommendation",
    "EvidenceRef",
    "GROQ_BASE_URL",
    "GeminiClient",
    "LLMClientError",
    "LLMConfig",
    "LLMReasoningOutput",
    "LLMUsage",
    "MissingAPIKeyError",
    "OpenAICompatibleClient",
    "TokenAwareRateLimiter",
    "ToolCallLog",
    "create_llm_client",
    "discover_groq_models",
    "load_env_file",
    "select_preferred_groq_model",
    "validate_evidence_grounding",
]
