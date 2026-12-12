"""Data Engine package for point-in-time marketing evidence retrieval."""

from .models import (
    CampaignBrief,
    DataQualityFlag,
    EvidenceProvenance,
    EvidenceStatus,
    MarketingRequest,
    QueryResult,
)
from .loaders import (
    get_campaign_brief,
    load_campaign_briefs,
    load_marketing_requests,
)
from .sqlite_manager import SQLiteManager
from .query_tools import DataEngine

__all__ = [
    "CampaignBrief",
    "DataEngine",
    "DataQualityFlag",
    "EvidenceProvenance",
    "EvidenceStatus",
    "MarketingRequest",
    "QueryResult",
    "SQLiteManager",
    "get_campaign_brief",
    "load_campaign_briefs",
    "load_marketing_requests",
]
